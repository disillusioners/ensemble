# Learning Engine (self-audit engine) — Plan Overview

**Amendments:** `architecture-recommendation.md` AMD-n applies to this document; where this body and an amendment disagree, the amendment wins.
**Commission:** a self-audit engine for agents-ensemble's own knowledge/experience machinery — front-door
commission (Ari) on the Emperor's STATED GOAL. Goal as relayed: *the ensemble runs a self-audit over
its own knowledge/experience machinery; every change to a memory mechanism keeps that census truthful;
report→action closure is MEASURED, not asserted.*
**Pipeline stage:** 1 of 4 (planner → architect → reviewer → approver). This directory is the
planner-stage deliverable set.
**Worktree / base:** `/home/nea/ensemble-src-wt-learning-engine` · branch `feature/learning-engine` ·
HEAD `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (= `origin/latest`).
**⚠ Tree-selection caveat:** `/home/nea/ensemble-src` sits detached at `bf4bfde6e720` — `daemon/api.py`
there is 6,543 lines (REVISION 2's `:7134` is past EOF) and `daemon/services/metrics_query/wiring/w5.py`
+ `daemon/services/tool_usage_observation.py` **do not exist** there. Cross-checking against the main
checkout yields FALSE CONTRADICTIONS. Every anchor in this plan set was read in the WORKTREE.
**Date:** 2026-12-02.

---

## Authority

This is a planning document. Its authority is the commission brief
(`_commission-brief.md`) **as amended by** `_revision-2-addendum.md` **and corrected by**
`_revision-3-errata.md`. Read order: brief → revision-2 → revision-3; where two disagree, the later
file wins.

**Provenance rule (binding for every doc in this set):** the commission came from the FRONT DOOR (Ari)
on the Emperor's STATED GOAL. The Emperor's words are credited **only** where an in-tree artifact
attributes them (e.g. `../engine-arc-phase1/plan-overview.md:3` "BUILD (Emperor overrode gate-hold
…)") or where a passage is explicitly marked EMPEROR VERBATIM. Everything else is a front-door
instruction or a probe finding; quoted lines reach this lane via the front door and are credited as
QUOTED BY THE FRONT DOOR. Board items / POK rows / plan docs are cited with their OWN stated
provenance and are **never upgraded**. Probe findings are cited "probe finding, relayed"; review
content as "review finding, relayed".

**What this means in practice:** `decisions.md` Part A carries every ruling verbatim with its
provenance exactly as stated — including the two that are *deliberately not* attributed to the Emperor
(the board rule `wi-942c1844`, provenance UNSTATED; and `nest-control-01`, which is DOCTRINE created by
the leader from the brief, not code).

---

## Amendments (binding)

`architecture-recommendation.md` carries **eleven must-carry amendments (AMD-1..AMD-9, **AMD-11**, **AMD-14**; should-carry **AMD-10**, **AMD-12**; routed **AMD-13**)** — *AMD-11 was reclassified from should-carry to must-carry by the planner at round 2 (CG-5); this classification follows the bodies, not the document's own round-1 list.* **AMD-14 IS THE SAME-CHANGE RULE — it must not go unread:** whoever lands an emitter owns its `allowed_values` rows — **the DECLARATION and the emitter land in the SAME change, or neither lands** (so no family is served `absent` for a label it has not yet declared — the S4 shape; `decisions.md` Part G `G-1`, `phase3-plan.md` §8.1). **They are binding on every phase body in this directory**:
each phase plan's header carries the line *"architecture-recommendation.md AMD-n applies to this phase;
where this body and an amendment disagree, the amendment wins."* The amendments that REVERSE plan bodies
(rather than refine them) are **AMD-5** (the M1 sink's drainer redesign — the engine-tick flush is
**deleted**), **AMD-6** (the consumer's clock — **no wait**; `timeout_policy="cancel"`), and **AMD-9**
(the six first-tick values and the retention). Their superseded bodies are retained **as quoted text**
inside the amended rows, so the reversal is auditable rather than silent.

---

## THE OPENING — two paragraphs, in this order

### P1 — THE DARK-SWITCH REGISTRY IS THE REPORT'S FIRST SECTION

**THE REVIEW WAS ALREADY DONE ONCE.** The PM's POK audit (job `f86519a0`) produced a semantic gate that
**LANDED and was never switched on** — `pok_gate.semantic_enforcement = false`, OFF for the entire
ledger history. The house has built a great deal of machinery with its **SWITCHES OFF**; the most
expensive repeat is **RE-DOING a remediation already built and left dark**.

The registry (`dark-switch-registry.md`) inventories every managed key / feature flag / enable-guard /
install-artifact governing a working mechanism, with for each: **live value** (read from the REAL
surface, per-type read method cited, **never from a listing**), **what it would enable if on**, **what
it costs to turn on**, and **what depends on it**. Two metrics: `switches_off_count` and
`gated_mechanisms_disabled_fraction` (denominator = mechanisms that **HAVE** a gate — a gateless
mechanism is in neither numerator nor denominator; that is the S5 false-dark shape, closed
structurally by splitting `has_gate` from `gate_effective_state`).

**EIGHT INSTANCES ACROSS SEVEN SUBTYPES, each with a different fix** — a registry that says "switch off"
**mis-prescribes the fix for six**: S-OFF (flip a key) · S-UNREACHABLE (grant a capability) · S-UNCALLED
(wire a caller or retire) · S-DEGENERATE (real input, not a switch) · S-UNSHIPPED (release-payload
change) · S-SET-BUT-SOURCELESS (fix producers) · S-UNPERSISTED (add a column). A switch whose **read
site is dark** is **DARK, not OFF** — that is the registry's load-bearing invariant.

**The eight named instances, as verified at their read sites** (every subtype was PROVISIONAL until
verified; three were re-typed by verification):

| # | Instance | Verified subtype | What verification found |
|---|---|---|---|
| 1 | `pok_gate.semantic_enforcement` | **S-OFF** (confirmed) | The branch **is reached** and the value **is load-bearing** — `pok.py:237` → `:1544` → `:957` → `pok_gate.py` advisory → **`pok_service.py:847`** returns `(None, verdict)` (the SHADOW advisory early return; its block starts at `:844`). The subtype does **not** flip to S-UNREACHABLE. |
| 2 | `limits.metrics_enabled` | **S-OFF, RE-TYPED** | **NOT a door gate** — it is the census/exposition **collection** gate; only **F24** ANDs it. Three behavioural sites only. |
| 3 | "skill-keeper lacks `skill_injection` ⇒ A/B unreachable" | **S-OFF**, and the **stated mechanism is REFUTED** | `skill_injection` is a top-level `AgentMetadata` **bool** (`daemon/registry.py:377-380`), **not a tool**, in **zero** `tools.allow` lists across all 55 meta files (present 34 / true 15). The A/B machinery is **fully wired**; the real gate is the Tier-3 lane kill-switch `ENSEMBLE_SKILL_EVOLUTION_ENABLED` (default False). |
| 4 | POK embedding mint hook | **S-UNCALLED** (confirmed) | `ensure_embedding` (`pok_service.py:1498`) — **zero callers**; the primitives exist unwired. |
| 5 | `last_verified` no-op echo | **S-DEGENERATE** (confirmed) | The `verify_count`/`last_verified` asymmetry is now **CODE-EXPLAINED**: the only writer is the no-delta MERGE path and in SHADOW the gate returns early (`pok_service.py:844-847`) ⇒ `verify_count` is **structurally 0** while `last_verified` keeps moving. |
| 6 | tool-usage allow-list artifacts | **S-UNSHIPPED → REFUTED; re-typed S-SET-BUT-SOURCELESS** (weights leg only) | The payload **SHIPS** (`stage.sh:503-539` derives it, rc 78 on missing inputs; live `releases/v0.32.5/tool-usage-artifacts/` exists). The real shape is **SHIPS-BUT-EMPTY** (`tool-weights.json` = `{}`), and the read site degrades with an **IN-BAND DISCLOSURE** — not silent, not a refusal. |
| 7 | `snapshot_create_enabled` | **S-SET-BUT-SOURCELESS** (confirmed in part) | Stored as a `project_metadata_records` row keyed to `SYSTEM_DEFAULT_PROJECT_ID` — **NOT a managed key**, not on the `settings:write` surface. Producer surface is thin (3 agents grant `snapshot_create`; the consume gate is a *different* flag). |
| 8 | warm/cold receipt per instance | **S-UNPERSISTED** (confirmed, **cold leg only**) | Computed and rendered but the cold path **returns early before persisting**. Third case: a target with `snapshot_enabled=false` ⇒ **no receipt at all**. |

### P2 — THE REFRAME

This house **ALREADY contains self-audit surfaces that find real defects** — the hourly disk surface
`disk-threshold-maintenance-90` independently rediscovered a classifier defect the review also found.
The failure is that they are **INVISIBLE, UNCOORDINATED and UNSUMMARISED**.

**⇒ THE ENGINE'S CASE IS VISIBILITY AND CONSOLIDATION, NOT INVENTION.**

---

## 1. Objective

Build the self-audit engine's **substrate** — the census, the receipt join, the cost spine, the
consolidated report and its consumer — as a **deterministic, daemon-attached** program that makes the
estate's own knowledge machinery **measurable**, and makes report→action closure **measured rather than
asserted**.

**The engine's own case is not invention.** It consolidates and makes visible what already exists.

---

## 2. ⚠ SHIPS DORMANT — v1 is FULLY INERT until the flag flip

**This is the single most important operational fact in the plan set.**

The engine ships with `enabled=True` + `shadow_mode=True`. Under that posture an attached executor is
**`SKIPPED_SHADOW`** and `execute_fn` is **NEVER invoked**. Observer-only specs produce nothing.
Therefore:

> **v1 is FULLY INERT until the engine-arc flag flip — a pending ceremony the USER owns.**

**What a reviewer will OBSERVE after merge:** registration rows in `engine_jobs` + `SKIPPED_SHADOW` run
rows in `engine_runs` (3 per interval tick, ~72/day) + **ZERO** report artifacts + **ZERO** board items.

**What "acceptance" means when the feature cannot produce output:** registration + shadow rows + a
**proven operator path** to flip (P5 §12's staged-verification checklist), **not** a report. The
dormancy proof is a **counting spy**, not prose — and "zero rows" would itself be the S4 false-dark
shape, so the honest number is stated.

**A per-job shadow override is the NAMED UPGRADE PATH (architect's call), not v1.**

### Liveness rule (cross-phase)

> **QUOTED VERBATIM from `phase2-plan.md` T2.7 (the AMD-2 landing) — not re-authored here.**

**(2) WHAT — THE LIVENESS RULE:** **liveness reads INSTANCE/MISSION STATE** — the `instances` row's status
and the mission's own state — **never a job row, never an idle stamp**; `last_activity_at` age is NOT liveness, and
**an engine run row's recency is NOT an instance's liveness**; **`turn-end ≠ dead`** is the alias (→ `S2`,
stale-snapshot-survives-restart) and the rule it names.

**TWO SUBJECTS, NOT ONE PREDICATE.** **(1) ENGINE liveness** reads the engine's **own** substrate —
`engine_runs` freshness + outcome, through the **already-shipped** `GET /api/engine/jobs/{job_id}`
(`daemon/routers/engine.py:270-329`, mounted `daemon/api.py:7338-7340` — the import + `api_router.include_router(engine_router)`); that ledger is the **RECEIPT** and
exists for exactly this. **(2) INSTANCE/MISSION liveness** reads the `instances` row's status + the mission's
own state. **The front-door rule scopes to (2).** Without the non-substitution clause a fresh `engine_runs` row
masks a **PAUSED** consumer — the watchdog defect reborn.

**NEVER SUBSTITUTED:** a queue-state read MAY serve as a **SKIP GUARD** (dedup — `phase5-plan.md` D5.5
case (i): the consumer job in a non-terminal queue state ⇒ SKIP); it is **NEVER a liveness source**; the two
reads are different predicates and are never substituted for one another.

**Homes:** `phase2-plan.md` T2.7 (the posture line + the rule) · `phase5-plan.md` D5.5 (the skip guard).

---

## 3. Scope — the BUILD items, stated honestly

**IN (what v1 builds):**

| Item | Phase | Substance |
|---|---|---|
| The dark-switch registry | **P1** | 8 instances verified at read sites; per-type read methods; the `has_gate` split; the two metrics with their denominators; `UNCLASSIFIED` escape hatch |
| The surface census | **P1** | Direct table read across every agent + the job queue + `engine_jobs` + code-derived loops + board homes + DB views; dedup key `(source_kind, source_id)` + the `CONTINUITY_JOBS` alias; every count as `(value, method, coverage, timestamp)` |
| The report contract | **P2** | An ordered eight-section spine (data, so the renderer cannot reorder it); every value `(value, method, coverage, timestamp)` or `UNMEASURABLE` |
| The closed false-dark vocabulary | **P2** | **names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable today** (D2.16's reconciliation table) — `S1–S7` defined, `FD-1..FD-7` undefined in-tree and therefore NOT emittable; the emitter **REFUSES** an unregistered label |
| The two mandated signals | **P2** | STALENESS = two labelled legs (`LIVE` / `DARK` — "never verified" is **banned**); CAPTURE ADMISSION = exactly five columns |
| The seven-slot metric structure | **P2** | 7 slots × 4 fields, every slot `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`; a CUT-LIST table; the cut rule as a **schema field** |
| The classifier harness | **P2** | Table-driven, definitions-as-data, **refuses to classify without evidence**; one rule wired: *no receipt ⇒ UNKNOWN, never a guess* |
| The cost spine | **P3** | M1 = the **ONE** new table (per-LLM-call token ledger, never-raises, non-blocking); lane rollup by recursive CTE over `instances.parent_id`; the threshold key |
| The receipt & attribution spine | **P4** | One additive `instance_id` on `pok_write_gate_ledger` (**zero new rows, zero new commits** — the per-slug rows already exist); `engine_runs.instance_id`; the exclusions route |
| The attach | **P5** | Three `JobSpec`s on the **existing** engine; the boot pass; first-tick staggering; late-bound getters; the kill-switch rider |
| The report writer + consumer + batcher + ledger join | **P5** | PENDING board items one per ACTION GROUP; the 12 h gate keyed on **termination**; whole-group FIFO packing; disposition ledger as a **JOIN** |

**OUT (explicitly not v1):** a new scheduler (C1) · USD conversion (tokens only) · any migration of the
26 legacy loops (the engine-arc owns that) · building an arbiter for the doctrine duplication (P4
**names** it; the map **places** it; a fix is a separate commission) · the per-job shadow override ·
any live promote (the ceremony is the user's).

---

## 4. Phases, dependencies and effort

| Phase | Name | Objective | Est. | Depends — EDGES only (feeds noted) |
|---|---|---|---|---|
| **P1** | Registry + census | Make the estate's switches and surfaces **countable and honest** | **47–82 h** | **nothing** — a root |
| **P2** | Report contract + vocabularies + classifier | Define **what the report is** before anyone renders it | **~30–50 h** | **nothing** — a root (it consumes P1/P3/P4's DECLARED shapes: FEEDS) |
| **P3** | Measurement spine | Make **tokens and lane-hours measurable** without a parallel metric family | **~2.5 wk** | **nothing** — a root (feeds P2/P5; **coordinates with P4**) |
| **P4** | Receipt & attribution spine | Make the receipt join **EXIST** and price the exclusions route | **~1.5–2 wk** (~0.5 = coordination wait) | **nothing** — a root (feeds P2/P5; **coordinates with P3**) |
| **P5** | Attach + report + consumer + release | **Wire it** and ship it dormant | **~2.5–3 wk** | **P2 — EDGE** (T5.1 implements the contract) · **P4 — EDGE for T5.4/T5.5** (the consumer reads `pok_write_gate_ledger.instance_id` + `engine_runs.instance_id`); **P1, P3 are FEEDS** (rendered shapes) |

**THE EDGE RULE, APPLIED — the prior table was CYCLIC (P5→P2→P3→P5; P3↔P5).** An **edge** exists ONLY where B cannot START until A's DELIVERABLE exists; a render/consume relationship is a **FEED** and is not an edge. **THE DAG: `P2 → P5` and `P4 → P5` (task-level) — and nothing else.** **P1, P2, P3 and P4 are FOUR ROOTS**; P1/P3/P4 feed P5's rendering; P3 ∥ P4 coordinate (not depend) on the two shared surfaces below. A topological order exists: **{P1, P2, P3, P4 in any order} → P5**.

**Effort normalization — RECONCILED (the prior total understated the set).** The phases are stated in
**mixed units** (P1/P2 in hours, P3–P5 in developer-weeks). Normalizing at **1 developer-week ≈ 30 h of
task-time** (the observed house throughput — a *stated conversion*, not a measurement):

| Phase | As stated | Normalized |
|---|---|---|
| P1 | 47–82 h | 1.6–2.7 wk |
| P2 | ~30–50 h | 1.0–1.7 wk |
| P3 | ~2.5 wk | 2.5 wk |
| P4 | ~1.5–2 wk | 1.5–2 wk |
| P5 | ~2.5–3 wk | 2.5–3 wk |
| **TOTAL** | | **≈ 9.1–11.9 developer-weeks** |

**The prior figure (≈ 8.5–9.5 wk) is SUPERSEDED** — it summed the week-denominated phases and
under-weighted P1/P2. The honest band is **≈ 9.1–11.9 developer-weeks**, and the widening is the point:
a range that excludes its own upper bound is the S5 shape.

**A second, internal inconsistency is also reconciled:** P1's 47–82 h vs its own ~30–50 h
*per-instance* allocation. Both are true and they are different quantities — **47–82 h is the
task-time**; **~30–50 h is what one developer instance can absorb in one sitting** once the review
pass, the seed reconciliation and the pack authoring are counted. **⇒ P1 spans 1–2 developer
sittings**, not one. **Every phase is sized for ONE developer instance at a time** (the commission's
constraint) and the set is **sequenced within a 3-instance budget**; the *number of sittings* is not
the same as the *number of concurrent instances*, and the prior text conflated them.

```mermaid
flowchart TD
    P1["P1 Registry + census<br/>(a root)"]
    P2["P2 Report contract<br/>(a root)"]
    P3["P3 Measurement spine<br/>(a root; ∥ P4)"]
    P4["P4 Receipt & attribution<br/>(a root; ∥ P3)"]
    P5["P5 Attach + writer + consumer"]
    P2 -->|"EDGE — T5.1 implements the contract"| P5
    P4 -->|"EDGE — T5.4/T5.5 read the column"| P5
    P1 -.->|"feeds"| P2
    P4 -.->|"feeds"| P2
    P3 -.->|"feeds"| P2
    P1 -.->|"feeds"| P5
    P3 -.->|"feeds"| P5
```

**Parallel lanes:** **P1, P2, P3 and P4 are FOUR parallel roots** (no edge among them). **P3 ∥ P4** coordinate — **but they are NOT file-disjoint, and the prior text's "share
no files" was WRONG.** Both phases touch the **same two shared surfaces**:

- **`daemon/migrations/versions/`** — P3 adds the M1 table's `.sql`; P4 adds the `instance_id` column's `.sql`.
- **`daemon/manager.py::_ensure_postgres_columns`** — the PG mirror leg. **Both phases land a line in the
  SAME function** (P3's T3.1 and P4's T4.1/T4.4; the mirror is at `daemon/manager.py:9164` region).

**⇒ MERGE OWNER: P3 owns the `manager.py` mirror hunk; P4 rebases onto it.** The two additions are
**textually disjoint within the function** (one adds a table's columns, the other adds a column to an
existing table), so either merge order auto-merges — but a **simultaneous** edit of the same function is a
real conflict. Rule: **P3 lands the mirror leg first** (it is the smaller surface and P4's ALTER is
already gated on lane `edc5eca8`'s verdict, so P4 is the later phase in practice). Each phase names its
own hunk in its §8 parallelism section.

**What IS disjoint:** the M1 table/model/sink (P3) vs the ledger/recorder/seams (P4) — the substantive
new code does not overlap. The coupling is confined to the two shared surfaces above.

**The critical coordination path is not a phase — it is three cross-lane collisions:**

- **(a) lane `edc5eca8`** — a "POK Injection Ledger Readiness Audit" worker on the **same
  `pok_write_gate_ledger`** P4's `instance_id` column touches. P4 contacts it **before** the ALTER; the
  receipt read publishes only after its verdict.
- **(b) lane `31e4523e`** — a "Snapshot Metric Substrate" coder lane building a substrate **the engine
  lane consumes BY NAME**, with the family naming **FIXED AS FINAL**. P3 contacts it first: the naming
  convention is fixed, the family id / metric names are negotiable, and the census pin moves exactly
  **+1 per family** (29→30, 19→20).
- **(c) the husk-recovery lane's AC-C12 engine-core fence** — a REGISTERED pack leg whose diff scope is the
  WHOLE branch. Phase 3's certified gate G3.10 REQUIRES a hunk there and Phase 4's T4.4 adds two more ⇒ the
  fence stays RED on this branch until its OWNER re-scopes it (§8.1(c), T4.10): P4 posts D4.15's declared
  footprint, never patches the test locally, and fences its own diff with G4.13.

**P4 mirror-sync (2026-12-05 — follows `phase4-plan.md`):** the receipt join's REAL key is
`(instance_id, candidate_slug, created_at)` (`injected_at` exists on no column in this tree); the coverage
denominator is PER CARRIER and keyed by **`source`**, not `phase` — `phase` bounds the denominator's scope,
`source` separates the query carrier from the injection carrier within RETRIEVAL, and a carrier not
separable BY `source` renders UNKNOWN, never a negative; the arbitration grep yields **exactly TWO non-logic hits** (`context_messages.py:963`, a docstring line about
truncation precedence; `pok_injection.py:501`, a comment about fusion ranking within one view) over the NAMED
five files (`context_messages.py`, `context_block.py`, `joined_room_context.py`, `pok_context.py`,
`pok_injection.py`); **the AC-C12 ruling**:
Phase 4 declares its engine-core footprint as a CLOSED list (`daemon/services/engine/state.py` +
`daemon/services/engine/execution.py` + `daemon/repositories/engine/models.py` + P5's `spec.py`
instance-carrying field), routes the AC-C12 re-scope to the husk-recovery lane as §8.1(c) (D4.15), and
gates its own footprint (G4.13); **the sink stays PERMANENTLY DISARMED — Phase 5 owns the arming — and
G4.14 makes that a gated invariant**; the instrument self-check: the pack refuses bytes that disagree with
its sidecar and runs zero legs (G4.15 — a gate inside the gate; provenance: the Phase 3 pack's five one-day
identities); and the plan set's own editing changes the changed set, so Phase 3's
48 = 48 containment measurement is RE-MEASURED by its owner, never carried forward (R4.9). **Ids this sync
adds:** D4.15, T4.10, Fence 9/10, G4.13, G4.14, G4.15, R4.9, R4.10.
**HOUSE RULE 3 (cross-tree propagation, adopted 2026-12-05):** a propagation lane commits only on its own
branch; the owner merges or cherry-picks (`house-rules.md`; evidence: patch-id `17144173926218884d293b06f836abab8f8be3ad`
on 29 commits across ≥28 trees, the canonical checkout left dirty; git identity cannot separate lanes — a patch-id
census can).

---

## 5. The deliverable set

| File | What it is |
|---|---|
| `plan-overview.md` | **This file** — the synthesized top-level plan (planner, aggregator boundary) |
| `dark-switch-registry.md` | The registry **seed** — 8 instances verified at read sites, per-type read methods, the two metrics |
| `phase1-plan.md` | P1 — registry + census; skeleton shifted to §5–§12 (self-documented) |
| `phase2-plan.md` | P2 — report contract (its closed-vocabulary count is **DERIVED from D2.16's reconciliation table**: **names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable**; the prior 21/20 figures are **SUPERSEDED**), two signals, seven slots, classifier |
| `phase3-plan.md` | P3 — measurement spine |
| `phase4-plan.md` | P4 — receipt & attribution |
| `phase5-plan.md` | P5 — attach (§16), report writer, consumer, batcher, ledger join, prompt duty, staged release |
| `consolidation-map.md` | Every surface with its placement: **1 ABSORBED / 13 COORDINATED / 3 UNTOUCHED / 1 RETIRE** + the documented fifth role `ARBITRATION` |
| `decisions.md` | **The ledger** — Parts A–G incl. the corrections record; the per-id census is enforced by the plan-set id-census gate (below), not by a recorded count |
| `_commission-brief.md` | INPUT — the commission as relayed |
| `_revision-2-addendum.md` | INPUT — ten binding corrections |
| `_revision-3-errata.md` | INPUT — the errata, **including its own self-correction** |

(**The recorded line counts are REMOVED — and the per-file decision/gate counts with them:** a recorded number in a planning artifact is a self-inflicted staleness trap; the audit found the lengths stale by 30–90 lines and every subsequent fix re-stales them. **File integrity AND the per-id census are enforced by the plan-set id-census gate** — `test/packs/learning_engine_id_census_unit_test.sh`, driven by `scripts/audit/plan_set_id_census.py` — **not by a recorded length or count.**)

**THE PACKS:** every phase pack (`test/packs/learning_engine_registry_unit_test.sh`, `…_report_contract_unit_test.sh`, `…_cost_unit_test.sh`, `…_receipt_unit_test.sh`, `…_delivery_unit_test.sh`, plus `learning_engine_door_off_acceptance.sh`) is registered in **`.agents/tester/PACKS.md`** by the **tester lane**, and each phase's pack gate asserts the registration — **an unregistered pack is an unenforced gate**.

---

## 6. Research insights that shaped the plan

1. **The door is LIVE, not dark.** 21 of 37 families served `state="live"` over HTTP (probe finding,
   relayed). The door is never *refusing*-gated (`grep metrics_gate daemon/routers/metrics.py` = 0) —
   but it **does** read the switch transitively (`metrics_query/provider.py:119-132`) and can only
   **darken** a family. **"Never switch-gated" means never refuses, not never reads.**
2. **The publish path is PULL and needs ZERO flips.** `register_pull_adapter`
   (`wiring/registry.py:187-189`), the `adapt_f23` shape (`w4.py:260-313`) — pull adapters consult no
   gate. A **push** sink inherits the global gate and reads dark until a flip. **The plan spends no
   settings flip anywhere.**
3. **The receipt join is provably absent in both directions** — 3 slug-tables × 39 instance-tables =
   **empty intersection**. The ALTER target is confirmed and **quantified**, and it costs **zero new
   rows** because the per-slug retrieval rows are already being written.
4. **There is NO generic receipt decision point.** `assemble_context_messages`
   (`context_messages.py:2528`) has **eight** per-mechanism seams and **every builder discards its own
   exclusions** before control returns. Capturing them needs N receipts **or** a refactor — P4 chose
   and priced Route A.
5. **The USED stage is closed for exactly ONE mechanism (skills).** POK's is structurally
   unrepresentable. **⇒ the D bucket is not computable in principle for most carriers** — that is WHY
   the baseline reads `D=0-BY-PROOF`. A **structural limit**, not a gap.
6. **The arbitration gap is the report's headline.** `plane_workspace_discipline` lives in **FOUR**
   carriers with **nothing** reconciling them — and the project-metadata carrier is **DESIGNED to
   double-inject it** (it is literally in `POK_METADATA_ALLOWLIST`). **`grep -c 'hashlib|sha256'
   context_messages.py` = 0** ⇒ the seam **cannot even detect** the duplication.
7. **No budget cut is observable as a structured receipt field at any seam.** Six budgets, **3/3/2** by
   observability class; an in-band prose count is **not** a receipt field.
8. **`checkpoint_blobs` has THREE reclamation routes, the tightest at 24 h** — not the 168 h TTL. That
   makes `thread_id` worthless as a durable receipt key.

---

## 7. Top risks

1. **v1 is inert and will be read as broken.** Mitigation: §2 above states the observable residue and
   what "acceptance" means; the dormancy proof is a counting spy, and the honest row count is published.
2. **The seven-slot placeholder risk** — a reader mistakes PROVISIONAL for the review's spec. Mitigation:
   the markers are **literal** and gated (`G2.8`); the cut rule is a **schema field**, so "which proposal
   was cut and why" is answerable from the artifact.
3. **The secret-leak risk.** The report is transcript-shaped and this house has live precedents of keys
   reaching transcripts. Mitigation: names + `sha256[:12]` prefixes **only**, asserted under a fixture
   carrying a fake key (`G2.7`).
4. **A second scheduler sneaking in.** ANY new `asyncio.create_task` loop in the learning-engine module
   **violates C1**. Mitigation: §16 pins the attach to the existing engine; `G5.17` asserts registration
   through `aregister` (sync `register` **refuses on a live loop**).
5. **Two writers on one ledger.** Lane `edc5eca8` is on the same table P4 alters. Mitigation: contact
   before the ALTER; publish only after its verdict.
6. **A hot-path incident.** The M1 sink sits on **every LLM call**. Mitigation: never-raises,
   non-blocking, bounded queue with **DROP-and-COUNT**; `G3.2` measures dispatch p99 with the sink on
   vs off.
7. **The classifier's UNKNOWN becomes a dumping ground.** Mitigation: the harness **refuses to classify
   without evidence** and names the missing field; an empty bucket table returns `UNKNOWN` for every
   input (`G2.4`).

---

## 8. The three corrections this plan set absorbed

The plan set went through **three authoritative corrections**, and the corrections are themselves part
of the deliverable (`decisions.md` Part E) because they are the precedent for not trusting a relayed
claim.

- **REVISION 2** overturned two carried decisions: the metrics door is **LIVE** (not dark), and the
  receipt ALTER target was **resolved and reversed**. It also corrected the "two-switch package" price.
- **REVISION 3** corrected **REVISION 2** — including **its own self-correction**: E2's first edition
  claimed "`maintenance.py` NEVER mentions `checkpoint_blobs`"; that was **FALSE** (`grep -c` = 16). The
  truth is **three** reclamation routes, the tightest at **24 h**.
- **The probe's own `S-UNSHIPPED` was WRONG** — the payload ships; the real shape is
  **SHIPS-BUT-EMPTY**. And **three more brief errors** were found by the P1 worker: `skill_injection` is
  a **bool**, not a tool (the brief's mechanism is **REFUTED**); `task_schedule_list`'s cap is **50**,
  not 100; the `job_metrics()` pin is at `:820`, not `:800-804`; `CONTINUITY_JOBS` is **12** rows, not 13.

**The process lesson — phase-allocation drift has FOUR forms**, and the fourth is the dangerous one:

| Form | What happened | Detection |
|---|---|---|
| 1. **Unowned artifacts** | The A–E classifier harness and the closed label set were referenced by everyone and defined by no one | grep the set for each mandated artifact; ask which doc **DEFINES** it vs merely references it |
| 2. **Split artifacts** | The report contract was divided across two docs | decision-id set-diff across siblings |
| 3. **Wrong subject** | `phase2-plan.md` was authored as an **engine-attach** plan — P5's subject | the same diff (`D2.3`↔`D5.16`, `D2.5`↔`D5.15`) |
| 4. **DESTROYED CONTENT** | P2's rewrite **silently deleted** the attach construction body, leaving decisions that referenced a construction that no longer existed | **invisible to every cross-reference check** — the *references* survive; only what they point at is gone. The detector was grepping for the **lost content's identifiers**, not for phase names |

Plus **stale cross-phase aliases**: P3/P4 kept saying "Depends on: P2 (the engine attach)" after P2
became the report contract. **Resolution:** P5 §15's ownership table + the **10/16 relocation map** +
**P5 §16** (the reconstructed attach body, gates `G5.17–G5.26` — G5.25 = the door-off test pack; G5.26 = the staged-boot smoke fences).

---

## 9. Open decisions for the architect

Carried upward, not decided here (`decisions.md` Part F carries the options and what the plan set would
do under each). **TWO open DESIGN items remain — and “only two” is SCOPED TO DESIGN, never to the whole set:** the CONCRETE `max_runtime_s` for the consumer's gate-evaluation budget (item 1's remainder — a config number, not a mechanism) and the **`FD-1..FD-7` definitions** (§10's routed research task). **THE CARRIED-UNRESOLVED OPERATIONAL QUESTIONS (named, so “only two” cannot be read as covering them):** (i) the **`central-maintenance-weekly-v2` agent_id** (item 7 / `decisions.md` F.6 — CARRIED UNRESOLVED with candidates, not resolved here); (ii) the **UNCLASSIFIED adjudication OWNER** (`decisions.md` F.8 — an owner to be named, not a design choice); (iii) the **P2/P5 report-shape seam** (item 8 — contract vs assembly). Every other item below is RULED, CLOSED or explicitly NOT v1.

1. ~~**`extend_ceiling_seconds` and the concrete `max_runtime_s` values**~~ — **DISSOLVED by AMD-6**:
   there is no wait, so there is no extend ceiling. **Remaining for the architect:** the CONCRETE
   `max_runtime_s` for the consumer's **gate-evaluation budget** (read clock + four-case evaluation +
   one enqueue) — a config number, not a mechanism. P5 §14 item 1.
2. ~~**The artifact retention `N=30`**~~ — **RULED by AMD-9: `N = 168`**, stated in **time** (≈ 7 days at
   the hourly cadence) with a per-artifact size budget. N=30 (≈ 30 hours) is SUPERSEDED: it does not cover
   the 12 h consumer backoff plus a human read window, and the artifact IS the front door's only read
   payload. P5 D5.25 / §16.3.
3. ~~**The six first-tick staggering values** — the constraint only~~ — **RULED by AMD-9**: **210/45**
   (`learning-engine-report`), **480/60** (`learning-engine-cost-rollup`), **900/120**
   (`learning-engine-consumer`); the three `[offset, offset+jitter)` windows are **pairwise disjoint**,
   so G5.19 is structural rather than probabilistic. P5 §16.3 / G5.19.
4. **The per-job shadow override** — C2's named upgrade path, explicitly **NOT v1**.
5. **The kill-switch-key family phrasing cost** — **RULED at round 2h: LAND the render change.** The posture line renders the engine's own state under its `ENSEMBLE_LEARNING_ENGINE_ENABLED` label, **not** a generic 'enabled' and **not** inside the 'USE_ENGINE family'; `D5.16` carries the requirement.
6. ~~**The `RESULTS`-ingest format** for the weekly maintenancer~~ — **CLOSED by the leader's ruling:** the **architecture's rule stands — the registry's ROW SET IS THE FORMAT** (D1.1), and **`D.8` aligns to it** (P11b). Basis: a second format would be a second source of truth for the same rows.
7. **The `central-maintenance-weekly-v2` agent_id** — carried **UNRESOLVED** with candidates. Do not
   resolve it here.
8. **The P2/P5 report-shape seam** — contract vs assembly.

---

## 10. Routed follow-ups (explicitly NOT in this program)

The **FD-1..7 census-label definitions** (named by the brief, defined in **no** in-tree doc ⇒ a research
task inside P2) · the per-tool schema-weight derivation (absent from this tree) · the QUERY leg's
instance attribution (P4 D4.5) · the live probe to discriminate instance 3's two candidate causes · the
`snapshot_create_enabled` tension (the live value decides) · the two migrations
(`pok_write_gate_ledger.instance_id`, `engine_runs.instance_id`) · the three cross-lane coordination
actions · the `UNCLASSIFIED` subtype escape hatch (P1 D1.18) · and **`self-audit-02` / `self-audit-03`,
which could NOT be resolved** — five `pok_query` attempts returned `self-audit-01`, `staleness-01`,
`admission-01` and two unrelated rows; **no body is asserted** for 02/03.


**A CODE-POINTER GATE — ROUTED FOLLOW-UP (proposed 2026-12-04; NOT built; the evidence is the instrument's own regex).** `scripts/audit/plan_pointer_check.py`'s
`POINTER_RE` matches only `<file>.md:<line> — "<quote>"` — **the file group REQUIRES the `.md` suffix**, so **plan→CODE citations are never matched** by the
current gate; a plan→code `daemon/x.py:123 — "..."` pointer is invisible to it. The developer's premise was confirmed against the instrument's
own regex, and the fix would be **one alternation on that group**.

**Proposed design (a report, not a blocker, in its first form):** extend the file group to `[\w.\-/]+\.(?:md|py|sql|sh)` and assert, for a CODE
target, that the cited line (or a small window) still contains the quoted text — **symbol-anchored, never line-anchored**: a plan's code citation is
worthless as a bare number (site 9's `:4813` became `:4832` the moment the phase's own sink landed).

**The false-positive profile (why it must be staged, not shipped as a hard gate):** (1) code drifts constantly — an unrelated PR moves a line and
every plan citing it goes red; (2) a plan's quote is usually a PARAPHRASE, not the code's verbatim text, so a quote-equality assertion fails on wording
alone; (3) multi-line and reformatted code break single-line equality; (4) **the phase's OWN in-flight edits move the target while the plan is being
written** — the gate would red on the very lane doing the work; (5) generated, vendored and migration files move on their own cadence; (6) a typo'd
or renamed file is indistinguishable from a moved one.

**Recommended shape:** a **soft NEEDS-REVIEW signal**, not a FAIL — record the plan set's **AS-OF commit** per document (the mechanism Phase 1
already uses for its equality pin), compute per-citation drift since that commit, and report `HOLD` / `MOVED` / `STALE` with the quote's new location
when content search can find it; only a citation whose target file was **deleted or renamed** is a hard FAIL. **A gate that cries wolf gets disabled** —
so the first version must REPORT, not block, and must be measured against the plan set's real citation corpus (how many citations move per unrelated
PR) before it is ever allowed to fail a lane.

---

## 11. Provenance

Produced by the planner-stage dispatch: **1 explorer** (the REVISION 2 cross-check, 12 items A–L —
which found 18 disagreements, including three in the probe's own claims) + **6 workers**
(P1 registry+census · P2 report contract · P3 measurement · P4 receipt · P5 attach · decisions record)
+ **this synthesis** (planner, aggregator boundary per Guideline #25).

**All workers planning-only: zero code, zero test runs, zero git mutations.** `git status` shows only
the untracked planning directory; `git diff HEAD` is empty. **No commit, no promote** — the ceremony is
the user's.

**Census anchor caveat:** re-grep at use time. This set already demonstrated the drift it warns about —
`job_metrics()`'s pin was cited at three different lines by three different workers before the correct
one (`:820`) was established.

---

## 12. What "done" looks like

| Gate | Where |
|---|---|
| Every registry row carries a read-site anchor or an explicit `not-verified` | `AC1` |
| A prefix-dropped managed key is labelled **S6**, not OFF | `AC2` |
| Every census count is a **4-tuple** | `AC4` |
| Every numeric field carries `(value, method, coverage, timestamp)` | `G2.1` |
| Zero free-text false-dark labels pass the emitter | `G2.3` |
| The UNKNOWN rule is enforced by test | `G2.4` |
| The sink costs the hot path nothing measurable (p99 Δ ≤ 5%) | `G3.2` |
| The ALTER costs **no new writes** | `G4.4` |
| The join answers on **`(instance_id, candidate_slug, created_at)`** — the REAL key (`injected_at` does not exist; G4.3 flags the trap) | `G4.3` |
| The counting spy proves **ZERO** executor invocations under the shipped posture | `G5.18` |
| The tick writes **zero** rows when the engine is disabled | P5 D5.15 |
| No two consumers in flight under a simulated race | P5 §10 |
| The staged release: slot derived LIVE at stage time, dormant disclosure, **NO promote** | P5 §12 |
