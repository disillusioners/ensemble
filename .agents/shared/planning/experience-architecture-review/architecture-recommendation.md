READER: the backbone engine build lane (job 711d4688). Self-contained — does not depend on any conversation context.

# Architecture Recommendation — Metric Spec, Weekly Ritual, Ranked Recommendations

**Review date:** 2026-12-02 · **Reviewer:** leader (project agents-ensemble `83da04de-a410-4fb5-9e92-251a99d28a52`) · **Live release:** **v0.32.5** (`release_info`: current v0.32.5, previous v0.32.3, `livez` 0.32.5).
> ⛔ **BUILD TARGET — READ BEFORE WRITING ANY CODE AGAINST THIS DOCUMENT.** This document set lives in `/home/nea/ensemble-src`, which is a **DETACHED WORKTREE at `bf4bfde6e` (2026-11-14), 1,807 COMMITS BEHIND** the live tree. That tree contains **no `pok_context.py`, no `pok_librarian.py`, no `POKWriteGateLedger`** — it **cannot compile against this subsystem**. ⇒ **BUILD ON `origin/latest` / v0.32.5, NOT on `/home/nea/ensemble-src`.** Every `file:line` citation here is a citation into the **live tree (v0.32.5)**. **This is a live trap for the build lane, so it is stated at the top, not in a footnote.**
**Companion files:** `findings.md` (answers, acceptance probe, Parts A–D, the three engine inputs) · `truth-table.md` (per-carrier verdicts, fragmentation map, authority ruling, Part D abnormality list).

**Scope of this document:** three deliverables and nothing else — (1) the seven-metric spec stated so a program can implement it, (2) the weekly self-review ritual, (3) the ranked costed recommendations including what to DELETE and what to MERGE.

**Cost vocabulary:** `cheap` = one seam, one table or one flag, no schema migration beyond a single table. `medium` = crosses two or more services, or needs a data migration. `heavy` = needs a new subsystem or a change to the promote path's contract.

---

## 1. The implementable metric spec

Seven metrics. **Keep the set at seven.** Every addition must displace an existing one, in writing, with a reason.

### 1.1 The spec table

| ID | Metric | Exact surface | Computation | Exists today? | Owner |
|---|---|---|---|---|---|
| **M1** | **DELIVERY COVERAGE** — is experience reaching agents at all? | **NEW two-table receipt spec** — `knowledge_delivery_receipt` + `knowledge_effect`, **four stages** ELIGIBLE → ADMITTED → INJECTED → USED, join key `(instance_id, carrier, subject_id)`. Full column list: **`findings.md` §9.5** | num `count(DISTINCT subject_id) WHERE admitted=true` · den `count(DISTINCT subject_id) CONSIDERED` · window **the instance's turn** (per-turn carriers) / **the instance** (per-instance carriers) | **NO — must be created** | the daemon's **context-messages service** (the seam that builds the POK block) + the skill-injection seam + the blueprint / metadata / notes seams. **ONE table, several writers, distinguished by `carrier`.** Write point: **AT THE ADMISSION DECISION**, inside each carrier's own seam |
| **M2** | **APPLICATION RATE** — delivered, or delivered-and-ignored? | the M1 receipt + an **application detector** over the instance's output | num receipts where the injected subject was demonstrably **REFERENCED** in the agent's output in the same turn — cheapest honest form: a distinctive token from the injected body appearing in the output · den receipts `admitted=true` · window the turn | **NO** for POK / notes / blueprint / metadata; **PARTIAL** for skills (the receipt proves SERVED, not FOLLOWED) | the M1 seam + the detector |
| **M3** | **RECURRENCE RATE** — **THE EMPEROR'S METRIC**: are we repeating mistakes we already paid for? | `anomaly_reports` + `anomaly_clusters` (category, created_at, agent_id) + `board_items` (open defects) + the **store-existence check** across POK / critical notes / skills / blueprints | num incidents whose class ALREADY had a recorded lesson, created **BEFORE** the incident timestamp · den **all incidents in the window** · window **7 days rolling** | **PARTIAL** — the incident tables exist and the lesson-existence check is doable with the POK / critical-notes tools; what does NOT exist is any **linkage** between an incident and a prior lesson, nor a stable **LESSON-class taxonomy** | **the new engine** — this is the engine's core output |
| **M4** | **STORE HEALTH** | `pok_census` (exists, daily, curator-only) + `project_cn_list` + the skills tables | active_count vs **the admission cap** (`limits.pok_active_cap_per_project` = 2048 — gates admission) **and** vs **the soft max** (`metadata["pok.soft_max.v1"]` — utilization-derived, refuses nothing): **two numbers, two surfaces** · `populations.zero_verify` · `populations.never_retrieved` · `populations.no_family` · curator actions/week · (skills) active vs `is_active=false` vs `status<>'active'` | **YES** for POK — the census returns all of it; **PARTIAL** for critical notes — `project_cn_list` gives count / pinned / stale / days_since_review / superseded but **NO retrieval counter and NO verify signal** | no new table |
| **M5** | **SKILL LOOP** | `skills`, `skill_usage` / `skill_metrics`, `skill_ab_tests` | per 7d: captured / injected / **used (per M2, NOT per receipt)**; A/B pairs **opened vs resolved vs FORCE-resolved**; winners selected via **≥10 real comparisons** | **PARTIAL-YES**; MISSING: "used" vs "served", and **traffic-resolved vs force-resolved** (watch #16 proved the 7-day stall sweep's `comparisons=0` test is a both-arm-routing counter, not traffic) | no new table |
| **M6** | **SNAPSHOT YIELD** | `snapshots` + the spawn-time warm/cold receipt + task outcomes | num warm-started instances whose task succeeded · den warm-started instances · **CONTROL ARM: cold instances' success rate, same window** · window 7d | **PARTIAL/NO** — the warm/cold fact is at best a transcript tool-return string (**persistence in a queryable column is OPEN**); the task outcome IS available. If not persisted it **MUST BE CREATED** (a column or small table written at spawn). **There is NO usefulness column at all — that absence is the finding.** | the spawn path |
| **M7** | **DEAD-STORE RATE** | `pok_census` (`never_retrieved`) + `project_cn_list` + skills rows with `access_count=0` | num rows never retrieved · den total active rows | **YES** for POK (**68** @2026-12-02T02:06:56Z); **NO** for critical notes and **NO** for skills — mark **UNKNOWN**, do not approximate | no new table |

### 1.2 Build order and gates

| Order | Build | Gate before the next step |
|---|---|---|
| 1 | **M1** receipt tables + writers for all carriers, **written at the admission decision** | a single turn produces ≥1 admission-summary row per delivering carrier, **one row per admitted subject**, and **one per injected subject**; `carrier` distinguishes them; `excluded_by` is populated for every non-admitted subject |
| 2 | **M7 + M4** (both already computable) | both report on the first run with no new code beyond a query |
| 3 | **M6** persistence (column or small table at spawn) | warm/cold is queryable per instance; the control arm computes |
| 4 | **M3** classifier + LESSON-class taxonomy + **receipt-coverage guard** | the classifier reproduces this review's five worked cases (`findings.md` §5.2) with the same buckets — **including `UNRESOLVED=3`** — and reports UNKNOWN, never `D`, for any carrier/window below the coverage floor |
| 5 | **M5** skill-loop counters | "used" and "served" are separate columns; force-resolved is distinguishable from traffic-resolved |
| 6 | **M2** application detector | reports its own error modes; never reported without them |

**Do not build M3 before M1.** Without the M1 receipt, C and D cannot be separated and M3 degenerates into a residual counter that cannot attribute a repeat to its cause.

### 1.3 Non-negotiable constraints on the spec

| # | Constraint | Why |
|---|---|---|
| C-1 | **M1 is ONE table with a `carrier` column** — not M1a…M1f per-carrier variants | six tables is six chances to drift; one table is one join |
| C-2 | **The POK retrieval ledger is NOT a substitute for M1** | it has no instance attribution — it counts, it does not deliver |
| C-3 | **M2 must state its own bounds in its own output** | token-match can fire on incidental repetition and can miss paraphrase; an unstated bound becomes a false green |
| C-4 | **M3 must report `UNRESOLVED` as its own bucket — and it will be the largest one until M1 exists** | no per-instance admission receipt exists, so "ranked out" (C) and "injected and ignored" (D) are indistinguishable **from the incident side**. A report that omits UNRESOLVED is claiming a precision the instruments do not have |
| C-5 | **M3 must carry its OWN LESSON-class taxonomy** and must NOT reuse the anomaly vocabulary | the anomaly vocabulary is a **14-token closed set built for ANOMALY SHAPE** — two incidents sharing a lesson land in different categories |
| C-6 | **M3 must carry a TYPED KIND VOCABULARY and an EXPLICIT SATURATION GUARD** | precedent: the disk-threshold surface hit three independent defects in five minutes — overfit-to-one-lane, saturation-silence, vocabulary-match (`findings.md` §8.5) |
| C-7 | **Nothing may treat `last_verified` as freshness or as a verification count — and nothing may treat `verify_count` as a verification (R33)** | `verify_count=0` on all **1,937** rows at the enforcement instant, and **the 3 nonzero rows are byte-identical re-assertions**, not verifications: the sole increment is `repository.py:1027` ← `pok.py:644` ← the **no_delta** branch (`pok.py:1277`), and the **9 supersede successors written today by `ASK_EXECUTED` all carry `verify_count = 0`** (`supersede_and_insert` only carries counters over, `repository.py:567`). `last_verified` is stamped **at INSERT with no count bump** for 1,730 of 1,737 rows (`pok_service.py:755`; blame `7404949ef`) ⇒ it means **"row created or last rewritten at"** — **recency of creation**, not a truth signal (`findings.md` §5.5) |
| C-8 | **M6 must always publish its control arm** | a warm-start success rate without a cold baseline is not a yield |
| C-9 | **THE MISSING-RECEIPT RULE: a missing receipt is UNKNOWN, never "not injected"** | the classifier must carry a **receipt-coverage guard per `(carrier, window)`**, reporting **UNKNOWN** for any incident in a carrier/window below the declared floor. **Without that guard the classifier reproduces exactly the defaulting error this revision corrects** — it reads "no receipt" as "no delivery" and manufactures `D` out of an absence of instrumentation |
| C-10 | **M1's write must NEVER raise into the read path** | the house's own containment rule for the POK ledger; a receipting failure must degrade to "no receipt", never to a failed injection |
| C-11 | **Eligibility is re-derived, not persisted per subject** | write **one admission-summary row per `(instance, carrier, turn)`** carrying `eligible_count` + `eligible_digest`; the digest is the drift detector. One row per eligible subject would be a write amplification the read path cannot absorb |
| C-12 | **Per-instance carriers are keyed by `instance_id`, per-turn carriers by `work_id`/`turn_id`** | metadata and notes are injected **once per instance** (`instance_messaging.py:4596-4672`; `graph.py:970-1000`), so a per-turn key would be meaningless for them |

### 1.4 The cut list

| Cut | Reason |
|---|---|
| Per-stage snapshot-search counters (stage-1 BM25 / stage-2 hybrid / stage-3 LLM) | they measure the **search**, not the **outcome** — keep as debugging only |
| A "context dir read" metric | no carrier, no instrument, no instance where it changed an outcome |
| Per-agent-family breakdowns of every weekly metric | families belong in the **one-off census**; the weekly instrument stays at seven numbers |
| Any metric whose denominator is "rows in the store" rather than "instances that received something" | a store-size metric measures **intake**, not **compounding** |

---

## 2. The weekly self-review ritual

### 2.1 What it is

One recurring job. **Not** a schedule-table entry — the schedule listing is blind (`task_schedule_list` returned **0** rows on 2026-12-02 while a scheduled fire demonstrably ran at 2026-12-02T02:29:58Z, instance `4d47f524`). It must be registered in the **job queue** and in the self-inspection registry (R11), with a deduplication key.

### 2.2 Cadence and window

| Property | Value |
|---|---|
| Cadence | weekly |
| Metric window | 7 days rolling |
| Store-health snapshot | the census values at run time, stamped with `computed_at` — **never** a cached soft_max |
| Incident window | 7 days rolling |
| Output | the seven numbers + the bucket histogram + a disposition ledger |

### 2.3 Durable state — a first-order requirement

**The scheduler creates a NEW instance per firing** under a slot key (`dispatch_intent.key = "scheduler:4c3a8c87-…:slot:79872542-…"`, minted_at 2026-12-02T03:07:00Z). A recurring self-inspection surface therefore **CANNOT accumulate state across firings** unless it writes it somewhere durable.

The ritual must persist its own state in exactly one of:
- a **`maintenance_runs` row** with `section='experience-review'` — **the house precedent is the POK librarian**, which already writes `section='pok-librarian'`;
- a **board item**;
- **KV**.

**Never in-instance memory.** A ritual that cannot remember last week cannot measure a trend, and M3 is a trend metric.

### 2.4 Inputs

| Input | Surface | Note |
|---|---|---|
| M1–M7 | §1.1 | M1 is the prerequisite |
| Store censuses | `pok_census`, `project_cn_list`, skills tables | stamp `computed_at`; treat soft_max as a run parameter |
| Incidents | `anomaly_reports`, `anomaly_clusters`, `board_items` (open defects) | the anomaly vocabulary is **shape**, not lesson class |
| Lesson existence | POK / critical notes / skills / blueprints | the store-existence check across all nine carriers |
| Prior week's run | the durable state from §2.3 | for the trend |

### 2.5 Output shape — seven numbers and a histogram

```
WEEKLY EXPERIENCE REVIEW — <week ending YYYY-MM-DD>
  M1 delivery coverage        <num/den  (xx.x%)>   per-carrier breakdown
  M2 application rate         <num/den  (xx.x%)>   WITH stated error modes
  M3 recurrence rate          <num/den  (xx.x%)>   THE METRIC
      bucket A           capture miss          <n>
      bucket B           store miss            <n>
      bucket C           rank miss             <n>   <- only once M1 exists; else folded into UNRESOLVED
      bucket D           delivery miss         <n>   <- only once M1 exists; else folded into UNRESOLVED
      bucket E           not a knowledge miss  <n>
      bucket UNRESOLVED  arrival unprovable    <n>   <- MUST be reported, never defaulted
      receipt coverage   per (carrier, window) <pct> <- any carrier/window below floor => UNKNOWN
  M4 store health             active <n> / effective_cap <n> / soft_max <n> / zero_verify <n> / never_retrieved <n> / no_family <n>
  M5 skill loop               captured <n> / injected <n> / used <n> / pairs open <n> resolved <n> force-resolved <n>
  M6 snapshot yield           warm <n>/<n> (xx%)  vs cold <n>/<n> (xx%)   control arm REQUIRED
  M7 dead-store rate          <n>/<n>  (xx.x%)   POK only; notes UNKNOWN; skills UNKNOWN

  DISPOSITION LEDGER — <one row per finding: class | evidence | action | owner | closes when>
```

**The report must be portable without the daemon acting, and secret-free** (Emperor posture constraint, 2026-12-02). Report + actions + disposition ledger travel together; forwardable detail carries no secret.

**Two lines in that shape are non-negotiable:**
- **`bucket UNRESOLVED` MUST be printed**, even when it is the largest number. A report that omits it is claiming a precision the instruments do not have.
- **`receipt coverage` MUST be printed per `(carrier, window)`.** Any carrier/window below the declared floor forces **UNKNOWN** for every incident in it — never a silent `D`.

**M4 must publish `effective_cap` and `soft_max` as two separate numbers, each with its surface.** They are two quantities from two sources, and **only the admission cap is enforced**: `effective_cap` = `limits.pok_active_cap_per_project` = **2048** (`settings_get`: default, no `db_override`, `requires_restart true`) — **gates admission**; `soft_max` = `metadata["pok.soft_max.v1"]` — **utilization-derived, refuses nothing** (`pok_census` reads the **stored** payload and re-derives nothing). The 2026-12-02 finding is that a **stored, retired payload was being READ as if it were the enforced ceiling** — the divergence was **across the 2026-12-02T00:56:12Z restart**, and the librarian **self-healed it at 04:28:39Z** (`soft_max 1728 / hard_cap 2048 / floor 1152 / working_set 864`). **Within one boot the two cannot diverge** — they read the same boot field.

### 2.6 The consumer path — consume the doctrine, do not re-invent it

POK row `nest-control-01-bg-ari-autonomous-mandate` (created_by ari, **2026-12-02T02:22:22Z**, audience operation):

> "a report spawns a background ari that implements routine non-critical work with NO board item; only important/critical change escalates; the 12h backoff throttles routine work, never escalation."

The build lane's consumer-path probe asks about a **12-HOUR BACKOFF** — that IS this doctrine. **Honour the qualifier:** the backoff throttles **ROUTINE** work and **NEVER** escalation.

**An engine that throttles a critical finding would violate the doctrine it is built on.** Concretely: a `D` bucket with a live production impact (a killed instance, a served deactivated body, a blocking gate) escalates immediately; a `B` bucket of cosmetic duplication rides the 12h backoff.

### 2.7 Classification must leave the prompt

Precedent (`findings.md` §8.5): the disk-threshold surface's own initiative message records three independent defects in five minutes — overfit-to-one-lane, saturation-silence, vocabulary-match. Its remedy was a **DETECTOR SCRIPT + TESTS** (job `63dbdad1`) with the rule **REPOINTED at it**.

**The ritual's classifier must be a script with tests, not a prompt instruction.** A prompt-level classifier cannot be regression-tested and will reproduce the overfit-saturation-vocabulary triple.

### 2.8 The ritual must not become the fourth health watcher

| Must not | Because |
|---|---|
| emit "the system is unhealthy" verdicts | five watchers already do that, with no shared verdict surface (D-23) |
| act on a stuck instance | four liveness loops already can, on the same instance (D-24) |
| duplicate the POK librarian's board item | the librarian already emits ONE bounded board item per pass with summary COUNTS — **the engine's job is to give it a richer payload, not to duplicate it** |
| write to a seventh sink without registering | §2.1 + R11 |

**Registration is mandatory:** name, trigger, what it checks, output sink, cadence, and a **deduplication key**.

### 2.9 The ritual's own acceptance test

| Check | Pass condition |
|---|---|
| It runs | one durable state row per week, consecutive, in the job queue |
| It measures | all seven numbers present; M6 publishes its control arm; M2 publishes its error modes |
| It classifies | reproduces the five worked cases in `findings.md` §5.2 with the same buckets — **including `UNRESOLVED=3`**; and reports `UNKNOWN`, never `D`, for any carrier/window below the coverage floor |
| It closes | at least **one** disposition-ledger row per cycle reaches `closes when` — **measured, not asserted** (POK `learning-engine-01-standing-self-audit`) |
| It compounds | M3 falls across ≥3 consecutive cycles, or the report says why it did not |

**A ritual that reports but never closes is a sixth diagnosis without decision authority** — the exact shape of watch #16 / #17 / #22 (abnormality D-35).

---

## 3. Ranked costed recommendations

Ranked. `Size` is cost; `Benefit` is estimated effect on the three Emperor questions; `What breaks` is the cost of inaction.

> **S1 OUTRANKS EVERYTHING BELOW IT.** The review's own conclusion (`findings.md` §2) is that **the remedy already exists and the switches are off**. A "build a new X" recommendation that ranks above a switch-on recommendation is a mis-ordering. **S1 is ranked first, and that ranking is deliberate.**

| # | Recommendation | Size | Estimated benefit | What breaks if we do nothing | Depends on | Proves it landed |
|---|---|---|---|---|---|---|
| **S1** | **SWITCH ON WHAT EXISTS** — (a) `pok_gate.semantic_enforcement=true` — **DONE and VERIFIED BY BEHAVIOUR: ENFORCING since 2026-12-02T08:27:18.690935Z** (166/166 pre-flip MERGEs wrote through vs **0/12** post-flip delta MERGEs wrote through; 9 confirmed, 3 DECLINED with the target untouched; zero `ASK_SHADOW` rows; **no restart occurred or is needed**); (b) make the verification column **measure** something — **OPEN; R33: `verify_count` is not a verification but a byte-identical re-submission counter**; (c) let the librarian **recompute `pok.soft_max.v1`** against the live 2048 admission cap — **DONE: rewritten at 2026-12-02T04:28:39Z** | **cheap** | **highest** — three switches, and the gate becomes semantic, the rank rule becomes computable, the census becomes truthful | (a) and (c) are done; **without (b) the rank rule still compares 0 to 0 on every delta merge** | — | semantic verdicts appear in the gate ledger; `verify_count` measures a real verification (R33); `soft_max_inputs.hard_cap` == 2048 |
| **R1** | **Ship the per-instance delivery receipt** — **two tables as the FALLBACK** (`knowledge_delivery_receipt` + `knowledge_effect`), four stages, written **at the admission decision**, distinguished by `carrier` (M1, full spec `findings.md` §9.5). **THE CHEAPER PATH COMES FIRST (`findings.md` §9.5.1): EXTEND THE EXISTING LEDGER — do NOT build a brand-new receipt table.** Add a nullable `instance_id` to `pok_write_gate_ledger` (plus its own `*.sql` migration — the runner is SQLite-only, PG evolves via `_ensure_postgres_columns`); add `instance_id=None` to `make_retrieval_recorder`'s signature (`daemon/services/pok_injection.py:645-651`); pass it at `pok_context.py:207-212` and `pok_ari_seam.py:188-193`; thread it through the query-side recorder (`pok_service.py:1195-1228` ← `tools/pok.py:1731-1737`). **Both seams already hold the instance id and omit it.** The `uq_pok_ledger_gate_chain` unique index is untouched (RETRIEVAL rows carry `gate_id=NULL`) and `append_ledger`'s credential scrub is unaffected by a UUID. **A brand-new receipt table is the fallback, not the first choice.** | **cheap** | **high** — unlocks M1, M2, M3, M6 and **separates C from D**; it is the only thing that dissolves the dominant `UNRESOLVED` bucket | the histogram stays **unprovable past UNRESOLVED**; **every future review repeats this one**; and **the classifier will manufacture `D` out of missing instrumentation** unless C-9's coverage guard exists | — | a single turn produces ≥1 admission-summary row per delivering carrier, one row per admitted subject, one per injected subject |
| **R2** | **ONE-LABEL RELABEL of the deploy doctrine's audience** — a **CURATOR ACTION, dispatched to project-manager; this review lane stays READ-ONLY on POK.** `operation` contains `leader` and **excludes `developer`**; `worker` is in no set. **Plus resolve the `both` residual** (§5.3: `pipeline-01` also lost the budget) | **cheap** | **high** — closes the one **proven** B-bucket | `developer` can never receive `pipeline-03`; the `both` residual goes unmeasured; case 3 repeats | — | a `developer` instance's injected POK block contains `pipeline-03-deploy-order-daoduc-backup-first` |
| **R3** | **Make the promote carry in-flight work** — get the resume path's synchronous DB off the main thread (hot stack `manager.py:16931` → `task/repository.py:3139`) and make the killed-instance case recoverable | **cheap** | **high** — removes the mechanical component of the promote-kill class | the daemon restarted **5 times in 5 days** (5 boot_epochs); each restart can kill ≥3 instances; the class repeats on every promote | — | a promote with ≥1 in-flight instance loses **zero** work; MainThread CPU in the resume path drops below the capture's **40.6 %** |
| **R4** | **Land the E-6 / A-B fix, or stop claiming the skill system evolves** — and close the injection-serves-deactivated defect | **medium** | **high** — Q1 flips from NO to yes-or-no | 941 rows, 79 `is_active=false`, 130 `status<>'active'`, **7 families with two active same-name rows**, **23 open pairs**, the skill-keeper flag blocker — **the A/B strategy has never selected a winner**; and injection serving deactivated bodies makes the loop **anti-corrupting** | — | A/B resolves a winner via ≥10 real comparisons; zero deactivated bodies served in 7d |
| **R5** | **Cure the intake disease** — ≈41 % duplicate fragmentation of reachable rows (job `f86519a0`, its own denominator), 331 `no_family`. **This never depended on the cap claim and does not inherit a "capture is blocked" framing** | **medium** | **high** — the duplication is the actual store disease | the store keeps accreting unarbitrated duplicates at 50.7 % capacity, and the 41 % figure stays un-re-verified | — | duplication ratio re-measured downward on the current 1038 rows |
| **R5b** | **Verify the recomputed soft max — the librarian's rewrite LANDED at 2026-12-02T04:28:39Z** (`soft_max=1728, hard_cap=2048, floor=1152, working_set=864, previous_value=1024`; **8/8 consecutive `maintenance_runs` successes**, 25 projects each). The earlier reading ("`pok.soft_max.v1` still carries `hard_cap 1024`") is **RETRACTED — a restart-window artefact**, not a current state. **What remains is the restart-window hazard**: any instrument reading the stored payload inside a restart window produces a false "at cap" reading | **cheap** | **medium** — the census stops reporting "full" at 50.7 % | a restart re-opens the window and three instruments read it wrong again — publish the payload's `computed_at` beside the live cap | — | `soft_max_inputs.hard_cap` == `limits.pok_active_cap_per_project` (2048) |
| **R6** | **Unify and SHOW the four delivery budgets** — one visible "what was delivered and what was cut" per agent, one budget, one surface | **cheap** | **medium** — makes every other metric interpretable | POK 8 rows / 2,900 chars, skills 1–2, blueprint "16 of 35 sections retained", metadata 16,384-char cap all cut **silently and independently**; neither the agent nor the operator can see what was cut; **every M1 number is unexplainable without it** | R1 | a per-agent "delivered / cut" surface exists and is non-empty |
| **R7** | **Decide the snapshot system's fate** — widen warm-start targets beyond `tester` / `developer[v2]` and add a usefulness metric, OR rename it from "memory" to "transcript archive" and stop counting it as experience | **medium** | **medium** — Q2 gets an answer either way | a 4.8 GB checkpoint-blob estate (3967 rows) sits beside a snapshot store with **no usefulness column**; a **stale tester snapshot (`3f17d0a1`)** was already delivered to a developer as experience; the third fail-closed-to-empty class remains open | M6 | either warm-start covers ≥3 agent families with a positive control-adjusted yield, or the word "memory" is removed from its description |
| **R8** | **MERGE POK and CRITICAL NOTES** | **medium** | **medium** — removes a whole class of unarbitrated duplication | the llmproxy notes **literally cross-reference POK slugs** with **no arbitration**; **one audience-gated, one automatic**; one with a utilization-derived ceiling that refuses nothing, one 76 rows / 6 pinned; a reader cannot tell which copy is authoritative | R5 | one lookup returns one authoritative row per fact, with the other store holding a pointer |
| **R9** | **DELETE the decoration** — the POK `last_verified` / `verify_count` signal (**0 on all 1,937 rows**; `last_verified` is stamped **at INSERT with no count bump** for 1,730 of 1,737 rows, so it means *"row created or last rewritten at"* — **not** "verified N times") and curate-or-delete the 941-row skill bank | **cheap** | **low-medium** — removes a false green that currently misleads every reader | `verify_count=0` on **all 1,937** rows reads as "fresh" to any engine that trusts it; the skill bank carries 79 inactive + 130 status≠active rows into every resolver | — | no surface reports a verification state that was not earned by a content change |
| **R10** | **Extend the MEMOIR consolidation ritual beyond ari, or state plainly that dev teams get no episodic memory** | **medium** | **medium** — removes an ambiguity that currently reads as an accident | the **only** mechanism in the house with a background quality scorer (poignancy scoring, DREAM lane) is scoped to **ONE agent**; dev teams' episodic memory is **absent and unstated** | — | either ≥2 agent families have memoir, or a document says they do not and why |
| **R11** | **Build the self-inspection registry with a deduplication key** | **medium** | **high** — prevents the engine from becoming the fourth health watcher | surfaces are discoverable from **three incompatible places** (a schedule table returning ZERO, the job queue, thread names in a stack dump), write to **seven different sinks**, and **disagree about what counts as an incident** | — | the registry lists every surface with name / trigger / check / sink / cadence / dedup key, and a new watcher cannot register without one |
| **R12** | **TAKE A PER-DIRECTORY WRITE LEASE** — (a) a **write-intent lease** on an agent-edited directory that **refuses a second writer** while a lease is held; (b) a **write-time guard** that **refuses to overwrite a file whose current sha256 differs from the sha256 the writer read** | **cheap** | **high** — it converts **silent artifact loss** into a **refusal**, and it is the only recommendation here that protects the *output* of every other recommendation | two lanes target one path and the loser **silently overwrites** the winner's artifact (85,059 bytes replaced by 13,147); the directory is **untracked**, so **git cannot recover it** — the same shape as the deploy doctrine: **a correct artifact that never reached the reader because nothing coordinates who may write where** (`findings.md` §0, §5) | — | a second writer is **refused** while a lease is held, and a write whose read-sha256 no longer matches is **refused**, not silently applied |

**R12's place in the ranking — stated, not implied.** It sits **last in the table and first in the cheap-and-independent group** (`R3`, `R9`, `R12` have **no dependencies**). It is ranked below the switches and the receipt because it does **not** answer the Emperor's three questions directly; it is ranked **above every remaining build** because every remaining build produces an artifact that can be **silently lost**. **Half (b) alone — the write-time sha256 guard — would have turned the clobber into a refusal.** (`findings.md` §12 carries the same ranking note.)

### 3.1 Recommendation dependency graph

```
R1 (receipt) ──┬──> M1 ──> M2 ──> M3
               ├──> M6 (persistence)
               └──> R6 (show the budgets)

R2 (audience relabel) ──> R5 (intake) ──> R8 (merge stores)
R4 (skill loop) ──> M5
R7 (snapshot) ──> M6
R11 (registry) ──> the weekly ritual
R3 (promote)      independent — highest value per unit cost, no dependencies
R9 (decoration)   independent — do first, it is a one-line honesty fix
R10 (memoir)      independent — a decision, not a build
R12 (write lease) independent — protects the OUTPUT of every other recommendation; no dependencies
```

---

## 4. DELETE and MERGE

### 4.1 DELETE

| Target | Why | What replaces it |
|---|---|---|
| The POK **`last_verified` / `verify_count`** signal as a freshness indicator | **0 on all 1,937 rows** at enforcement, and the **3 nonzero rows are byte-identical re-assertions, not verifications** (sole increment `repository.py:1027` ← `pok.py:644` ← the no_delta branch `pok.py:1277`; the 9 `ASK_EXECUTED` successors all carry 0 — R33); `last_verified` is stamped **at INSERT with no count bump** for 1,730 of 1,937 rows — it means **"row created or last rewritten at"**, not a verification count; the 30-day decay **can never fire** (store younger than the window) | M4's `zero_verify` reported as a **deficit**, never as a health signal |
| The **941-row skill bank** entries that are inactive or status≠active (79 + 130, union 130) | every resolver walks them; a retired fork root `357d3c12` was still served **77×/24h** | curate to the active set, or delete — do not leave them in the resolution path |
| The **per-stage snapshot-search counters** as a reported metric | they measure the search, not the outcome | debugging only |
| The **"context dir fired"** claim as a delivery metric | no carrier, no instrument, no instance where it changed an outcome; **reads appear NOT recorded** | either add a read counter or drop the claim |
| The **"snapshot = memory"** framing | no column records that a warm start helped; a stale snapshot was delivered as experience | R7's rename, or R7's usefulness metric |
| The **"Phase 1 staged v0.29.13"** and **"live NOT promoted (v0.32.1)"** statements in circulation | **both STALE** — live is **v0.32.5** (`release_info`: current v0.32.5, previous v0.32.3; the v0.32.3 promote landed 2026-12-02T00:56:04Z); staged is v0.31.64 | one release-record read at report time |
| The **"490 skills"** figure | the table holds **941** rows; 490 was a project+global total | the table total, labelled |
| The **"POK at cap 1025/1024"** reading | **STALE** — live is **1038 / 2048** (≈50.7 % full, accepting writes), `pok_census` 2026-12-02T03:11:45Z | the live census, stamped with its own `computed_at` |
| The **assumption that the metadata carrier delivers unconditionally** | the allowlist (`context_messages.py:1159-1174`) **EXCLUDES `deploy_authorization`**, and the shed order (`:1179-1191`, tiebreak `:1203-1212` / `:1388`) drops **unlisted keys FIRST**. llmproxy is ≈3k chars today so nothing sheds — **that is luck, not design** | add `deploy_authorization` to the allowlist, **or** record what was shed (R6) |

### 4.2 MERGE

| Merge | Into | Why | What must survive |
|---|---|---|---|
| **Critical notes** ↔ **POK** | one store, two routing classes (operational + governance), **one arbitration rule** | the llmproxy notes **cross-reference POK slugs** with no arbitration; **one audience-gated, one automatic**; one with a utilization-derived ceiling that refuses nothing, one 76 rows | pinning (6 pinned on llmproxy), the governance class the gate cannot produce, and the note→POK `reference` links as **pointers, not copies** |
| **Five "system is unhealthy" watchers** | one **verdict surface** (not one watcher — one place to read them) | separate triggers, separate outputs, **no shared verdict**; only wedge-capture produces an evidence bundle | each watcher's own trigger and evidence bundle; the merge is at the **reading** seam |
| **Four liveness/recovery loops** | one **"is it alive"** decision per instance | `mission_live_guard`, `stale_task_recovery`, `stale_pause_sweep`, `report_delivery_recovery` can each act on the **same** stuck instance | each loop's own recovery action; the merge is at the **decision** seam |
| **Three liveness notions** | one definition | `TaskHeartbeat`, `timeout_monitor`, engine watchdog | the per-task timeout (the only one with a termination action) |
| **POK + RAG** routing | one enforced split | the split exists as doctrine, is unenforced in code (semantic gate dark; embeddings **0 rows**) | the class taxonomy: knowledge → RAG, operational → POK |
| **Skills + POK + guidelines** procedural content | one home per procedure | a procedure can exist as a skill body, a POK row and a draft guideline simultaneously | the skill body (executable), the POK row (retrievable), the guideline (curated) — as **links, not copies** |
| **The tool-usage digest** into the metric spine | one metrics door | a named false green: empty allow-list column, artifacts never shipped, gate green via monkeypatched readers, **categories vs tool names**, **evictable canonical home** | the tool-name ledger (the only trustworthy half) |

---

## 5. Sequencing

| Phase | Contents | Exit condition |
|---|---|---|
| **0 — SWITCH ON** (hours–days) | **S1**: (a) semantic enforcement on — **DONE 2026-12-02T08:27:18Z**; (b) a verification practice — **OPEN** (the delta branch still never stamps); (c) recompute `soft_max.v1` — **DONE 2026-12-02T04:28:39Z** | semantic verdicts appear in the gate ledger; `verify_count` > 0 on a nonzero share; `soft_max_inputs.hard_cap` == 2048 |
| **0b — honesty** (days) | R9 (delete the decoration), R6 (show the budgets), and stop circulating the stale facts (abnormality D-36) | no surface reports an unearned verification state; the four budgets are visible; **"AT CAP 1025/1024" is no longer in circulation** |
| **1 — unblock** (days) | R1 (receipt), R2 (audience relabel, dispatched to project-manager), R3 (promote) | a single turn produces receipts; `pok_query` as a worker reaches worker-authored rows; **a `developer` instance's injected block contains the pinned deploy doctrine**; a promote loses zero in-flight work |
| **2 — measure** (days–weeks) | M7, M4, M6, M5, then M2, then **M3** | all seven numbers report; the classifier reproduces the five worked cases; **the receipt-coverage guard reports UNKNOWN rather than `D`** |
| **3 — consolidate** (weeks) | R5 (intake duplication), R4 (skill loop), R8 (merge stores), R11 (registry) | duplication ratio falls on a re-measured 1038-row denominator; A/B resolves a winner; one authoritative row per fact; the registry exists |
| **4 — decide** (a decision, not a build) | R7 (snapshot fate), R10 (memoir scope) | two documents, each stating a decision and its consequence |

**S1 is first and is the cheapest thing in the set.** Three switches, no build. If only one thing ships, ship **S1**; if two, add **R3**.

**What R1 buys that nothing else does:** it is the only recommendation that converts the dominant `UNRESOLVED` bucket into a measurable one. Every other measurement recommendation is a guess about which bucket is real.

---

## 6. How to tell the recommendations worked

| Question | Metric | Direction |
|---|---|---|
| Is experience reaching agents? | M1 delivery coverage | up, per carrier |
| Is it delivered-and-ignored? | M2 application rate | up, with stated error modes |
| **Are we repeating mistakes we already paid for?** | **M3 recurrence rate** | **down — and the UNRESOLVED bucket shrinks as M1 matures** |
| **Can we tell which failure mode it was?** | **M3 receipt coverage** per `(carrier, window)` | **up; and never below the declared floor** |
| Is the store healthy? | M4 store health | `zero_verify` < active_count; `never_retrieved` down; `no_family` down; **the admission cap and the soft max published as two numbers with two surfaces** (`limits.pok_active_cap_per_project` = 2048 — gates admission; `pok.soft_max.v1` = 1728 — utilization-derived, refuses nothing) |
| Does the skill loop close? | M5 skill loop | force-resolved → 0; winners via ≥10 real comparisons |
| Does the snapshot help? | M6 snapshot yield | warm ≥ cold, control-adjusted |
| Is the store full of dead rows? | M7 dead-store rate | down |

**The single number to watch is M3.** Everything else is instrumentation in service of it.

**The single *behaviour* to watch is whether `UNRESOLVED` is printed.** A weekly report that quietly drops the bucket it cannot classify has reverted to the error this revision corrects.

---

## 7. Revision record

| Date | Change | Why |
|---|---|---|
| 2026-12-02 | Histogram reclassified from `D=3, B=1–2, A=1, E=2, C=0` to **`A=2, B=1, C=unresolvable, D=0-by-proof, E=2, UNRESOLVED=3`** | all three `D` classifications were **D-by-capability**, not D. `access_count` is query-only and no per-instance receipt exists |
| 2026-12-02 | **"AT CAP 1025/1024" RETRACTED** → **1038 active / 2048 cap, ≈50.7 % full, accepting writes**; the `f6c40252` refusal was served by the **pre-restart v0.32.1 process** against the ceiling then in force | the 1025 reading was a 23-hour-stale snapshot (`2026-12-02T02:06:56Z`); live measurement `2026-12-02T03:11:45Z` |
| 2026-12-02 | Critical notes reclassified from **leader-mediated** to **automatic on the read side** | they are built by the same builder as the metadata block (`context_messages.py:1519-1521`); "leader-only" is the WRITE side only |
| 2026-12-02 | Blueprint delivery downgraded from "works" to **"works only when the task names the subject"** | per-paragraph BM25 on the task text (`daemon/_blueprint_scope.py:1-30`) |
| 2026-12-02 | Metadata delivery downgraded from "works" to **"works by accident of project size"** | the allowlist excludes `deploy_authorization` and the shed order drops unlisted keys first |
| 2026-12-02 | R5 retitled from "curate POK hard or freeze intake" to **"cure the intake disease"**, and the soft-max recompute split out as **R5b / S1c** | the capacity premise was retracted. The two cap quantities are now named separately: **admission cap 2048** (gates admission, effective) vs **soft max** (derived, refuses nothing) |
| 2026-12-02 | **"the raise is ineffective in practice" RETRACTED** — the raise DID take effect on admission | `active_count` rose **1025→1038** across two censuses and the front door's two POK writes landed after the first ⇒ **admission works; capture is not blocked** |
| 2026-12-02 | **S1 added and ranked first**: switch on the semantic judge, a verification practice, and the librarian's derivation | the review's strongest finding: the remedy exists and every switch is off (`findings.md` §2) |
| 2026-12-02 | **THE GATE IS ENFORCING — `pok_gate.semantic_enforcement` false→true at 2026-12-02T08:27:18.690935Z — VERIFIED BY BEHAVIOUR, not by the stored row.** 166/166 pre-flip MERGEs wrote through (last 07:08:45Z) vs **0/12** post-flip delta MERGEs wrote through (first mint 08:47:18Z); all 12 required an explicit answer, **9 confirmed and executed**, **3 DECLINED with the target provably untouched** (sealmap's `content_sha256` unchanged); **zero `ASK_SHADOW` rows today**; **no restart occurred and none is needed** (`requires_restart=False`, read per call, verdict-LRU mode-match guard). The shadow era's cost stands: every "MERGE" wrote the CANDIDATE row (141/141 delta; 15/15 no_delta within ±10 s), the no_delta contract was **VIOLATED 15 times**, admitting duplicate rows | the gate stopped being a mechanical fence; the first observable effect is **behavioural** — a refused write — not a counter |
| 2026-12-02 | **R32 — THE SETTINGS REPORTING DEFECT (a live defect).** `settings_get`'s `value` / `running_value_still` is the **BOOT SNAPSHOT's `applied_value`** (`settings_tools.py:336-344`); `divergent: true` is `applied != resolution["value"]` (`:358`); `settings_set`'s `live: false` / `applies_at: "next daemon restart"` are **FROZEN LITERALS for every key** (`settings_tools.py:136-139`, `:360-397`) regardless of `spec.requires_restart` — and this key is `requires_restart=False` (`settings_service.py:819`) | this misreport **produced the "not enforced ⇒ needs a restart" conclusion**. Fix: for `requires_restart=False` keys report the live per-call value (`live: true` / `applies_at: now`) or rename the field `boot_applied_value`. **The defect lives in a TOOL DESCRIPTION, not only in code.** The tool's own documented contract repeats the frozen `live: false` / `applies_at: "next daemon restart"` literal — so **every agent carrying that prompt text inherits the error**. This is why the wrong reading reproduced across two independent readers: the misreport is not a bug you encounter, it is a contract you are handed. Filed as a front-door anomaly (tool-failure, major) with the file:line map |
| 2026-12-02 | **R33 — THE DISCIPLINE BECAME REACHABLE AT 2026-12-02T08:27:18Z AND STILL MEASURES NOTHING: `verify_count` IS NOT A VERIFICATION — it records identical re-assertion. Reachability first, measurement failure second — the order is the finding.** Sole increment `repository.py:1027` ← `pok.py:644` ← the **no_delta** branch at `pok.py:1277`; the **9 supersede successors written today by `ASK_EXECUTED` all carry `verify_count = 0`** (`supersede_and_insert` only carries counters over, `repository.py:567`) ⇒ the **3 rows above zero are identical re-assertions** (`self-alarm-01…` 08:48:59 · `sealmap-03…` 08:50:18 · `pack-coverage-01…` 13:32:31 — all post-flip, in-place stamps, none via curation) | **"Verified outranks unverified" remains UNIMPLEMENTABLE as a SEMANTIC ranking** — the discipline is now *reachable* but still not *measuring*. R9 and C-7 updated accordingly |
| 2026-12-02 | **R34 — RULED: `pok_gate.merge_policy` STAYS at `ASK_WITH_PROPOSAL` — no row; safe default; and the gate is visibly working under it (9 merges executed, 3 declined with targets untouched).** `"AUTO"` would execute unconfirmed merges and **is not taken** (`settings_service.py:849-862`, default `ASK_WITH_PROPOSAL`, `requires_restart=False`) | This is a named dial on the decision list, **not a gap** — the absence of a row is the decision |
| 2026-12-02 | **"the freshness can be faked by rewriting" RETRACTED** — `last_verified` is stamped **at INSERT with no count bump** for 1,730 of 1,737 rows (`pok_service.py:755`; blame `7404949ef`); only **10** rows were ever touched by the echo path. It means **"row created or last rewritten at"** — **recency of creation**, not a verification count | the field never carried a verification count, so the earlier "faked by rewriting" reasoning was wrong (`findings.md` §5.5) |
| 2026-12-02 | **"the soft max is stale" RETRACTED** — the librarian ran **8/8** consecutive passes and wrote `soft_max=1728, hard_cap=2048, floor=1152, working_set=864, previous_value=1024` at **2026-12-02T04:28:39Z**. The earlier reading was a **restart-window artefact** (the daemon restarted at boot_epoch 2026-12-02T00:56:12Z) | the admission cap and the librarian's `hard_cap` read the **SAME boot field** — they cannot diverge within one boot; the divergence was **across** the restart (`findings.md` §B.1.1) |
| 2026-12-02 | **VERSION CORRECTED: live is v0.32.5** (`release_info`: current v0.32.5, previous v0.32.3, `livez` 0.32.5). **BUILD-TARGET HAZARD:** `/home/nea/ensemble-src` is a **DETACHED WORKTREE at `bf4bfde6e` (2026-11-14), 1,807 commits behind**, containing **no `pok_context.py`, no `pok_librarian.py`, no `POKWriteGateLedger`** — it **cannot compile against this subsystem**. ⇒ **BUILD ON `origin/latest` / v0.32.5, NOT on `/home/nea/ensemble-src`** | every `file:line` citation in this document set resolves into the **live tree**, not the local detached worktree |
| 2026-12-02 | R2 becomes a **one-label relabel, dispatched to project-manager** (this lane stays read-only on POK), and carries **both Precision branches** (`leader` INCLUDED, `developer` EXCLUDED) plus the `both`-audience residual | the acceptance-test line reads **AUDIENCE, not budget**; `pipeline-01` proves a `both` row also lost the budget |

---

*End of recommendation. Companion: `findings.md` · `truth-table.md`*
