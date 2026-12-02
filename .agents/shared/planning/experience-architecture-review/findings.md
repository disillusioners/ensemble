READER: the backbone engine build lane (job 711d4688). Self-contained — does not depend on any conversation context.

# Work-Experience Architecture Review — Findings

**Review date:** 2026-12-02 · **Reviewer:** leader (project agents-ensemble `83da04de-a410-4fb5-9e92-251a99d28a52`) · **Live release:** **v0.32.5** (`release_info`: current **v0.32.5**, previous **v0.32.3**, `livez` **0.32.5**). The v0.32.3 promote landed **2026-12-02T00:56:04Z**; v0.32.5 is live on top of it.
**Evidence standard:** every number carries its surface + date. Anything unmeasured is labelled **UNKNOWN** with the probe that would settle it.
**Companion files:** `truth-table.md` (per-carrier verdicts, fragmentation map, authority ruling, abnormality list) · `architecture-recommendation.md` (metric spec, weekly ritual, ranked recommendations).

> ⛔ **BUILD TARGET — READ BEFORE WRITING ANY CODE AGAINST THIS DOCUMENT.** This document set lives in `/home/nea/ensemble-src`, which is a **DETACHED WORKTREE at `bf4bfde6e` (2026-11-14), 1,807 COMMITS BEHIND** the live tree. That tree contains **no `pok_context.py`, no `pok_librarian.py`, no `POKWriteGateLedger`** — it **cannot compile against this subsystem**. ⇒ **BUILD ON `origin/latest` / v0.32.5, NOT on `/home/nea/ensemble-src`.** Every `file:line` citation in this document set is a citation into the **live tree (v0.32.5)**; do not resolve them against the local detached worktree. This is a live trap for the build lane and it is stated here, at the top, on purpose.

---

## 0. THE HEADLINE

> **THE DOCTRINE WAS STORED, PINNED, CORRECTLY DATED, CORRECTLY HOUSED IN THE RIGHT PROJECT, AND CORRECTLY RETRIEVED ON QUERY — AND STILL DID NOT REACH THE FAMILY THAT ACTS ON IT.**
>
> **AND THERE IS NO PER-INSTANCE RECORD OF WHAT WAS INJECTED — FOR ANY CARRIER, ANYWHERE IN THE SCHEMA.**

### 0.0 THE THREE ANSWERS, ONE SENTENCE EACH

| Q | Answer | The one sentence |
|---|---|---|
| **Q1** — skill capture / evolution / injection good enough for the worker agent and the dev teams? | **NO** | **No for the dev teams by construction, and no for the worker by a dead lane.** |
| **Q2** — is the snapshot system working today? | **NO** | **No — the v0.29.8 fix is live and the eligible population is wider than advertised, but the traffic is one agent and the yield is unmeasured.** |
| **Q3** — are the many mechanisms efficient, or fragmented? | **FRAGMENTED** | **Fragmented, and the fragmentation is the problem.** |

The evidence for each answer is in **§1**; the carriers are scored row by row in `truth-table.md` §1.

### 0.0.1 AUTHORITY

This review is **commissioned from the front door**, and it answers **the Emperor's stated goal**: make the dev teams' and the worker's experience reach the family that acts on it. The reviewer is the **leader** in project `agents-ensemble`; the work is a measurement of the house, not a proposal for the house's direction.

**THE EMPEROR'S WORDS APPEAR HERE ONLY WHERE THEY ARE MARKED `EMPEROR VERBATIM`.** Everywhere else this document set paraphrases a policy, names a surface, or quotes the house's own code and tables. A directive quoted without that marker is a paraphrase and **must not be cited as the Emperor's words**.

### 0.0.2 SUPERSEDED READINGS — RETAINED VERBATIM, WITH THEIR REASONS

**Audit trail — never delete these.** Every reading this review withdrew is kept here with the reason it was withdrawn. **None of them is current state.**

| Superseded reading (verbatim) | Why it was withdrawn | Where it is now treated |
|---|---|---|
| *"D=3, B=1–2, A=1, E=2, C=0 — dominated by DELIVERY MISS."* | all three `D`s were **D-by-capability**; `access_count` is query-only and no per-instance receipt exists | **§5.1** (retained verbatim) |
| *"AT CAP"* · *"the raise is ineffective in practice"* · *"THE LIBRARIAN IS STALE"* | a **restart-window artefact** — stored derived state and live enforcement disagreed **across** the 2026-12-02T00:56:12Z restart | **§B.1** + **§B.1.1** (the three retractions, retained) |
| *"the substituted proxy is RECENCY OF LAST WRITE … freshness can be faked by rewriting"* | **WRONG** — `last_verified` is stamped **at INSERT with no count bump**; it means *row created or last rewritten at* | **§5.5** (the retraction) + **§5.7** (the corrected date footnote) |
| *"the surviving defect is the stale `soft_max.v1`"* · *"`pok.soft_max.v1` still carries `hard_cap 1024`"* | the librarian **rewrote the payload at 2026-12-02T04:28:39Z** (`soft_max 1728 / hard_cap 2048 / floor 1152 / working_set 864 / previous_value 1024`) | **§2** (librarian row) + **§B.1** (current payload) |
| *"NEVER SWITCHED ON"* · *"the semantic gate is DARK"* | `pok_gate.semantic_enforcement` is **ENFORCING since 2026-12-02T08:27:18.690935Z — verified by BEHAVIOUR**, not by the stored row: 166/166 pre-flip MERGEs wrote through vs **0/12** post-flip delta MERGEs | **§2** (semantic-judge row) |
| *"`created_at` is **UNKNOWN** for all 15 deploy rows"* | the **DB has the column** (`pok_write_gate_ledger.created_at`, `project_operating_knowledge.created_at`); the tool simply does not surface it | **§5.7** (the corrected date footnote) |
| *"live is v0.32.3"* | the live release is **v0.32.5** (`release_info`: current v0.32.5, previous v0.32.3) | the header of this document + **§8** (fleet) |


Everything below is supporting detail for §0 and §0.1. The bucket taxonomy (A / B / C / D / E / UNRESOLVED) is a **decomposition of that sentence**, never a replacement for it.

### 0.1 THE ARRIVAL INSTRUMENT IS DEFINITIVELY ABSENT — **AND THE THREE CHANNELS THAT DELIVERED THE DOCTRINE ARE THE THREE WITH NO ARRIVAL RECORD**

**This sits beside the headline because it is the same finding stated as a schema fact.**

`POKWriteGateLedger` (`daemon/repositories/pok/models.py:443`; fields `:544-646`) — a `grep -n "instance_id\|thread_id\|session_id"` over the **whole 646-line file** returns **ZERO matches**. The injection append persists **exactly six fields** — `project_id`, `phase="RETRIEVAL"`, `entry_id`, `candidate_slug`, `source`, `agent_id` — at `pok_injection.py:690-699` (`_record` `:686` → `append_ledger` `:690`). **Nothing is per-instance.** `agent_id` (`:639-640`) is the **AGENT** ("ari", "worker") — never the instance: `SELECT count(DISTINCT l.agent_id) FROM pok_write_gate_ledger l JOIN instances i ON i.instance_id = l.agent_id` → **0**. The model's own comment reads *"The acting agent (attribution — never authorization)"* (`:639`). Top injection agents: **worker 9,237 · kb-writer 4,022 · coder 1,061 · developer 958 · giter 799.**

**THE INSTANCE IS DROPPED AT THE TWO CALL SITES, AND BOTH ALREADY HOLD IT.** `make_retrieval_recorder` has **no `instance_id` parameter at all** (`pok_injection.py:645-651`), while `pok_context.py:118` and `pok_ari_seam.py:107` both **hold the instance id in scope and omit it**. This is the cheapest thing in the whole review to fix (§9.5.1).

**No table in the schema joins an instance to a POK row** — **36 instance-bearing tables scanned; the intersection with slug/POK-bearing tables is EMPTY.** Settling probe: `SELECT column_name FROM information_schema.columns WHERE table_name='pok_write_gate_ledger' AND column_name IN ('instance_id','session_id','agent_instance_id')` → **0 rows**.

`pok_injected` is a key inside `instances.metadata` (jsonb) — **`jsonb_typeof` = boolean, 2,694 / 2,694 rows all `true`**, written at `instance_messaging.py:5423-5434`, read at `pok_context.py:161`. **One bit.** The only array keys in `instances.metadata` are `mcp_tool_names`, `last_injected_skill_ids` (skills), `attestation:denial_epochs` and `pok_ari_seam_injected_projects` (**project ids, not slugs**). **No per-instance POK slug list exists anywhere.**

**Per-carrier arrival records:**

| Carrier | Arrival record | What exists instead |
|---|---|---|
| **BLUEPRINT** | **NONE** | only a **module-level counter dict** (`context_messages.py:2343`) and a render-failure ERROR with **no instance id** (`:3069-3073`) |
| **CRITICAL NOTES** | **NONE persisted** | only a DEBUG line with counts + `instance[:12]`, **no note ids** (`critical_notes_selection_orchestrator.py:377-383`); "not persisted here" `:296-297` |
| **PROJECT METADATA** | **BOOLEAN ONLY** | `project_injected` — **2,940 rows** |
| **POK** | **slug present, instance ABSENT** | the six-field ledger row above |
| **SKILLS** | **PARTIAL** | `skill_usage_records.(instance_id, skill_id)`; an explicit id list on **15 instances all-time** |
| **SNAPSHOT** | **YES** | `spawned_from_snapshot_id` + `snapshot_digest`, **13 rows** |

⇒ **THE THREE CHANNELS THAT DELIVERED THE DEPLOY DOCTRINE ARE THE THREE WITH NO ARRIVAL RECORD.** The doctrine reached the instance through **project metadata, project blueprint and critical notes** (§3) — and those are exactly **BLUEPRINT (none), CRITICAL NOTES (none persisted), PROJECT METADATA (boolean only)**. The two carriers that *do* carry a receipt are the two that did **not** carry the doctrine: POK admitted **8 of 369, and not one of the four deploy rows was among them** — three were never eligible (audience) and the fourth lost the budget (§3.0, §3.1) — and the snapshot path found **no hits** (§1 Q2). **The 8-row budget admitted zero deploy rows as an OUTCOME of the audience filter; the budget is the cause for ONE row in four, not for the miss as a whole (§3.1).** **The delivery that happened is the delivery that is not instrumented; the instrumentation that exists covers the delivery that did not matter.** That is the headline, stated as a schema fact.

**Two corollaries recorded here because they change what a census can claim:**

- `pok_census` reads the **STORED** soft-max payload and **re-derives nothing** (`daemon/tools/pok.py:2276-2316`).
- the write gate's `count_ledger_phase` (`daemon/repositories/pok/repository.py:822`) has **ZERO production callers** — **tests only**.

**TWO MORE ROWS — added because each one changes what a census may claim.**

| Row | Fact | Why it matters |
|---|---|---|
| **A FORENSIC ARRIVAL SUBSTRATE EXISTS, EVEN THOUGH NO METRIC SUBSTRATE DOES** | `checkpoint_blobs` (LangGraph state, `bytea`, keyed by `thread_id` = instance id): **4,125 of 4,301 blobs carry the literal POK section header; 985 distinct instances have a POK-bearing blob; 709 carry a specific slug.** `checkpoints.checkpoint` (jsonb) holds **0 of 6,523** of it | Arrival **IS** retrospectively recoverable for recent instances — **forensic, not a metric substrate** (binary, TTL **168 h**). **AND the same blobs are the known credential-leak residency path** (26 blobs / 15.6 MB, the 11-26/27 lane): **the substrate is simultaneously the hazard** |
| **ANOTHER "ABSENCE OF A FAILURE RECORD IS NOT EVIDENCE OF HEALTH"** | `run_librarian_pass` swallows the exception into `logger.warning` and keeps only `error=<ExcType>` — **the message is discarded** (`pok_librarian.py:1606-1613`); `write_soft_max`, `read_soft_max`, the board notice and the audit insert are **all fail-soft**. One loud path only: the `hard_cap` type/range validation runs **BEFORE** the try (`:1522-1532`) | Empirically **0 failures in 8 runs** — **but from the soft-max row alone, silent failure is INDISTINGUISHABLE from success. Only `maintenance_runs` separates them** |

**Footnote on "correctly dated" — CORRECTED (§5.7).** `pok_query` exposes **no `created_at` field**, but **the DB has it** (`pok_write_gate_ledger.created_at`, `project_operating_knowledge.created_at`) — the field is **simply not surfaced by the tool**. **1,726 rows read earlier than `created_at`** because the two are **two separate clock reads** and `created_at` lags; **`last_verified = created_at` on 0 rows**. ⇒ **The date a reader sees IS approximately the creation date, offset by one clock read — NOT a "last-write" proxy.** (`last_verified` is stamped **at INSERT with no count bump** for 1,730 of 1,737 rows; only 10 rows were ever touched by the echo/verification path — §5.5.)

**Corollary the headline forces:** the finding is **not** that agents ignore lessons. It is that **the house cannot tell whether they receive them.** The first deliverable is an instrument, not a better-behaved agent.

---

## 1. The three questions, answered

### Q1 — Is skill capture / evolution / injection good enough for the worker agent and the dev teams?

**No for the dev teams by construction, and no for the worker by a dead lane.**

| Fact | Surface | Date |
|---|---|---|
| `skill_injection=true` lives on **15 agents**. `worker` **YES**; `developer` **NO**, `sonic-developer` **NO**, `tester` **NO**, `coder` **NO**; `leader`/`ari` **absent** | live payload `agents/*/meta.json` (57 dirs / 55 `meta.json`); `custom_agent_configs` = **0 rows**, so `meta.json` is the only source | 2026-12-02 |
| The flag gates **per-turn skill discovery as well as capture** | `daemon/registry.py` `meta.get` (absent key = false, fail-closed) | — |
| Capture is **ARMED** (`ENSEMBLE_SKILL_CAPTURE_ENABLED=1` in the live process) yet produced **0 rows** with `lineage_origin='captured'` in **14 days**; **no `skill_capture` job has fired since 2026-09-01** | live daemon `/proc/<pid>/environ`, sha256-prefix redacted | 2026-12-02 |
| **The A/B strategy has never selected a winner** — `skill-keeper` lacks the flag, so its pairs can never resolve | `agent-01-skill-injection-flag-scope`; watch #16 | 2026-11-26 |
| **Injection serves DEACTIVATED bodies** — **43/43** usage rows on `is_active=false` skills, all written by workers | watch #22 | 2026-12-01 |
| Project-skill-loader is **enabled by default, indexes 5 files, and has served nothing**: all **26** `project_skill_usage_records` are `selected=false, applied=false, task_succeeded=false` | usage records | 2026-12-02 |

**So the dev teams can neither receive nor capture skills**, and the store they would draw on is serving retired bodies.

### Q2 — Is the snapshot system working good today?

**No — the v0.29.8 fix IS live and the eligible population is wider than advertised, but the traffic is one agent and the yield is unmeasured.**

- **v0.29.8 fix present.** The unique needles "using the stage-2 order" and "LLM selection response was malformed" appear in `daemon.services.snapshot_search_service` **only** (`_llm_select` :620, fallback :726-740) — a malformed stage-3 selection degrades to the stage-2 rerank order, as designed.
- **The third fail-closed-to-empty class is STILL REACHABLE:** `:741-742  if not parsed: return []` — a well-formed `{"selected": []}` returns empty.
- **Nine agents are warm-start eligible** (developer, developer[v2], sonic-reviewer, sonic-tester, tester, video-capturer, video-editor, video-producer, video-verifier); **OBSERVED warm-starts are tester-only, 25/25.** Eligibility is broad and **use** is narrow, so the gap is **use**, not eligibility.
- `snapshot_create_enabled` is an R15 DB metadata setting with a fail-closed default `False` (`daemon/tools/snapshot_tools.py:168`; `snapshot_settings_utils.py:47-82`; `routers/settings.py:738-760`); its effective value is **UNKNOWN** (probe: the settings GET route) although **18 snapshots were created in 14 days**, so capture is effectively on.
- **There is NO instrument anywhere that records that a snapshot was USEFUL** — and per §13(b), the warm/cold receipt is **not persisted in a queryable column**.

### Q3 — Are the many mechanisms efficient, or fragmented?

**Fragmented, and the fragmentation is the problem.** Nine carriers exist, not the six first named: project metadata, project blueprint and critical notes sit alongside snapshot, skill, RAG/KB, the shared context dir and POK.

The one deploy doctrine probed (llmproxy: deploy the backup first, monitor, then the primary) is held in **at least FOUR places with no arbitration** — project metadata `metadata.deploy_authorization.default_flow`, the blueprint's "Live Deployment & Cluster Topology" section ("Rollout (BACKUP FIRST)"), llmproxy CRITICAL NOTES, and POK.

Separate budgets cut **silently**: POK 8 rows per view; a 16,384-char metadata-section cap; skills 1–2; blueprint "16 of 35 sections retained"; llmproxy project metadata's own 16,384-char cap.

---

## 2. THE REVIEW WAS ALREADY DONE ONCE

**Thesis: the house already built the entire governance apparatus for this problem and left every switch off** — and, since the review began, **the gate has become ENFORCING (2026-12-02T08:27:18.690935Z, verified by behaviour) and two were already doing their job** (§2 table). The backlog reads **"111 proposals"** — proposals to *build more* — when the cheap decisive move was to **switch on what exists.**

| Mechanism | Designed | Switched on | Evidence (surface, date) |
|---|---|---|---|
| **Write-time bar** — `POKWriteGateLedger`, reason-required, confirmation gate with typed refusals | ✔ | ✔ **enforcing on the write path** | ACCEPT 480 / MERGE 294 / ASK 10 / REJECT 2 (`pok_census`, 2026-12-02T03:11:45Z); 0 R0 violations across 562 rows / 26 authors |
| **Semantic judge** — arbitrates MERGE/ASK/REJECT on meaning | ✔ | ✔ **ENFORCING since 2026-12-02T08:27:18.690935Z — verified by BEHAVIOUR, not by the stored row** | `pok_gate.semantic_enforcement` flipped **false→true at 2026-12-02T08:27:18.690935Z**. **In shadow**, `_consult_gate` returned early for advisory verdicts (`pok_service.py:844-847`), so **EVERY "MERGE" wrote the CANDIDATE row** — **141/141 delta**, and **15/15 no_delta** created a candidate row within **±10 s** of the merge. The no_delta contract — *"NEVER a write, it stamps the target only"* (`pok_gate.py:1283-1284`) — was **VIOLATED 15 times**, admitting duplicate rows. **The enforcement verdict, verified by behaviour:** **166/166 pre-flip MERGEs wrote through (last at 07:08:45Z) vs 0/12 post-flip delta MERGEs wrote through (first mint 08:47:18Z)**; all 12 required an explicit answer, **9 confirmed and executed**, **3 DECLINED with the target provably untouched** (sealmap's `content_sha256` unchanged); **zero `ASK_SHADOW` rows today**, unlike the 2026-11-26→11-28 shadow era. **No restart occurred and none is needed** — `requires_restart=False` (`settings_service.py:819`), read per call (`pok.py:1539-1557`, `:237-265`), with a verdict-LRU **mode-match guard** (`pok.py:126`, `pok_gate.py:1470-1495`) |
| **Librarian** — derives the soft max, proposes consolidation | ✔ | ✔ **exists, ✔ running** | cadence `POK_LIBRARIAN_INTERVAL_HOURS = 24.0` (`pok_librarian.py:1318`). **`maintenance_runs` proves 8 consecutive successes:** 11-25 02:40 → 11-26 02:48 → 11-27 02:55 → 11-28 03:03 → 11-29 03:06 → 11-30 03:17 → 12-01 04:17:12 → **12-02 04:28:37** — every one `succeeded`, `error_json: null`, `failed: 0`, **25 projects each**. It reads the **boot-applied managed setting** `limits.pok_active_cap_per_project` (default **2048**, `requires_restart=True`; `manager.py:4985-4989` → `pok_librarian.py:1355` → `:1407` → `:1544` → `:472-474`) — **NOT project metadata**; **`pok.soft_max.v1` is the OUTPUT** (read for drift only). It wrote **`soft_max=1728, hard_cap=2048, floor=1152, working_set=864, previous_value=1024`** at **04:28:39Z**. **"THE LIBRARIAN IS STALE" IS RETRACTED** (see §B.1) |
| **Verification column** — `verify_count` on every row | ✔ | ✘ **`verify_count` IS NOT A VERIFICATION — it records "someone re-submitted byte-identical content"; the delta branch still never stamps** | **R33 CORRECTION — IN THIS ORDER: the discipline became REACHABLE at 2026-12-02T08:27:18Z and STILL MEASURES NOTHING — `verify_count` records identical re-assertion, not verification.** **Reachability FIRST:** the 08:27:18Z enforcement made the no_delta stamp path reachable for the first time. **Measurement failure SECOND:** `verify_count` is **not** a judge verdict and **not** a factual verification: its **sole** increment site is `repository.py:1027` (`record_verification`), whose sole call site is `pok.py:644` inside `_stamp_target_verification`, reached **only** from the **no_delta** branch at `pok.py:1277` (the block commented *"── NO-DELTA MERGE = NO WRITE (F2) ──"*). **The 9 supersede successors written today by `ASK_EXECUTED` (`95cdc561, 413bcad8, af2eeda5, bae0e339, 109210b1, 86f705aa, 79fcc3cb, 5b431d4a, 891ddb6f`) ALL have `verify_count = 0`** — `supersede_and_insert` only **carries counters over** (`repository.py:567`), it does not increment. ⇒ **the 3 rows with `verify_count > 0` are identical re-assertions, not verifications** (`self-alarm-01-message-replaces-preamble` 08:48:59 · `sealmap-03-older-base-red-not-attributable` 08:50:18 · `pack-coverage-01-timeout-margin-sizing` 13:32:31 — all post-flip, all in-place stamps on pre-existing rows, all via the no_delta preserve path, none via curation). ⇒ **"Verified outranks unverified" remains UNIMPLEMENTABLE as a SEMANTIC ranking: the counter does not measure verification.** The discipline is now *reachable* (since the flip) but is still not *measuring* anything. `last_verified` remains decoration (`pok-verify-01-last-verified-is-decoration`) |
| **Audience taxonomy** — audience-gated injection | ✔ | ✔ **enforcing** | and it is **what excluded the doctrine from `developer`** while including `sonic-developer`, whom llmproxy's own `team_routing` forbids from llmproxy work entirely (§3.2) |
| **A/B machinery** — pairs, resolver, winner stamping | ✔ | ✘ **never selected a winner** | `skill-keeper` lacks `skill_injection`; 86 pairs, 23 open, 7 groups / 17 UNLINKED (watch #16, 2026-11-26) |
| **Metrics exposition** — central door | ✔ | ✘ **`limits.metrics_enabled=false`** | default, no `db_override` (`settings_get`, 2026-12-02T03:11:45Z) |
| **Settings REPORTING** — `settings_get` / `settings_set` | ✘ **defective — a live defect** | ✘ **misreports per-call keys as boot-frozen** | **R32 — THE SETTINGS REPORTING DEFECT.** `settings_get`'s `value` / `running_value_still` is the **BOOT SNAPSHOT's `applied_value`** (`daemon/tools/settings_tools.py:336-344`); `divergent: true` is literally `applied != resolution["value"]` (`:358`) — *"boot-applied ≠ current DB"*, true and **blind to a per-call-read key**. `settings_set`'s `live: false` / `applies_at: "next daemon restart"` are **FROZEN LITERALS emitted for every key** (`settings_tools.py:136-139`, `:360-397`) regardless of the per-key `spec.requires_restart` — and this key is `requires_restart=False` (`settings_service.py:819`). ⇒ **This misreport produced the "not enforced ⇒ needs a restart" conclusion.** Fix shape: for `requires_restart=False` keys report the live per-call value with `live: true` / `applies_at: now`, or rename the field to `boot_applied_value`. **The defect lives in a TOOL DESCRIPTION, not only in code.** The tool's own documented contract repeats the frozen `live: false` / `applies_at: "next daemon restart"` literal — so **every agent carrying that prompt text inherits the error**. This is why the wrong reading reproduced across two independent readers: the misreport is not a bug you encounter, it is a contract you are handed. Filed as a front-door anomaly (tool-failure, major) with the file:line map |
| **Gate dial** — `pok_gate.merge_policy` | ✔ registered | ✔ **RULED — no row IS the decision** | **R34 — RULED: `pok_gate.merge_policy` STAYS at `ASK_WITH_PROPOSAL` — no row; safe default; and the gate is visibly working under it (9 merges executed, 3 declined with targets untouched).** `"AUTO"` would execute unconfirmed merges and **is not taken**. This is a named dial on the decision list, **not a gap** — the absence of a row is the decision. (`settings_service.py:849-862`, default `ASK_WITH_PROPOSAL`, `requires_restart=False`; with no row the key resolves to its registry default, so every enforced delta merge mints an ASK — the intended behaviour, not a dangling default) |

**Consequence, stated plainly: the remedy existed; the switch WAS the gap — and the gate is now ENFORCING, verified by behaviour (below).**

> **The gate has been ENFORCING since 2026-12-02T08:27:18.690935Z — verified by behaviour, not by the stored row: 166/166 pre-flip MERGEs wrote through (last at 07:08:45Z) while 0/12 post-flip delta MERGEs wrote through (first mint 08:47:18Z); all 12 required an explicit answer, 9 were confirmed and executed, and 3 were DECLINED with the target provably untouched (sealmap's `content_sha256` unchanged). Zero `ASK_SHADOW` rows appear today, unlike the 2026-11-26→11-28 shadow era. No restart occurred and none is needed.**

**The mechanism — one flag, one hinge.** `shadow = not enforcement_on` → `verdict.advisory=True` → `daemon/services/pok_service.py:844-848` short-circuits to `outcome=None` and the write proceeds (shadow write-through). When `advisory=False` the verdict falls through to `AskUpsertOutcome(action="merge", merge_kind="delta", …)` (`pok_service.py:882-905` → `pok.py:1216-1420`) and **must be confirmed**.

**Why no restart is needed:** the key is registered `requires_restart=False` (`daemon/services/settings_service.py:819`) and is read **per call** via `SettingsService.get_overrides()` inside every `pok_upsert` (`pok.py:1539-1557`, `:237-265`). A verdict LRU carries a **mode-match guard** so a SHADOW-era verdict cannot replay after the flip (`pok.py:126`, `pok_gate.py:1470-1495`). **No restart occurred:** unit start 07:16:47Z, `NRestarts=0`, **0 unit start/stop events since 08:27:00**, pid continuous — corroborated independently by the daemon log and by readiness-counter start-time reconstruction at 07:16:53Z.

**CORRECTION to an interim mechanism:** `merge_policy_override` was **NOT** the hinge. It reads exactly one key, `pok_gate.merge_policy`, which has **no row** and therefore resolved to its registry default `ASK_WITH_PROPOSAL` in **both** eras.

**The consequence, verbatim: the remedy existed; the switch was the gap; the gate has been ENFORCING since 2026-12-02T08:27:18.690935Z, verified by behaviour (166/166 pre-flip MERGEs wrote through vs 0/12 post-flip delta MERGEs). `verify_count` did NOT move off 0 as a verification — the 3 nonzero rows are byte-identical re-assertions, not verifications (R33, §5.5).**

The cheap decisive move was **switching on / repairing** — the semantic judge, the verification **write path**, the librarian's derivation window — **not building more.** This is ranked **above every "build a new X" recommendation** (see §12, S1 — S1a is now done).

**NONE OF THE THREE IS STILL A "SWITCH".** The librarian **runs** — it rewrote the payload at **2026-12-02T04:28:39Z** (§2 table; §B.1) — and its failure mode is a **timing window**, not an off switch. The **semantic judge is now enforced** (§2 table). The verification column is worse than "off": **`verify_count` is not a verification at all** — it records a byte-identical re-submission on the no_delta preserve path (R33; §2 table; §5.6). **What remains is not a switch but a MEASUREMENT** — the delta branch has to stamp, and somebody has to verify for a reason the counter can see.

---

## 3. THE DEPLOY ROWS — THE WRONG-AUDIENCE MISS

**THE ORCHESTRATOR HAS IT AND THE HANDS DO NOT.**

The deploy doctrine was **stored, pinned, correctly dated, correctly housed in the right project and correctly retrieved on query** — and it still did not reach the family that acts on it. **The miss is not a budget miss and not a ranking miss.** It is an **audience** miss, plus one residual budget loss on a row that was visible all along.

### 3.0 THE FOUR DEPLOY ROWS, WITH THEIR LABELS

| # | Slug | domain \| audience | Pinned | access_count | last_verified | Why it did not arrive |
|---|---|---|---|---|---|---|
| 1 | **`pipeline-03-deploy-order-daoduc-backup-first`** | `deploy \| operation` | **yes** | **176 → 177 → 178** (three readers, one session) | 2026-11-08T10:05:02Z | **AUDIENCE** — `operation` contains neither `developer` nor `worker` |
| 2 | **`pipeline-01-merge-master-triggers-image-ci`** | `deploy \| both` | no | **5** | 2026-11-08T10:05:02Z | **BUDGET** — visible to `developer`, still not among the injected 8 |
| 3 | **`deploy-authorization-auto-deploy`** | `other \| operation` | no | **2** | — | **AUDIENCE** — `operation` excludes `developer` |
| 4 | **`daoduc-01-chart-renders-recreate`** | `deploy \| operation` | no | — | — | **AUDIENCE** — `operation` excludes `developer` |

**Labelled gap (CLOSED).** All four rows now carry a transcribed slug and label, taken from the probe's own `pok_query` output on llmproxy `54debc61` filtered to `domain=deploy`. Rows 3 and 4 are **counted** (3 of 4 excluded by audience) and are no longer placeholders. **Settling probe:** `pok_query` on llmproxy `54debc61` filtered to `domain=deploy`, reading each row's audience label. **No conclusion in this document set depends on their identities** — the counts (3 audience / 1 budget) are what the conclusions rest on.

**THE MECHANISM CHAIN** — the audience filter runs **FIRST** (`pok_injection.py:318-373`) → `row_is_visible` (`:243-250`) → audience sets (`:149-153`) → pinned tier (`:437-453`). Detail and the three ⇒ lines: **§3.1**.

**POK's audience is ORTHOGONAL to llmproxy's own `team_routing`.** POK **excludes `developer`** while **including `sonic-developer`** — whom llmproxy's own `team_routing` forbids from llmproxy work entirely (**EMPEROR VERBATIM**, directive 2026-11-16 — quoted at §3.6). The governed channel's filter and the project's own routing policy **disagree**, and neither consults the other. Detail: **§3.2**.

**THE ACCEPTANCE-TEST LINE READS AUDIENCE, NOT BUDGET — see §3.1.** **No line in this document set may say the 8-row budget admitted zero deploy rows.** The 8 admitted rows contained no deploy row because **three of the four deploy rows were never eligible** (audience) and the **fourth lost the budget** — the budget is the cause for **one** row out of four, not for the miss as a whole.

**THE BLUEPRINT LEG OF THE ACCEPTANCE TEST IS A BEST CASE.** The blueprint block reached the probe through **per-paragraph BM25 on the task text** (`daemon/_blueprint_scope.py:1-30`). The probe asked about **deploying**, which selected the deploy paragraph. **A routine task that does not say "deploy" would not have received it.** The blueprint leg is an **upper bound** on what that carrier delivers — never a baseline.

### 3.1 THE ACCEPTANCE-TEST LINE READS AUDIENCE, NOT BUDGET

**Two independent instruments** — the front door's `pok_query` on llmproxy and the acceptance probe — agree on the doctrine row:

| Field | Value |
|---|---|
| slug | **`pipeline-03-deploy-order-daoduc-backup-first`** |
| domain \| audience | **deploy \| operation** |
| `pinned` | **true** — pinned rows always load |
| `access_count` | **176** (wanderer) → **177** (front door) → **178** (probe) **in one session** |
| created_by | leader |
| `last_verified` | 2026-11-08T10:05:02Z (**≈ the creation date**, offset by one clock read — §5.7) |

**It EXISTS, is PINNED, and is RETRIEVED on query. It was excluded by its AUDIENCE.**

The mechanism, in order: the audience filter runs **FIRST** — `daemon/services/pok_injection.py:318-373`, `row_is_visible` at `:243-250`, sets at `:149-153` (`operation = {ari, leader, devops, sonic-leader, sonic-developer}`). For `operation` ids the **pinned tier admits first** (`:437-453`).

⇒ **`operation` rows are NEVER candidates for `developer`, `worker` or `wanderer`.**
⇒ **This is a WRONG-AUDIENCE / WRONG-HOME miss — NOT a budget or ranking miss, for the doctrine row.**
⇒ **THE REMEDY IS A ONE-LABEL RELABEL — a CURATOR ACTION, dispatched to project-manager. This review lane stays READ-ONLY on POK.**

**Third confirmation that retrieval manufactures rank:** the doctrine row read **176 → 177 → 178** across three readers in one session, while `last_verified` **never moved**.

### 3.2 Per-family — the Emperor's actual question

| Family | Receives the pinned doctrine? | Why |
|---|---|---|
| **`worker`** | **NO** | in **no audience set at all**; can only ever receive `both` rows — and it is the **largest author population** (237 rows) |
| **`sonic-developer`** | **YES** | in `operation`; the pinned doctrine would be admitted **FIRST** |
| **`developer`** | **NO** (for the doctrine rows) | `operation` does not contain `developer` |
| **`leader`** | **YES** | **`leader` IS in `operation`** |

**PRECISION 1 — carry BOTH branches.** The audience does **NOT** exclude the expert team's own `agent_id`. It **includes `leader`** and **excludes `developer`**. Do **not** read this as "the expert family is precisely the one excluded" — that conflates the **team label** (`leader`, INCLUDED) with the **acting agent** (`developer`, EXCLUDED).

- If the deploying instances run as **`developer`**, the relabel is a **FIX**.
- If they run as **`leader`**, they were **never excluded** and the relabel is a **NO-OP for them**.

**Probe that decides it:** whether the deploying instances run as `leader` or as `developer` children.

### 3.3 PRECISION 2 — the residual that "not a budget miss" would miss

`pipeline-01-merge-master-triggers-image-ci` is **`[deploy | both]`**, `access_count` **5**, `last_verified` **2026-11-08T10:05:02Z** — **visible to the developer, deploy-adjacent, and NOT among the injected 8.**

**One already-`both` deploy row ALSO lost the budget.** So a relabel alone does **not** make the deploy family arrive. The 8 winners' rank keys remain **unread** — the decisive probe.

### 3.4 OBSERVABILITY — the admission rank is not observable

- the rendered block carries **no rank, no score, no candidate count, no dropped-list**;
- output order is **FAMILY-ORDERED, not rank-ordered** — the three `blueprint-0*` rows appear adjacently in slug order.

⇒ **the agent and the operator can see which eight won, and nothing about why.**

### 3.5 THE REFRAME

**THE GOVERNED CHANNEL FILTERS ON WHO THE AGENT IS; THE LOAD-BEARING CHANNELS FILTER ON PROJECT SIZE, ON THE TASK TEXT, OR ON NOTHING — AND NONE OF THOSE CAN TELL WHETHER A FACT IS RELEVANT TO THE READER.**

| Channel | Filter | Can it tell relevance to the reader? |
|---|---|---|
| **POK** (governed) | **who the agent is** (audience set) | **No** — and it is the only carrier with a semantically correct filter (audience = who should know this), **which is exactly what excluded the doctrine from `developer`** |
| **Blueprint** (load-bearing) | **the task text** | No — a routine task that does not name the subject gets nothing |
| **Metadata** (load-bearing) | **project size** | No — and the load-bearing key sheds **first** (§11) |
| **Critical notes** (load-bearing) | **nothing** (per project) | No — everything to everyone |

**Cost risk:** the blueprint path — per-task BM25 plus a per-agent gate — is **the channel the token-cost initiative is separately trimming**, **and** the one whose delivery depends on the task text naming the subject.

### 3.6 The acceptance test — a fresh llmproxy instance

A fresh `developer[v2]` instance was spawned on llmproxy (`54debc61-f61c-4a59-bc02-2310e560a3a9`), cold start, **ZERO tool calls**, reporting only its own injected context.

It received the deploy doctrine through **three** carriers — project metadata, project blueprint, critical notes — and a POK block of **exactly 8 entries** ending "(272 more entries not shown)".

**The overflow line understates the store by 89 rows:** live llmproxy POK holds **369** active rows, so 8 of 369 is a **2.2 %** admission rate, and "(272 more)" is **not a total**.

| # | Block | Gated on | Receipt |
|---|---|---|---|
| 1 | `metadata.deploy_authorization.default_flow` — full sequence | the project — **and, per §11, on the project being small enough** | none |
| 2 | Blueprint "Live Deployment & Cluster Topology" — "Rollout (BACKUP FIRST)" | **the task text** (per-paragraph BM25) | none |
| 3 | Critical notes — live backup-outage constraint | **the project** (automatic, once per instance) | none |
| 4 | POK — 8 of 369 admitted, **and not one of the four deploy rows among them** (3 audience-excluded, 1 budget-lost — §3.0) | **the reader's identity** (audience filter first) | ledger `source=injection` count only |
| 5 | Auto-loaded skill — `dev-strategy`, **injected TWICE, identical** | agent flag | `last_injected_skill_ids` (cleared) |
| 6 | Snapshot — `"[snapshot] started: cold — No matching snapshot (reason: no-hit)"` | agent + version | spawn-time string only |
| 7 | RAG / KB — no `explore()` and no `experience()` call | requires a call | call counts only |

The 8 admitted POK slugs — **none a deploy row:**

`token-grant-axis-omitempty-null-wire` · `anthropic-01-passthrough-client-auth-forward` · `fe-gate-node-modules-from-script-location` · `9router-imggen-quota-wall` · `blueprint-01-stale-main-checkout` · `blueprint-02-core-index-stale` · `blueprint-03-pending-count-blind-to-claims` · `decision-provider-vocabulary`

**Cross-instance corroboration:** the probe's quoted metadata matches the leader's own injected project metadata **byte-for-byte** — the quote is real context, not confabulation.

**Subject correction:** llmproxy `team_routing` reads — **EMPEROR VERBATIM** (directive 2026-11-16) — *"ALL llmproxy work routes to the EXPERT team (agent_id=leader) — NEVER sonic-leader/sonic-developer"* — so the correct subject for any re-run is a fresh **LEADER**.

---

## 4. The mechanism truth table

| Carrier | Fires? | With what result | How would anyone know its content is still true? |
|---|---|---|---|
| Project metadata | yes | full deploy sequence | Nothing compares it at read time; the 16,384-char shedding is construction-time |
| Project blueprint | yes, **if the task names the subject** | "Rollout (BACKUP FIRST)" | The injected copy carries no version stamp; "16 of 35 retained" is construction-time |
| Critical notes | yes — **automatically, to every family** | live backup-outage constraint | The ONLY durable store with a working staleness signal (`days_since_review`, stale flag) — oldest ~70 days, `archive_candidates` empty — and it is not acted on. **Authorship is single-writer (76/76 `leader`); readership is not** |
| POK | yes, **wrong payload** | 8 of 369 admitted, and not one of the four deploy rows among them — **3 audience-excluded, 1 budget-lost** (§3.0) | `verify_count` is **0 on all 1,937 rows** and **the 3 nonzero rows are byte-identical re-assertions, not verifications** (R33); `last_verified` means **"row created or last rewritten at"**, not "verified N times" (§5.5, §5.7) |
| Skills | yes, **wrong body** | one planning-only skill, injected twice; injection serves deactivated bodies | Only `is_active`/`status`, and both desync classes exist (129 status≠active, 79 `is_active=false`, plus one `is_active=false` with `status='active'`) |
| Snapshot | yes, **no hits** | search ran, zero hits | Nothing compares a snapshot's `git_sha` to the current tree at injection |
| RAG/KB | unknown | a remote LightRAG service (`RAG_IS_REQUIRED=true`, 120 s client timeout) with **4 `explore()` zero-result timeouts in 24 h**; no on-disk store on this host | Only by re-ingesting |
| Context dir | no | `context.md` mtime 18 days (ensemble-src) / 70 days (llmproxy); only `planning/` is alive | Writes are recorded but **READS are not recorded at all** |
| Guidelines | yes | 9 documents, 7 of them status "draft", granted to 4 agents | Truth is tied to the release, so a promote is the refresh — but **draft content is served as authority** |

---

---

## 5. THE HISTOGRAM AND THE CAUSAL-CHAIN VERDICT

*(This section carries the mistake-loop audit that was §7 in the previous draft. §7 is now a pointer stub. Nothing was deleted — every row of the original §7 is present here.)*

### 5.1 THE HISTOGRAM — A=2, B=1, C=unresolvable, D=0-by-proof, E=2, UNRESOLVED=3

| Bucket | Meaning | Count | Cases |
|---|---|---|---|
| **A** | capture miss | **2** | case 5 (the pre-flight health check); **the revive/terminalization family** — the v0.31.65 fix's recurrence-check obligation was never captured as a lesson in any store |
| **B** | store miss / wrong home | **1** | case 3 — `skill-evolution-02-winner-stamping`, audience `IMPLEMENTATION` = {leader, developer, sonic-developer}, **excluding both `worker` and the resolver `skill-keeper`** |
| **C** | rank miss | **UNRESOLVABLE — "0" is an artefact, not a measurement** | no per-instance admission receipt; and §3 shows the doctrine row was excluded by **audience**, not rank. `pipeline-01` (§3.3) shows a `both` row losing the budget — so a rank miss is **possible** and **unprovable** |
| **D** | delivery miss | **0 BY PROOF** | three former `D`s reclassified — see §5.2 |
| **E** | not a knowledge miss | **2** | the 2026-12-01 node outage; **the soft-max-path refusal (`f6c40252`)** — a mechanical condition, content UNKNOWN (§B.1) |
| **UNRESOLVED** | arrival unprovable | **3** | cases 1, 2, 4 |

**Why `D=0`:** every former `D` was tested against *"what PROVES the lesson was injected into THAT instance?"* — answer for all three: **nothing**. The only evidence was *"the mechanism exists and could have delivered"* — **D-by-capability, and D-by-capability is not D.** `access_count` is **QUERY-ONLY** ("the sole increment is the repository's `bump_access`, called from the service's `query`; the injection path only READS it as a rank key"), so `access_count=12` is **twelve queries, not twelve injections**.

**Why `C` is not `0`:** `C` requires knowing a row was in the CONSIDERED set but not the ADMITTED set. **Neither set is observable** (§3.4).

> **SUPERSEDED READING (retained for audit, do not cite as current).** *"D=3, B=1–2, A=1, E=2, C=0 — dominated by DELIVERY MISS."* Reclassified 2026-12-02: all three `D`s were **D-by-capability**. Current: **A=2, B=1, C=unresolvable, D=0-by-proof, E=2, UNRESOLVED=3.**

### 5.2 FIVE WORKED CASES

| # | Incident | Prior lesson | Bucket | Why |
|---|---|---|---|---|
| 1 | The v0.32.3 promote (**2026-12-02T00:56:04Z**) killed ≥3 in-flight instances: worker `arm-weekly-row-retry`, coder `plan-home-retry`, sonic-developer `2929b015` (predecessor `e8542988` "died with a zombie turn … produced NOTHING") | `upgrade-01-promote-auto-resume-no-pause` (2026-11-26, CURATED, BOTH, access 12) | **UNRESOLVED** *(was D)* | **Nothing proves the row reached the killed instances.** Auto-resume **did** fire for **4** (`8935d8f1`, `c77a0e6e`, `c63965f7`, `1622fff4`). Cursor: the resume path does **synchronous DB on the main event-loop thread** (`manager.py:16931` → `job_feedback_observer.py:2889` → `:2545` → `job_queue_service.py:1038` → `mission_live_guard.py:475` → `task/repository.py:3139`) |
| 2 | Worker `c29ea64c` (gate-psql2): prior slice "ERRORED and produced ZERO evidence" | `followup-to-completed-is-a-revive` + the 2026-11-25 front-door-freeze note | **UNRESOLVED** | no per-instance receipt |
| 3 | Injection served DEACTIVATED skill bodies — 43/43 usage rows, all by workers (watch #22) | `skill-evolution-02-winner-stamping` (2026-11-22), `IMPLEMENTATION` | **B — STORE MISS** | **provable from the labels alone:** the lesson is addressed to an audience that **excludes both `worker` and the resolver `skill-keeper`** |
| 4 | The 2026-11-26 harness lane shipped the `env -u POSTGRES_*` glob defect and a `#`-comment-inside-a-backslash-continuation split | `gate-fence-01-canonical-26-var-scrub` (2026-11-19, BOTH) + critical notes | **UNRESOLVED** *(was B-or-D)* | the leader-mediated framing is **WITHDRAWN** (§B.2): notes are **automatic on read**. Neither the POK row nor the note is a store miss — arrival is simply **unprovable** |
| 5 | llmproxy BACKUP down **2026-12-01T17:59:43Z**, blocking the backup-first gate | **no pre-existing "check backup health before planning a deploy" lesson in ANY store** | **A** (+ the outage itself **E**) | searched POK, notes, skills, blueprints |

**Standing items:** the **revive/terminalization family** — fixed in v0.31.65, **still recurring 2026-12-01** → **A**: the recurrence-check obligation was **never captured**. Generalisable: *a fix without a recurrence check is an unproven fix — and an uncaptured recurrence check cannot be delivered.*

### 5.3 THE HEADLINE, RESTATED AS A BUCKET STATEMENT

**The dominant bucket is UNRESOLVED — we cannot prove that any lesson ever reached the instance that failed.**
**The finding is not that agents ignore lessons; it is that we cannot tell whether they receive them.**

That redirects the fix from **agent behaviour** to **instrumentation**.

### 5.4 WHAT THE HOUSE IS SHORT OF

**The house is demonstrably not short of memory:** 1038 active POK rows, 941 skill rows, 76 llmproxy notes, 13,110 RAG documents, 4.8 GB of checkpoint blobs. **What it is short of:** (1) a receipt that says **which subject reached which instance**; (2) a delivery channel whose filter can see the **executing family**; (3) any instrument separating "never delivered" from "delivered and ignored".

### 5.5 RETRACTION — the "freshness can be faked by rewriting" reasoning is WRONG

**RETRACTED — the reasoning must not appear anywhere in this document set, and it does not.**

`last_verified` is stamped **at INSERT with NO count bump** for **1,730 of 1,737** rows (`pok_service.py:755`; blame `7404949ef`). Only **10** rows were ever touched by the echo/verification path.

⇒ **`last_verified` means "row created or last rewritten at" — NOT "verified N times".**
⇒ **The substituted proxy is RECENCY OF CREATION — not access, and not a faked signal.**

The earlier clause — *"the substituted proxy is RECENCY OF LAST WRITE … `last_verified` is refreshed by a NO-OP ECHO, so freshness can be faked by rewriting"* — is **withdrawn in full**. The field is a **creation/rewrite** stamp, not a verification stamp. It is not a truth signal, but the reason it is not one is **not** that it can be forged by rewriting: **it never carried a verification count to begin with.**

### 5.6 THE CAUSAL-CHAIN VERDICT — CLAUSE BY CLAUSE

| # | Clause | Verdict | Evidence |
|---|---|---|---|
| 1 | The verify term is constant and cannot discriminate | **CONFIRMED — AND R33 SHARPENS IT: the term does not measure verification at all** | `verify_count=0` on every row — active 1,485 / archived 135 / superseded 299 at the 02:06Z and 03:11Z censuses, and **0 on all 1,937 rows** at the 2026-12-02T08:27:18Z enforcement. **Its sole increment is `repository.py:1027` ← `pok.py:644` ← the no_delta branch (`pok.py:1277`)**, so it records *"someone re-submitted byte-identical content"*, not a verification: the **9 supersede successors written today by `ASK_EXECUTED` all carry `verify_count = 0`** (`supersede_and_insert` only **carries counters over**, `repository.py:567`). ⇒ **the 3 rows above zero are identical re-assertions, not verifications** (§5.5) |
| 2 | `access_count` is retrieval-driven and read as an injection rank key | **CONFIRMED** | "the sole increment is the repository's `bump_access`, called from the service's `query`; the injection path only READS it as a rank key" |
| 3 | Retrieval manufactures rank | **CONFIRMED** | `pipeline-03-deploy-order-daoduc-backup-first` read **176 → 177 → 178** across three readers in one session, while `last_verified` **never moved** |
| 4 | The access term drives admission | **REFUTED** | the query path's selection is **`pinned ∪ floor ∪ BM25`** — **two unpinned rows recur identically in all six deploy queries alongside the pinned row**, a fixed baseline; **access arbitrates only overflow/ties** |
| 5 | "Wrong rows win the budget" | **CONFIRMED — for the one eligible deploy row (`pipeline-01`); cause UNKNOWN** | the row was **visible** (`deploy \| both`) and still not admitted; **the winners' rank keys are unread** (§3.4) |
| 6 | The doctrine does not arrive | **CONFIRMED — two independent causes** | **AUDIENCE** (3 of the 4 deploy rows) **and BUDGET** (the 4th, `pipeline-01`) |
| 7 | `C` is a tuning + verification problem, not an application problem | **CONFIRMED** | the loss happens in **admission** — before the agent sees anything |
| 8 | The chain is ONE mechanism | **CONFIRMED** | one admission chain, two independent exclusion causes |

**R33, IN THE FINDING'S ORDER: the discipline became REACHABLE at 2026-12-02T08:27:18Z and STILL MEASURES NOTHING — `verify_count` records identical re-assertion, not verification.** Reachability is the first half of the finding — the enforcement opened the stamp path; the measurement failure is the second half — the counter does not measure verification. **CONSEQUENCE FOR THE CURE — REORDERED, AND STRENGTHENED (R33).** *"Let a VERIFIED row outrank an unverified one"* is right in spirit but has a precondition it lacks: **`verify_count` is 0 almost everywhere, so the rule compares 0 against 0 and changes nothing.** Worse, and this is the R33 correction: **the counter does not measure verification at all.** Its **sole** increment is `repository.py:1027` ← `pok.py:644` (`_stamp_target_verification`) ← the **no_delta** branch at `pok.py:1277`; the **9 supersede successors written today by `ASK_EXECUTED` all carry `verify_count = 0`** because `supersede_and_insert` only **carries counters over** (`repository.py:567`). So the **3 rows above zero are identical re-assertions, not verifications** — all post-flip, all in-place stamps on pre-existing rows, none via curation. ⇒ **"Verified outranks unverified" remains UNIMPLEMENTABLE as a SEMANTIC ranking**, not merely unswitched. **The cure is, in this order: (1) make the counter measure something — the delta branch must stamp (successor and predecessor), and a supersede must not inherit a clean zero; (2) only then institute a verification PRACTICE; (3) only then the ranking rule.** Any order that starts at (3) produces a rule that compares 0 against 0 forever. **The 2026-12-02T08:27:18.690935Z enforcement made the discipline *reachable*; it did not make it *measuring*.**

### 5.7 DATE FOOTNOTE, CORRECTED

`pok_query` exposes **no `created_at` field** — but **the DB has it**: `pok_write_gate_ledger.created_at` and `project_operating_knowledge.created_at`. **The field is simply not surfaced by the tool**; it is **not** absent from the data.

**1,726 rows read earlier than `created_at`** because the two are **two separate clock reads** and `created_at` lags. **`last_verified = created_at` on 0 rows.**

⇒ **The date a reader sees IS approximately the creation date, offset by one clock read — NOT a "last-write" proxy.**

**Settling probe for any row the tool cannot date (including the two unlabelled deploy rows of §3.0):** read the column directly —
`SELECT entry_id, candidate_slug, created_at FROM pok_write_gate_ledger WHERE phase='RETRIEVAL' ORDER BY created_at DESC;`

---

## 6. Part B — the stores

### B.1 POK — the AT CAP cluster RESOLVED as a **RESTART-WINDOW ARTEFACT**, and the two cap quantities named

**THREE RETRACTIONS, ALL MINE: "AT CAP" ✘ · "the raise is ineffective in practice" ✘ · "THE LIBRARIAN IS STALE" ✘.** This subsection is the corrected version of the one that carried them.

**TWO DIFFERENT QUANTITIES, TWO DIFFERENT SURFACES. They are not two values of one number.**

| Quantity | Value | Surface | Does it gate admission? | State |
|---|---|---|---|---|
| **Admission cap** | **2048** | `settings_get` → `limits.pok_active_cap_per_project` (source: **default**, **no `db_override`**, `requires_restart: true`) | **YES — this gates admission** | **LIVE and effective.** Raised 1024 → 2048, landed **2026-12-01**, origin/latest `471d1c078`. Read at boot: `manager.py:4985-4989` → `config.limits.pok_active_cap_per_project` |
| **Soft max** | `{soft_max 1728, hard_cap 2048, floor 1152, working_set 864, previous_value 1024}` — payload fields `floor`, `hard_cap`, `working_set`, `active_count`, `target_utilization` | project metadata `metadata["pok.soft_max.v1"]`; read via `pok_census` (which reads the **STORED** payload and re-derives nothing — `tools/pok.py:2276-2316`; **`soft_max_inputs` is the LAST WRITER's provenance**, not a live read) | **NO — it refuses nothing.** Utilization-**DERIVED** | **CURRENT — rewritten by the librarian at 2026-12-02T04:28:39Z.** The pre-04:28Z payload (`hard_cap 1024 / floor 1024 / band_floor 1024`, computed 2026-12-01T04:17:15Z) was a **RESTART-WINDOW ARTEFACT, self-healed at 2026-12-02T04:28:39Z** |

**"AT CAP" IS RETRACTED.** Live: **1038 active** against an admission cap of **2048** → **≈50.7 % full**, ACCEPT 480 / MERGE 294 / ASK 10 / REJECT 2 (`pok_census`, **2026-12-02T03:11:45Z**).

**Corroborating that admission is healthy:** `active_count` **ROSE 1025 → 1038** across two censuses (13 rows accepted in 65 minutes), and the front door's two POK writes landed after the first census. **Admission is working normally. CAPTURE IS NOT BLOCKED.**

**"The raise is ineffective in practice" is RETRACTED — that phrasing was wrong.** The raise to 2048 **DID** take effect on admission. What the earlier draft called a stale derivation has been **re-measured and rewritten** (§B.1.1 below).

**"THE LIBRARIAN IS STALE" is RETRACTED — the librarian RAN.** Pass **2026-12-02T04:28:37–04:28:57Z**, status "completed successfully", writing `soft_max=1728, hard_cap=2048, floor=1152, working_set=864, previous_value=1024`. Cadence `POK_LIBRARIAN_INTERVAL_HOURS = 24.0` (`pok_librarian.py:1318`); read site `derive_soft_max(..., hard_cap=…)` (`pok_librarian.py:437-492`; `effective_hard_cap = POK_ACTIVE_CAP_PER_PROJECT if hard_cap is None else hard_cap` `:472-474`). **No board item because `proposals=0`** — that is the librarian behaving correctly, not failing silently.

#### B.1.1 WHY THE CLUSTER LOOKED REAL — the restart-window explanation

| Fact | Consequence |
|---|---|
| The daemon **RESTARTED at boot_epoch 2026-12-02T00:56:12Z** (v0.32.3 promote) | the process that served the **00:38Z "1024-cap" refusal** was the **PRE-RESTART v0.32.1 process** |
| The **02:06Z** census read the **stored payload from the 12-01T04:17:15Z pass** | the census reported a ceiling that had been computed **before** the restart |
| The admission cap and the librarian's `hard_cap` read the **SAME boot field** (`manager.py:4985-4989` → `config.limits.pok_active_cap_per_project`) | they **cannot diverge within one boot** — the divergence was **ACROSS** the restart |
| `app_settings` holds only **3 keys** (no pok cap row) | there was **no DB override**; the **1024 tier was the pre-promote binary's default** |

⇒ **Transient window 00:56Z → 04:28Z: enforcement 2048, stored soft_max 1024.** Every instrument that read the STORED state inside that window produced a false "at cap" reading. **Three of this review's own instruments did exactly that.**

**NEW FINDING (its own row — a generalisable hazard, not a one-off):**

| # | Finding | Why it generalises |
|---|---|---|
| **F-RESTART-WINDOW** | **A restart creates a transient window in which STORED DERIVED STATE and LIVE ENFORCEMENT disagree, and any instrument reading the stored state inside that window produces a false "at cap" reading — three of my instruments did exactly that.** | the librarian runs on a **24 h cadence** and `pok_census` reads the **stored payload** without re-deriving (§0.1). Any cap change, restart or promote opens the same window. The census must therefore report the payload's `computed_at` **beside** the live cap, and treat a payload older than the last boot as **UNKNOWN**, not as a ceiling |

**The intake-disease concern stands on its own and never depended on the cap claim:** **≈41 % duplicate fragmentation of reachable rows** (PM audit, job `f86519a0`, its own measured denominator — **NOT re-verified here**). Keep it. Do **not** let it inherit a "capture is blocked" framing.

**Anomaly `f6c40252` — RE-READ IN PLACE, MECHANISM CORRECTED.** The refusal at **2026-12-02T00:38Z** was served by the **pre-restart v0.32.1 process**, whose admission cap was **1024** (the pre-promote binary default — there was no DB override row). It was therefore an **ordinary admission-cap refusal against the ceiling then in force**, **not** a refusal from a "soft-max path" in a 2048-cap process. The earlier reading of this anomaly is **withdrawn**. It stays an **E-class mechanical condition** with **refused content UNKNOWN** (it is not counted as an A in §7); what changed is the mechanism, not the bucket.

**THREE ACTIVE COUNTS, THREE STORES — NEVER MERGED.** Every active count in this document set carries its **store** and its **as-of** stamp:

| Count | Store | As-of | Surface |
|---|---|---|---|
| **1038** | **agents-ensemble** (project `83da04de…`) POK — a live population | **2026-12-02T03:11:45Z** | `pok_census` |
| **369** | **llmproxy** (project `54debc61…`) POK — a **different project's** live population | **2026-12-02** | `pok_query` / acceptance probe (§3) |
| **343** | the **STORED soft-max payload** `metadata["pok.soft_max.v1"]` → its `active_count` — a **stored derived figure, not a population** | computed **2026-12-01T04:17:15Z** | `pok_census` → `read_soft_max` (reads the payload; **re-derives nothing**) |

⇒ **1038 and 369 are two projects' live populations; 343 is a derived number from an earlier pass.** A reader who writes "the store holds 343" is quoting a derivation the librarian has since rewritten (§B.1). **Never merge these three into one figure.**

Census detail — **store: agents-ensemble** (`pok_census`, 2026-12-02T03:11:45Z): active **1038**; pinned 0 / disputed 0 / curated 1; `never_retrieved` **68**; `zero_verify` **1038**; `no_family` **331**; retrieval ledger **21090** = 18737 injection (89 %) + 2353 query (11 %); working_set 850.
Domains: verify 565 · other 141 · environment 115 · artifact 110 · deploy 91 · catalog 3.
Authors: worker 237 · leader 195 · kb-writer 129 · devops 82 · developer 75 · tester 66 · giter 55 · project-manager 38 · maintenancer 28 · coder 21 · planner 16 · reviewer 12 · skill-keeper 12 · architect 7 · wanderer 2 · tidier 1.

Population history — **do not mix denominators:** 512 @2026-11-23T08:32:36Z · 499 @2026-11-23 12:29Z · 568→573 @2026-11-24T01:53–02:05Z · **1025 @2026-12-02T02:06:56Z (superseded)** · **1038 @2026-12-02T03:11:45Z (current)**.

**The gate is ENFORCING as of 2026-12-02T08:27:18.690935Z — verified by behaviour, not by the stored row** (`pok_gate.semantic_enforcement` false→true; §2). It was **dark** until that instant, and while it was dark a green `pok_upsert` proved **only well-formedness and a claimed reason** — not durability, not novelty. **Now the judge arbitrates MERGE/ASK/REJECT on meaning and the write is refused without confirmation:** 166/166 pre-flip MERGEs wrote through (last 07:08:45Z) vs **0/12** post-flip delta MERGEs wrote through (first mint 08:47:18Z) — 9 confirmed, 3 DECLINED with the target provably untouched. **No restart occurred and none is needed** (§2).

**Machinery, exact locations** (house guideline `docs/guidelines/guideline-pok-durable-vs-rolling-state.md`, v3, 2026-11-24, **DRAFT — NOT RATIFIED**): active cap `pok_service.py:131` (now 2048, `pok_service.py:138` @`7f165db8e`); entry budget 8 (`:149`); char budget 2,900 (`:147`), enforced `pok_injection.py:411-412,506`; write-gate ledger `daemon/repositories/pok/models.py` (`POKWriteGateLedger`; `source` = `"query"` | `"injection"`); gate `daemon/services/pok_gate.py` (ASK threshold 2/3, TTL 1200 s); librarian `daemon/services/pok_librarian.py`; verification `POKRepository.record_verification` (`repository.py:1027`) — reachable **only** via a no-delta MERGE (`daemon/tools/pok.py:1271`, guarded by `merge_kind == "no_delta"`; the **DELTA branch `:1341-1376` never stamps** — see §2 and §5.6); curator `daemon/tools/pok.py:1812` (leader / PM only).

**The four retrieval legs are NOT a funnel** — (1) 568 active @2026-11-24; (2) 431 ever retrieved by queries (`access_count` is query-only); (3) 384 distinct slugs ever injected — a **retention-bounded lower bound** (checkpoint-blob channel, window ≥2026-10-26); (4) 518 cited by exact kebab-token in report content (156 of 1,412 project-scoped reports). Also: **2,650 instance rows carry the `pok_injected` boolean** (measured 2026-12-02; an earlier reading of this review said 2,402 — the flag is **boolean and always true**, `instance_messaging.py:5423-5429`, and is **not** an arrival record: see §0.1).

### B.2 Critical notes — single-writer on the WRITE side, AUTOMATIC on the READ side

`project_cn_list`, leader, llmproxy `54debc61`, 2026-12-02: **76 entries, every one `source_agent="leader"`**, 6 pinned, oldest ≈70 days, `archive_candidates` empty.

**AUTHORSHIP IS NOT READERSHIP.**

| Side | Mechanism | Consequence |
|---|---|---|
| **WRITE** | 76/76 `source_agent="leader"` | a **governance fact**: only the leader authors notes |
| **READ** | notes are built by the **SAME builder as the metadata block** (`context_messages.py:1519-1521`; source `:2236` / orchestrator `:2878`) with **NO agent predicate on the read side** | **EVERY agent working in a project receives that project's notes, regardless of family** |

**Corroboration:** a `developer[v2]` instance **was observed receiving** the backup-outage note on 2026-12-02. And the project description's "manual-only … via leader agent" describes the **write** side.

⇒ **DO NOT resolve B-vs-D into B for note-lessons.** The notes channel reaches every family in the project. Single-writer authorship stays as a **write-side governance fact** only.

**Residual probe (narrowed):** the systematic **reach rate** (what fraction of non-leader instances receive them) and whether **per-turn refresh** occurs — both injected **once per instance** at `instance_messaging.py:4596-4672` (`project_injected`, `graph.py:970-1000`), whereas **POK re-evaluates per turn**.

Their `reference` fields **cross-reference POK slugs** (`ship-04-observe-live-rollback-anchor`, `image-v200-verified-digest`, `pipeline-01`, `artifact-is-container-image`, …) → **the same fact in two stores, the note pointing at the POK row, NO arbitration.**

`df840aa6` — **2026-12-01T19:55:34Z**, critical, **NOT pinned**: "BACKUP llm.daoduc.org DOWN since 2026-12-01T17:59:43Z … backup-first gate cannot pass until recovery", written **2 h after** the outage began.

### B.3 Skills

See §1 Q1. Additional store state (watch #22, 2026-12-01): **941 rows**; **79 `is_active=false`**; **129 `status<>'active'`**; union **130**; crosstab (true,active) 811 · (true,ab_testing) 51 · (false,inactive) 77 · (false,ab_testing) 1 · (false,active) 1 — **both desync classes present**. Watch #16 (2026-11-26): 26 groups / 55 active rows, **7 groups / 17 UNLINKED**, 86 pairs (23 open). Retired fork root `357d3c12` still served **77×/24h** — resolution returns generation 0 and ignores `is_active`. **Fence breach 2026-11-27:** a `skill_fix` job executed on LIVE.

**Correction on the loader:** the project-skill-loader **SHIPPED as v0.28.3**; project metadata still says "parked". **The metadata is stale — record it as such.**

### B.4 Snapshot

See §1 Q2. Plus: a developer was previously warm-started from a **STALE tester snapshot (`3f17d0a1`)** and needed an injected steering note. **No usefulness column exists anywhere.**

### B.5 Memoir, guidelines, RAG, context dir

- **Memoir** (ari only): episodes → DREAM-consolidated claims → beliefs → persona, plus **POIGNANCY SCORING**. The **only** mechanism in the house with a background quality scorer; scoped to **one agent**.
- **Guidelines:** 9 documents, **7 substantive, all status "draft"**; granted to 4 agents (ari, leader, devops, sonic-leader).
- **RAG/KB:** remote LightRAG, `RAG_IS_REQUIRED=true`, 120 s timeout, **4 `explore()` zero-result timeouts in 24 h**, no on-disk store on this host. 13,110 documents @2026-11-24T11:01:01Z (job `f86519a0`). Exact-hash overlap with POK is **0 by construction** (253-char summary, no hash) → **10-row lower bound**.
- **Context dir:** writes recorded in `shared_context_metadata` / `shared_meta_kv`; **reads NOT recorded**.

### B.6 The prior review already exists

Job `f86519a0` = the same review: **≈41 % duplicate fragmentation**, RAG overlap at a **10-row lower bound**, output = `docs/guidelines/guideline-pok-durable-vs-rolling-state.md` (**v3, 2026-11-24, DRAFT — NOT RATIFIED**). Prior artifacts: `.agents/shared/planning/project-operating-knowledge/decisions.md` (A-13); `.agents/shared/planning/pok-write-gate/` (`evidence-rederiv-2026-11-24/kb-writer-trio.md` sha256 `213e743d…c473`; `evidence-rederiv-2026-11-23/funnel-and-agreement.md` sha256 `b55101a3…8ada`).

**And the request is already doctrine:** POK row `learning-engine-01-standing-self-audit` (created_by ari, **2026-12-02T02:10:47Z**, access 0→6) — "every change to a memory mechanism must keep that census truthful, and report→action closure is measured, not asserted." Written **2 h 40 m before this review began**, and never read.

---

## 7. Part C — the mistake-loop audit — **MOVED TO §5**

The mistake-loop audit now lives at **§5**, which is where the end state puts it: the **histogram** (§5.1), the **five worked cases** (§5.2), the **headline restated as a bucket statement** (§5.3), **what the house is short of** (§5.4), the **freshness retraction** (§5.5), the **causal-chain verdict** (§5.6) and the **corrected date footnote** (§5.7). **Nothing was deleted — every row of the original §7 is present in §5.** This stub is retained so that no cross-reference breaks.

---

## 8. Part D — fragmentation

| Class | Count | Members | Shared verdict surface |
|---|---|---|---|
| "System is unhealthy" watchers | **FIVE** | wedge-capture, ram-guard, resource-monitor, llm-stream-watchdog, timeout-monitor | **NONE** — only wedge-capture produces an evidence bundle |
| Liveness / recovery loops | **FOUR** | `mission_live_guard`, `stale_task_recovery`, `stale_pause_sweep`, `report_delivery_recovery` | **NONE** — each can act on the SAME stuck instance |
| Liveness notions | **THREE** | `TaskHeartbeat`, `timeout_monitor`, engine watchdog | — |
| Samplers + listener | 1 census + 1 trend + 1 exposition | `metrics_census.py:476`, `metrics_query/sampler.py:158`, `metrics_listener.py:625` | `limits.metrics_enabled=false` → the door may be **dark while the samplers run** |

**The listing is blind.** `task_schedule_list` (leader, 2026-12-02) returned **0** schedules while a scheduled fire demonstrably ran at **2026-12-02T02:29:58Z** (instance `4d47f524`, `kind:"schedule-fire"`, `key:"job:31c12988-…"`). **Recurring work lives in the JOB QUEUE, not the schedule table.**

**The anomaly surface is 100 % performance:** 15 captures 2026-11-28 → 2026-12-02, all `sustained_cpu` (10) or `sustained_loop_lag` (5) — **zero** about knowledge delivery. **5 distinct boot_epochs in 5 days.**

**Fleet:** live **v0.32.5** (`release_info`: current v0.32.5, previous v0.32.3, `livez` 0.32.5); every instance row carries `metadata.dispatch_intent` (a durable per-instance receipt).

Full abnormality list: `truth-table.md` §4.

---

## 9. ADDITION 1 — the seven-metric spec

| ID | Metric | Surface | Computation | Exists? | Owner |
|---|---|---|---|---|---|
| **M1** | **DELIVERY COVERAGE** | **NEW** two tables — `knowledge_delivery_receipt` + `knowledge_effect`, **four stages** ELIGIBLE → ADMITTED → INJECTED → USED (§9.5) | num `count(DISTINCT subject_id) WHERE admitted=true` · den `count(DISTINCT subject_id) CONSIDERED` · window: per-turn carriers by `work_id`/`turn_id`, per-instance carriers by `instance_id` | **NO** | context-messages service + skill seam + blueprint/metadata/notes seams, **one table, many writers, by `carrier`** |
| **M2** | **APPLICATION RATE** | M1 receipt + application detector | num receipts whose subject is **referenced** in the same-turn output · den `admitted=true` · window: the turn | **NO** (PARTIAL for skills: SERVED ≠ FOLLOWED) | M1 seam + detector |
| **M3** | **RECURRENCE RATE** — the Emperor's metric | `anomaly_reports` + `anomaly_clusters` + `board_items` + the store-existence check across all nine carriers | num incidents whose class already had a lesson **created before** the incident · den all incidents · **7 d rolling** | **PARTIAL** — no incident↔lesson linkage, no stable LESSON-class taxonomy | **the new engine** |
| **M4** | **STORE HEALTH** | `pok_census` + `project_cn_list` + skills tables | active vs **admission cap** **and** vs **soft max** (two numbers); `zero_verify`; `never_retrieved`; `no_family`; curator actions/wk; skills active vs `is_active=false` vs `status<>'active'` | **YES** for POK; **PARTIAL** for notes (no retrieval counter, no verify signal) | no new table |
| **M5** | **SKILL LOOP** | `skills`, `skill_usage`/`skill_metrics`, `skill_ab_tests` | per 7d: captured / injected / **used (per M2)**; pairs opened vs resolved vs **force-resolved**; winners via **≥10 real comparisons** | **PARTIAL-YES**; missing used-vs-served and traffic-vs-force-resolved | no new table |
| **M6** | **SNAPSHOT YIELD** | `snapshots` + warm/cold receipt + task outcomes | warm successes / warm instances, **with a cold control arm**, 7 d | **PARTIAL/NO** — the receipt is **not persisted** (§13b); **no usefulness column at all** | spawn path |
| **M7** | **DEAD-STORE RATE** | `pok_census` (`never_retrieved`) + `project_cn_list` + skills `access_count=0` | never-retrieved / active | **YES** for POK (**68** @2026-12-02T02:06:56Z); **NO** for notes and skills → **UNKNOWN** | no new table |

**Bounds of M2, stated in the spec:** token-match can fire on incidental repetition and miss paraphrase. Cheapest *honest* form, not a true application measure.

### 9.4 The cut list

| Cut | Reason |
|---|---|
| Per-stage snapshot-search counters | they measure the **search**, not the outcome — debugging only |
| A "context dir read" metric | no carrier, no instrument, no instance where it changed an outcome |
| Per-agent-family breakdowns of every weekly metric | families belong in the one-off census |
| Any metric whose denominator is "rows in the store" rather than "instances that received something" | store size measures **intake**, not **compounding** |

### 9.5 THE RECEIPT SPEC — four stages, two tables

**ELIGIBLE → ADMITTED → INJECTED → USED.** A single boolean cannot separate the three failure modes found here: excluded by **audience** (never eligible), excluded by **budget** (eligible, not admitted), **admitted and ignored**.

**TWO WRITE POINTS, NOT ONE.** *(This corrects an earlier single-seam draft of this spec.)* **Neither seam alone suffices:**

| Write point | Seam | What it captures | What it **cannot** see |
|---|---|---|---|
| **W1 — CENTRAL** | `daemon/services/context_messages.py:2528` `assemble_context_messages` — where all four blocks are assembled | **INJECTED for every carrier** — the fact that the block reached the instance | **ELIGIBLE / ADMITTED / `excluded_by`** — the central seam never sees the admission decision |
| **W2 — PER-CARRIER ADMISSION** | each carrier's admission seam (e.g. `pok_injection.py:690`) | **ELIGIBLE / ADMITTED / `excluded_by`** — the admission verdict, and *why* a subject did not win | **INJECTED** — whether the assembled block was actually rendered into the prompt |

⇒ **W1 alone cannot distinguish "excluded by audience" from "admitted and then not injected"; W2 alone cannot distinguish "admitted" from "rendered".** The receipt therefore needs **both**: W2 for the admission verdict, W1 for the delivery verdict. A build that wires only W2 produces a receipt that says what the store *offered*; a build that wires only W1 produces a receipt that says the block *existed* and nothing about what won. **Neither is the receipt this review needs.**

**Table 1 — `knowledge_delivery_receipt`**

| Group | Columns |
|---|---|
| Identity | `id`, `instance_id`, `agent_id`, `project_id`, `work_id`/`turn_id`, `carrier` (enum: `pok`\|`skill`\|`snapshot`\|`blueprint`\|`project_metadata`\|`critical_note`\|`context_dir`\|`guidelines`\|`rag`), `subject_id` (**= the POK ENTRY ID** — `entry_id` → `project_operating_knowledge.id`; **never the slug**, see below), `subject_family`, `store_project_id`, `audience_label` |
| ELIGIBLE | `stage_eligible`, `eligible_count`, `eligible_digest`, `rank_key_decay`, `rank_key_observed`, `rank_key_access` |
| ADMITTED | `stage_admitted`, `admitted_rank`, **`admission_path`** (enum: `pinned`\|`floor`\|`bm25`\|`rank`\|`fallback`), `budget_kind`, `excluded_by` (enum: `null`\|`audience`\|`project_scope`\|`budget_rank`\|`budget_chars`\|`family_full`\|`store_cap`\|`render_truncation`\|`compaction`\|`not_considered`) |
| INJECTED | `stage_injected`, `injected_at`, `render_bytes`, `effect_id` FK |

**Table 2 — `knowledge_effect`:** `id`, `receipt_id` FK, `instance_id`, `carrier`, `subject_id`, `used_signal` (`referenced`\|`procedure_followed`\|`outcome_changed`\|`none`), `evidence` jsonb, `detected_at`, `confidence`.

**Join key** `(instance_id, carrier, subject_id)`; **scope** by `work_id`/`turn_id` for per-turn carriers (POK, skills) and by `instance_id` for per-instance carriers (metadata, notes, blueprint). **`subject_id` is the ENTRY ID — never the slug** (the rule below).

| Concern | Rule |
|---|---|
| **Write points** | **TWO — W1 (central, INJECTED) and W2 (per-carrier admission, ELIGIBLE/ADMITTED).** W1: `context_messages.py:2528` `assemble_context_messages` (all four blocks assembled) — captures **INJECTED for every carrier**. W2: each carrier's admission seam — POK: `pok_injection.py:318-373` + the retrieval recorder at `pok_injection.py:690` — captures **ELIGIBLE / ADMITTED / `excluded_by`**, which the central seam cannot see. **Neither alone suffices** |
| **SUBJECT IDENTITY — JOIN ON `entry_id → id`, NEVER ON `slug`** | **221 slugs carry multiple rows (max 8)** across superseded/archived chains, so **a slug join FANS OUT**. Only `entry_id` resolves 1:1 (**22,899 / 22,899** injection rows → `project_operating_knowledge.id`; **861 distinct entries, 808 distinct slugs**). **Carry the slug only as a denormalised convenience column** |
| **CHEAPEST CORRECT BUILD** | **EXTEND THE EXISTING LEDGER — DO NOT BUILD A NEW TABLE.** See §9.5.1 |
| **Volume** | **O(admitted), NOT O(eligible).** One **admission-summary** row per `(instance, carrier, turn)` carrying `eligible_count` + `eligible_digest` + the **budget params**; one row per admitted subject (≤8 for POK); one per injected subject; plus effect rows. **Eligibility is re-derived** from the store + the recorded reader identity; **the digest is the drift detector** — and **a digest mismatch ⇒ UNKNOWN, never a guess** |
| **Containment** | the write **must NEVER raise into the read path** |
| **MISSING-RECEIPT RULE** | **a missing receipt is UNKNOWN, never "not injected"** — three indistinguishable causes (never written / write failed / instance predates the receipt) — so the classifier carries a **receipt-coverage guard per `(carrier, window)`** and reports UNKNOWN below the declared floor. Without it the classifier **reproduces the exact defaulting error this review corrects** |

---

### 9.5.1 THE CHEAPEST CORRECT BUILD — EXTEND THE EXISTING LEDGER, DO NOT BUILD A NEW TABLE

**A brand-new `knowledge_delivery_receipt` table is the expensive answer. The cheap answer is to extend the ledger the house already writes.**

| # | Change | Where | Note |
|---|---|---|---|
| 1 | **Add a nullable `instance_id` to `pok_write_gate_ledger`** | `daemon/repositories/pok/models.py` | **plus its own `*.sql` migration** — the migration runner is **SQLite-only**, and PG evolves via `_ensure_postgres_columns` |
| 2 | **Add `instance_id=None` to `make_retrieval_recorder`'s signature** | `pok_injection.py:645-651` | the recorder has **no `instance_id` parameter at all** today (§0.1) |
| 3 | **Pass it at the two call sites** | `pok_context.py:207-212` and `pok_ari_seam.py:188-193` | **BOTH SEAMS ALREADY HOLD THE INSTANCE ID AND OMIT IT** (§0.1) |
| 4 | **Thread it through the query-side recorder** | `pok_service.py:1195-1228` ← `tools/pok.py:1731-1737` | the query leg records the same six fields and drops the instance the same way |

**What this does NOT break:** the `uq_pok_ledger_gate_chain` unique index is **untouched** — RETRIEVAL rows carry `gate_id=NULL`; and `append_ledger`'s **credential scrub is unaffected by a UUID**.

**What it buys:** extending the ledger covers **ADMITTED + INJECTED**. The **ELIGIBLE-not-ADMITTED** stage — the **C bucket** — still needs the **candidate-set digest** or an explicit drop record (§9.5, Volume row).

---

## 10. ADDITION 2 — what a building engine would need

### 10.1 Census surfaces per mechanism

| Carrier | Table / series | Receipt column | CAN count | CANNOT |
|---|---|---|---|---|
| SNAPSHOT | `snapshots` (created_at, agent_id, task_summary, git_sha); spawn receipt; task outcomes | spawn string (**not persisted** — §13b) | creations per agent/window | warm-vs-cold yield; usefulness |
| SKILL | `skills` + `skill_usage`/`skill_metrics` (completion-hook shape is the ONLY valid injection discriminator; `applied` mirrors `feedback_applied`; `selected=true` set by both write paths; `last_injected_skill_ids` **cleared** at `record_task_completion` step 3 — 1 of 69 retain) + `skill_ab_tests` | row shape | served / captured / pair state | **used vs served** |
| POK | `POKWriteGateLedger` retrieval rows (`source`) for counts; `pok_injected` boolean per instance | `source=injection`\|`query` (no instance attribution) | injections; instances-injected | **which rows reached an instance** → M1 |
| RAG/KB | `tool_usage_daily` (agent_id + tool_name) | — | calls | whether the answer changed the work |
| CONTEXT DIR | `shared_context_metadata` / `shared_meta_kv` | — | writes | **reads not recorded** |
| METADATA | automatic once per instance (`context_messages.py:1445`, title `:1545`); allowlist `:1159-1174` **excludes `deploy_authorization`**; shed order `:1179-1191` (tiebreak `:1203-1212`/`:1388`); caps 2,000/key + 16,384/section (`:1216-1221`; the 16,384 constant is `POK_METADATA_SECTION_CAP_CHARS` — **line needs re-pinning**, see the note below) | none | nothing at runtime | per-instance delivery; **what was shed** |
| BLUEPRINT | per-paragraph BM25 on the task (`_blueprint_scope.py:1-30`) + per-agent gate (`context_messages.py:2317-2337`) | — | the selection string | per-instance drops; **whether the task named the subject** |
| CRITICAL NOTES | automatic per project, same builder as metadata (`:1519-1521`); 76 rows, all leader-authored (**write side**) | none | count / pinned / stale | per-instance delivery; per-turn refresh |
| GUIDELINES | fixed files; 9 docs, 7 draft; 4 agents | none | — | any delivery |

**RE-PIN NOTE — `POK_METADATA_SECTION_CAP_CHARS`.** Two readers of this review cite **different lines** for the same constant: `context_messages.py:1528` and `context_messages.py:1222`. **The VALUE agrees (16,384); the LINE does not.** Both citations are recorded here and **the line is flagged as NEEDING RE-PINNING** before any build cites it as a location. (This is a location defect, not a value defect — the cap itself is unaffected, and no finding in this review depends on which line holds it.)

### 10.2 The recurrence-bucket taxonomy, implementable

| Bucket | TEST on data the engine can read |
|---|---|
| **A** CAPTURE MISS | store-existence check (class keywords + `created_at < incident_ts` across all nine carriers) yields **ZERO** hits |
| **B** STORE MISS | ≥1 pre-existing hit AND the **audience set does not contain the failing family**. Proven: `skill-evolution-02-winner-stamping` excludes both `worker` and `skill-keeper`; `pipeline-03` excludes `developer`. **Notes are NOT a store-miss carrier** |
| **C** RANK MISS | the lesson is in the carrier's CONSIDERED set but not its ADMITTED set — **UNRESOLVABLE today** |
| **D** DELIVERY MISS | an admission receipt exists for that instance+subject AND the incident still occurred — **requires M1; D-by-capability is not D** |
| **E** NOT A KNOWLEDGE MISS | the class is in an allow-listed mechanical set, or no carrier can represent it |
| **UNRESOLVED** | the receipt-coverage guard reports UNKNOWN for this `(carrier, window)` — **the dominant bucket today** |

### 10.3 What cannot be resolved today

| # | Distinction | Why | What the engine must do |
|---|---|---|---|
| 1 | **C vs D** | no per-instance admission receipt; a `source=injection\|query` ledger is not one | report **UNRESOLVED**, never default to `D` |
| 2 | **A vs E** | no capability rule per class | carry an explicit capability rule |
| 3 | **Applied vs delivered** | unresolvable except partially for skills | M2 as a lower bound, with error modes |
| 4 | **Recurrence counting** | the anomaly vocabulary is a **14-token closed set built for ANOMALY SHAPE** | own LESSON-class taxonomy; **do not reuse the anomaly vocabulary** |
| 5 | **Knowledge staleness** | the 30-day decay can never fire (POK lane launched 2026-11-08); `last_verified` means **"row created or last rewritten at"** — it is **recency of creation, not a verification signal** (§5.5) | **any engine treating `last_verified` as freshness or as a verification count is reading decoration** |
| 6 | **Per-turn refresh of metadata and notes** | both injected once per instance (`instance_messaging.py:4596-4672`) | probe: mutate a note mid-flight on a long-running instance, diff the block |

### 10.4 The precedent the engine inherits

The hourly disk-threshold surface records its own history: *"05:25Z keyword fitted to one lane's phrasing · 05:30Z saturation: unrelated rows silenced the alarm · 05:40Z TYPED KIND VOCABULARY, because … a bare keyword match classifies ANY job whose commission mentions 'worktree'/'reclaim' as a live reclaim."*

**Three independent defects in five minutes: overfit-to-one-lane, saturation-silence, vocabulary-match.** The remedy was a **DETECTOR SCRIPT + TESTS** (job `63dbdad1`) with the rule **repointed at it**. → **The engine must carry a TYPED KIND VOCABULARY, an EXPLICIT SATURATION GUARD, and a testable classifier — not a prompt instruction.**

### 10.5 The consumer path already has a name

POK row `nest-control-01-bg-ari-autonomous-mandate` (2026-12-02T02:22:22Z): *"a report spawns a background ari that implements routine non-critical work with NO board item; only important/critical change escalates; the 12h backoff throttles routine work, never escalation."* Consume it; **an engine that throttles a critical finding violates the doctrine it is built on.**

---

## 11. ADDITION 3 — the self-inspection surface census

**Method point first: THE LISTING IS BLIND.** `task_schedule_list` returned **0** while a fire ran at 2026-12-02T02:29:58Z. Daemon-internal loops are invisible to **both** listings; the only surface that reveals them with file:line is a **stack dump**.

**20 daemon-internal loops observed** in `stacks.txt` (wedge capture `20261202T013138Z-ensemble-vm-sustained_cpu-7207ad70`, 2026-12-02T01:31:38Z), including: `timeout_monitor.py:63` · `engine/watchdog.py:182` · `wedge_capture/watchdog.py:392→:447→:558` → `writer.py:480/586` · `report_delivery_recovery.py:1104` · `stale_pause_sweep.py:556` · `stale_task_recovery.py:212` · `metrics_census.py:476` · `metrics_query/sampler.py:158→:167→:202` + `metrics_listener.py:625` (**blocked in psycopg `wait_conn`** in this capture) · `resource_monitor/sampler.py:1303` + `flusher.py:1052` · `ram_guard/guard.py:713/:484` · `llm_stream_watchdog.py:589→:246` · `worker_pool.py:136/:1508` · `log_sumup.py:294` · **`mission_live_guard.py:475→:1115` (the HOTTEST path)** · `memoir-embed_0`/`memoir-poignancy_0` · `bash-durable-stamp_0/_1` · `db-offload_0..4` · `mcp-procscan_0`/`mcp-secret_0` · `keep-alive-handler` · `main_loop_bridge.py:86→task_processor.py:1880→worker_pool.py:354`.

Capture metrics: MainThread **40.6 %** of process CPU; `executing_turns_count` 7; `checkpoint_blobs` 3967 rows / **4.8 GB**; `checkpoints` 6076 / 113 MB; lag p50 1.00 s / p95 1.76 s / max 4.95 s over 300 samples; `readyz ready=true`; cgroup 4,494 MB current / 6,359 MB peak; RSS 673 MB; 77 threads; pool_max 15, checked_out 0; DB backends 34 (idle 23, active 1, unknown 10).

**Scheduled/external surfaces** (from live surfaces, **not** the schedule listing): the **daily skill-system watch** (Plane ENSEMBLE-27 / `wi-4d1fa093`; #16 2026-11-26, #17 2026-11-26, #22 2026-12-01) — a **diagnosis without decision authority and without a closure metric**; the **tool-usage digest** (a named **false green** — empty allow-list column, artifacts never shipped, gate green via monkeypatched readers, **categories vs tool names**, **evictable canonical home**); the **POK librarian pass** (ONE bounded board item, summary **counts** only — the closest analogue to the engine's report); the **POK census** (the one store-health instrument on a cadence); the **weekly maintainancer lane** (board note 1113); **ari scheduled fires** (`job:31c12988`; hourly `disk-threshold-maintenance-90`, `dispatch_intent.key = "scheduler:4c3a8c87-…:slot:79872542-…"`); the board self-alarm; the anomaly harvest lane (**14-token closed vocabulary**, `max_rows_global=50k`).

**The engine's consolidation problem:** these surfaces are (a) discoverable from **three incompatible places**; (b) writing to **seven different sinks**; (c) **disagreeing about what counts as an incident**. **The engine needs ONE registry — name, trigger, what it checks, output sink, cadence, DEDUPLICATION KEY — or it becomes the fourth "is the system unhealthy" watcher.**

---

## 12. Ranked recommendations

**S1 is ranked above every "build a new X".** It is the review's own conclusion (§2).

| # | Recommendation | Size | Benefit | What breaks if we do nothing |
|---|---|---|---|---|
| **S1** | **SWITCH ON WHAT EXISTS** — (a) `pok_gate.semantic_enforcement=true` — **DONE and VERIFIED BY BEHAVIOUR: ENFORCING since 2026-12-02T08:27:18.690935Z** (166/166 pre-flip MERGEs wrote through vs **0/12** post-flip delta MERGEs wrote through; 9 confirmed, 3 DECLINED with the target untouched; zero `ASK_SHADOW` rows; **no restart occurred or is needed** — §2); (b) make the verification column **measure** something — **OPEN, and R33 sharpens it: `verify_count` is not a verification but a byte-identical re-submission counter** (§2, §5.6); (c) let the librarian **recompute `pok.soft_max.v1`** against the live 2048 admission cap — **DONE: rewritten at 2026-12-02T04:28:39Z** (§B.1) | **cheap** | **highest** — three switches, and the gate becomes semantic, the rank rule becomes computable, the census becomes truthful | (a) and (c) are done; **without (b) the rank rule still compares 0 to 0 on every delta merge** |
| **R1** | **Ship the per-instance delivery receipt** (M1, two tables, four stages, §9.5) | cheap | high — the **only** thing that dissolves UNRESOLVED | every future review repeats this one; the classifier manufactures `D` from missing instrumentation |
| **R2** | **ONE-LABEL RELABEL of the deploy doctrine's audience** — a **CURATOR ACTION, dispatched to project-manager** (this lane stays read-only on POK). **Plus** resolve §3.3: one `both` deploy row also lost the budget | cheap | high — closes the proven B | `developer` can never receive `pipeline-03`; the `both` residual goes unmeasured |
| **R3** | **Make the promote carry in-flight work** — get the resume path's sync DB off the main thread; make the killed-instance case recoverable | cheap | high | 5 boot_epochs in 5 days; each promote can kill ≥3 instances |
| **R4** | **Land the E-6 / A-B fix — or stop claiming the skill system evolves**; close the serves-deactivated defect | medium | high | 941 rows, 79 inactive, 130 status≠active, 7 dual-active families, 23 open pairs; loop stays **anti-corrupting** |
| **R5** | **Cure the intake disease** — ≈41 % duplicate fragmentation of reachable rows (job `f86519a0`), 331 `no_family` | medium | high | **re-noted: this never depended on the cap claim** — the duplication is independent of admission capacity |
| **R6** | **Unify and SHOW the four delivery budgets** — plus **fix the metadata allowlist** so `deploy_authorization` is not first-to-shed (§11) | cheap | medium | every budget cuts silently; a larger project loses the doctrine key first, with no warning |
| **R7** | **Decide the snapshot system's fate** — widen warm-start use (9 eligible, 1 used) and add a usefulness metric, **or** rename it "transcript archive" | medium | medium | 4.8 GB of blobs beside a store with no usefulness column; a stale tester snapshot already served as experience |
| **R8** | **MERGE POK and CRITICAL NOTES** — one arbitration rule | medium | medium | notes cross-reference POK slugs with no arbitration |
| **R9** | **DELETE the decoration** — the `last_verified`/`verify_count` signal (**0 on 1038**) and curate-or-delete the 941-row skill bank | cheap | low-med | a false green misleads every reader |
| **R10** | **Extend MEMOIR beyond ari, or state plainly that dev teams get no episodic memory** | medium | medium | the only background quality scorer stays scoped to one agent, unstated |
| **R11** | **Build the self-inspection registry with a deduplication key** | medium | high | the engine becomes the fourth health watcher |
| **R12** | **TAKE A PER-DIRECTORY WRITE LEASE** — (a) a **write-intent lease** on an agent-edited directory that **refuses a second writer** while a lease is held; (b) a **write-time guard** that **refuses to overwrite a file whose current sha256 differs from the sha256 the writer read** | cheap | high — it converts **silent artifact loss** into a **refusal**, and it is the only recommendation here that protects the *output* of every other recommendation | two lanes target one path and the loser **silently overwrites** the winner's artifact (85,059 bytes replaced by 13,147); the directory is **untracked**, so **git cannot recover it** — the same shape as the deploy doctrine: **a correct artifact that never reached the reader because nothing coordinates who may write where** (§0, §5) |

**R12's place in the ranking — stated, not implied.** It sits **last in the table and first in the cheap-and-independent group** (`R3`, `R9`, `R12` have **no dependencies**). It is ranked below the switches and the receipt because it does **not** answer the Emperor's three questions directly; it is ranked **above every remaining build** because every remaining build produces an artifact that can be **silently lost**. **Half (b) alone — the write-time sha256 guard — would have turned the clobber into a refusal.**

**R3 and R9 have no dependencies.** But **S1 is cheaper than both and larger in effect**: it is three switches (§2).

---

## 13. WHAT THIS REVIEW DID NOT MEASURE

### 13.1 Two genuinely open probes

| # | Open probe | Why it matters | Settling probe |
|---|---|---|---|
| **P1** | **Injection-ledger instance attribution** — does a `source='injection'` ledger row carry `instance_id`? | **This alone splits C from D** and sharpens the whole histogram | **RESOLVED 2026-12-02 — NEGATIVE.** The ledger carries **NO** instance attribution: `grep` over the **whole 646-line** `daemon/repositories/pok/models.py` for `instance_id\|thread_id\|session_id` returns **ZERO matches**, and the injection append persists **exactly six fields**, none of them per-instance (`pok_injection.py:690-699`). **36 instance-bearing tables scanned; the intersection with slug/POK-bearing tables is EMPTY.** Settling probe: `SELECT column_name FROM information_schema.columns WHERE table_name='pok_write_gate_ledger' AND column_name IN ('instance_id','session_id','agent_instance_id')` → **0 rows**. Full per-carrier arrival table: **§0.1** |
| **P2** | Whether `limits.metrics_enabled=false` **blinds the door or only the exposition** | partly answered **at the knob** (false, default, no `db_override`); whether the door can publish anything is separate | read the catalog surface and compare against published series for the F1/F3/F6 families; **the engine lane treats the door's dark state as a finding and keeps its own signals independent of it** |

### 13.2 TWO GAPS KEPT NAMED (they must not vanish into the file)

| Gap | State | Probe |
|---|---|---|
| **The 10–20 commission sample's per-mechanism fire table** — beyond the one acceptance probe | **NOT MEASURED.** `task_schedule_list` returned **0** while a fire ran at 2026-12-02T02:29:58Z; the listing is blind and daemon loops are visible only in a stack dump (§11) | **a direct scheduler-table read** + a 10–20 commission sample |
| **The per-family LIT/DARK numbers** | **NOT MEASURED** | **the skill lineage ledger grouped by author family** |

### 13.3 Other UNKNOWNs, each with its probe

| # | Not measured | Probe |
|---|---|---|
| 1 | Systematic **reach rate** of critical notes to non-leader instances (§B.2) | sample instances across families; count injected-note presence |
| 2 | Whether notes/metadata **refresh per turn** | mutate a note mid-flight; diff the block |
| 3 | **≈41 % duplication** (job `f86519a0`) | re-run the denominator on the current 1038 rows |
| 4 | The librarian's **current consolidation-proposal count** (backlog says 111) | `query_ledger` filtered to `pok-librarian` |
| 5 | The **semantic REJECT rate** | run the judge in shadow over a 30-row sample |
| 6 | `snapshot_create_enabled` effective value | the settings GET route |
| 7 | **Which families run the deploys** (§3.2 Precision 1) | whether deploying instances run as `leader` or `developer` children |
| 8 | **The 8 winners' rank keys** (§3.3, §3.4) | read the block builder / rank function |
| 9 | **Whether any project exceeds the metadata section cap** | enumerate project metadata sizes |
| 10 | LightRAG per-project counts and whether the corpus holds the llmproxy deploy doctrine | remote `/documents` or `/query/data` |
| 11 | The **14-day A/B opened count** | `SELECT count(*) FROM skill_ab_tests WHERE created_at >= '2026-11-18'` |
| 12 | **The slugs of deploy rows 3 and 4** (§3.0 — the two rows that are counted but not transcribed) | `pok_query` on llmproxy `54debc61`, `domain=deploy`, reading each row's audience label |

---

## 14. WHAT WOULD CHANGE THIS ANSWER

| If … | Then … |
|---|---|
| **P1 RESOLVED NEGATIVE — the ledger carries NO `instance_id`** (§0.1) | **C and D stay UNSEPARATED by the existing ledger**: the histogram keeps `C=unresolvable` and `UNRESOLVED=3`, and **R1 does NOT halve** — the per-instance receipt must be **BUILT**, not read out. The absence is now **proven rather than suspected**, which is exactly why R1 is a build and not a query |
| **the deploying instances run as `developer`** | R2's relabel is a **FIX**; if they run as `leader`, it is a **NO-OP for them** (§3.2) |
| **the `both`-audience deploy row (`pipeline-01`) is shown to be rank-excluded** | **C becomes real** and the "not a budget miss" conclusion narrows to the doctrine row only |
| **`snapshot_create_enabled` is off** | the snapshot question gets **simpler and worse** — the archive is not even written; R7 collapses to "delete the claim" |
| **P2 resolves: `metrics_enabled=false` blinds the door** | the metric spine needs **its own counters**; M4/M5 must not be built on the central door |
| **a project above the metadata section cap is found** | §11 stops being a latent risk and becomes a **live silent loss** of `deploy_authorization` |
| **the gate is switched on (S1a)** — **DONE: ENFORCING since 2026-12-02T08:27:18.690935Z, verified by BEHAVIOUR** (§2) | M4's `zero_verify` and M7 move independently of intake; **the 41 % duplication becomes measurable and refusable**. **The first observable effect is behavioural, not a counter:** 166/166 pre-flip MERGEs wrote through vs **0/12** post-flip delta MERGEs wrote through. **`verify_count` did NOT move off 0 as a verification** — the 3 nonzero rows are byte-identical re-assertions (R33) — §2, §5.5, §5.6 |
| **the build runs against the right tree** | the document set lives in `/home/nea/ensemble-src`, a **DETACHED WORKTREE at `bf4bfde6e` (2026-11-14), 1,807 COMMITS BEHIND**, with **no `pok_context.py`, no `pok_librarian.py`, no `POKWriteGateLedger`** — a build there **cannot compile against this subsystem**. ⇒ **BUILD ON `origin/latest` / v0.32.5** (header, §12) |

---

## 15. One live hazard worth acting on

`pgrep -f ensemble-prod | head` latches onto the **DEMO** daemon (pid 1848, **v0.16.3**); the **LIVE** daemon is the **:9797 listener (pid 85225)**. Any fleet probe using that idiom measures the wrong daemon.

---

*End of findings. Companion: `truth-table.md` · `architecture-recommendation.md`*

---

## THE FINDING APPLIED TO ITSELF

**(a) The artifact sits in an UNTRACKED directory — and that is the finding applied to itself.** `git status --porcelain -- .agents/shared/planning/` reports `?? .agents/shared/planning/experience-architecture-review/` (and `?? .agents/shared/planning/snapshot-forensics/` — the sibling lane's directory, untracked as well); every other planning directory under `.agents/shared/planning/` is tracked. **A review about unrecoverable overwrites that sits in an untracked directory is the finding applied to itself** — the very condition it documents is the condition that would make its own loss unrecoverable. **Build-lane instruction, one line, no build required:** `git add` the directory. (For the record: an earlier 85,059-byte version of this document was overwritten by a second writer lane working from a stale brief, and git could not recover it for exactly this reason.)

**(b) The rogue-containment guard refusal is a POSITIVE finding.** During this review a worker lane attempted `eval "$(grep … .env)"` and the **rogue-containment overlay guard REFUSED it** — dynamic/unresolvable construct, nothing executed — and the lane **re-ran it with a static awk-only form and attempted no bypass**. Record it as evidence that the house's containment can work end to end: **refusal, no bypass, compliant re-run.** Static construction is the only path the guard admits.
