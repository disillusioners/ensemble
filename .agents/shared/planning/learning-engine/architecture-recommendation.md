# Learning Engine (self-audit engine) — Architecture Recommendation (Architect Stage)

**Date:** 2026-12-02 · **Pipeline stage:** 2 of 4 (planner → **architect** → reviewer → approver)
**Plan under review:** `.agents/shared/planning/learning-engine/` @ `4bf02c122a901333321b704fd7abe1b8ebcfac0b`
(branch `feature/learning-engine`, worktree `/home/nea/ensemble-src-wt-learning-engine`, = `origin/latest`)
**Binding inputs:** the nine-deliverable plan set (5,217 lines) · the commission's eight decisions **D1–D8** ·
the front-door probe findings (relayed, never upgraded) · house POK rows `learning-engine-01-standing-self-audit`,
`learning-engine-03-ari-prompt-is-artifact`, `engine-posture-01-use-engine-flags-truthful`,
`switch-01-declared-value-is-not-behaviour` · the Emperor-set boot SLO (120 s, 2026-11-21)
**Method:** Standard Design. **Council score 1 of 4** — (c) multiple viable approaches is explicit and
commissioned; (a) irreversibility is **NO** (every v1 option is additive and reversible — a nullable column,
a pull adapter, a never-raises sink, a human-approved artifact); (d) blast radius is bounded by the
non-blocking / human-approval-lane / inert-until-flip postures; (b) cross-system touches are seam attaches
with no contract change. Consistent with the sibling `engine-arc-phase1/` ruling (council 0–1 of 4).
Three parallel analysts, **one skill each**, every anchor re-grepped in the worktree:

| Worker | Skill | Decisions | Instance |
|---|---|---|---|
| A | `data-flow-design` | **D1** publish path · **D2** liveness floor · **D6** termination clock | `9824dbb8` |
| B | `resilience-design` | **D3** dormancy · **D5** M1 hot path · cross-checks **X1**/**X2** | `c91a12b7` |
| C | `structural-design` | **D4** receipt route · **D7** census key · **D8** ari artifact | `5a1c6693` |

**Deliverable:** this file only — markdown, no code, no commit, no promote.
**Amendment round 1 (2026-12-02):** the reviewer (`cedc2086` — governor council, 2 models, unanimous)
returned **APPROVE-WITH-CHANGES** with 13 critical gaps. Its central finding: *the design is sound, the
defect is application* — the must-carry amendments lived in a document no phase plan referenced, so the
developer-facing bodies still encoded the pre-amendment design (including a P5 acceptance gate a correct
AMD-6 implementation would fail). **Seven gaps are architect-owned** and are applied in this round
(**A1–A7**); the rest are the planner's or the reviewer's. **The landing table in §5 is the address the
planner's per-phase header lines point at.**

---

## 0. Status & Verdict Summary

**Status: COMPLETE — AMEND (round 1 applied).** All eight commissioned decisions are ruled on the five
axes, with the rejected alternatives named and priced. **Eleven must-carry amendments** (AMD-1..AMD-9, **AMD-11** (reclassified at
round 2) and **AMD-14**), **two should-carry** (AMD-10, AMD-12), **one routed** (AMD-13).
**Round 1 added the landing table** (§5) that maps every amendment onto the phase·task·gate that must
carry it — without that map the amendments were in a document no phase plan referenced, which is the
defect the reviewer named.

**The plan set is structurally faithful and buildable. Three of its own decisions do not survive contact
with the code, and one commission premise has no counterpart in the tree.**

| # | Decision | Verdict | One-line basis |
|---|---|---|---|
| **D1** | Metrics publish path | **RULED — no engine family in v1** | The five signals live on the engine's own substrate; the door's only v1 consumer is a dashboard that does not exist. A family buys an AM-2 silent-omission surface, a naming ceremony colliding with lane `31e4523e`, and a `_total`-by-kind convention the house has **no linter for** |
| **D2** | Liveness floor | **RULED — own substrate + the existing route** | `GET /api/engine/jobs/{job_id}` is already shipped with a scope guard and a fail-closed 503; a dedicated route is a second auth surface for a friendlier shape |
| **D3** | Dormancy vs per-job shadow | **RULED — accept dormancy (a)**, with a **second proof** | The shadow gate ORs `executor is None` ⇒ the counting spy proves registration and inertness but **not attachment**; acceptance becomes two proofs |
| **D4** | Receipt route | **RULED — (a) ALTER at the two seams** + **5 riders (4a–4e)** | Zero new rows, zero new commits, one column; it is a **stepping stone** to the two-table spec, not a dead end. The commission's coverage guard must be **authored** — it does not exist in the plan set |
| **D5** | M1 hot-path safety | **RULED — dedicated drainer thread + bounded queue**, armed only after the flip | The plan's "four invoke sites" is wrong by one and incomplete by three paths; an engine-tick flush **dies pre-flip** (the rollup job is `SKIPPED_SHADOW`) |
| **D6** | Consumer termination clock | **RULED — (b′) read the recorded terminal task timestamp; the wait is DELETED** | The plan's wait blocks the engine's **sequential** tick and trips the stall watchdog; its rejection of (b) attacks a strawman — `task.completed_at` exists, is set-once, restart-durable |
| **D7** | Census dedup key | **RULED — confirm the key**, pin per-kind ids, add a dangling-alias self-audit row | `(source_kind, source_id)` is uuid-stable for three kinds and **name-fragile** for three; `CONTINUITY_JOBS` is name-derived on **both** sides |
| **D8** | Ari prompt artifact | **RULED — one artifact, two sections — as a SEPARATE human-lane ceremony** | T5.12's own observable shows **no** file change after merge; the `workflow.md == 0 'plane'` whole-file pin bites even inside a verbatim quote |

### What this stage changes in the plan set

- **Three reversals.** D5.6 (the engine-waits clock) is replaced; D5.7's stated mechanism (a run row left
  with `finished_at IS NULL`) is wrong — the one write path never writes NULL; D3.2's "four invoke sites"
  is wrong by one and incomplete by three paths.
- **One new decision authored.** The receipt **coverage floor** (AMD-4c) does not exist anywhere in the
  twelve plan documents — the plan's UNKNOWN rule is *evidence-based*, not threshold-based. The commission
  carries it; this stage fixes its numbers.
- **One commission premise with no counterpart.** The commission's emission vocabulary diverges from the
  plan's closed set and the front-door-relayed names diverge **in both directions** (AMD-11).
- **One anchor of mine was wrong (round 1).** `manager.py:1480` is inside the **advisory
  nudge-commission backfill** block, and its "NO pruning/TTL" sentence is about the **ADVISORY COMMISSION
  LEDGER**, not `pok_write_gate_ledger`. The POK ledger's own posture is established in AMD-4b: it has
  **no prune/TTL/delete anywhere in `daemon/`** and its real index list is
  `daemon/repositories/pok/models.py:511-515` + the partial unique at `:534`.
- **Round 2: the amendments landed.** 13 of 14 are now LANDED in the bodies (AMD-13 is PART — routed, with
  the FD-1..FD-7 definitions still open); AMD-10's landing site **moved to P3**; the closed label set is
  **14 canonical ids** (19 names enumerated across 13 table rows), not 21; and the genuinely open decisions are down to **two** (**design** items — §8 carries the operational carried-unresolved set with each owner named or its absence stated; no third design item).
- **One attribution of mine was wrong (round 1).** The five emission names beyond S1–S6 are
  **front-door-relayed**, not commission-carried — the commission's own C9 (`_commission-brief.md:170-173`)
  carries S1–S6 + FD-1..7 only. The reviewer's brief propagated the error into this document; the
  attribution is corrected here (AMD-11).
- **One open decision dissolved.** The consumer's wall-clock ceiling (F.1) stops existing: the wait is gone.

---

## 1. The eight rulings

### D1 — The metrics publish path → **NO engine-signals family in v1**

**Options and the five axes** (every cell carries its evidence):

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **(1) No engine family in v1** | **Low** — zero new seams; the door is already mounted unconditionally (`api.py:7267`) | **High** — no census/sampler load added | **High** — the engine's own substrate stays the source of truth (brief C12) | **High** — no new AM-2 label surface, no `_total`-by-kind convention to police | **Low** — **the ENGINE SUBSYSTEM registers zero `ensemble_engine_*` families** (F-1,
`daemon/services/engine/metrics.py:4-5`); **AMD-1's own census increment is ZERO**; the baseline stays
**29 / 19** and the program's **single +1 belongs to P3 alone** (D2.14 — §5 AMD-1, AMD-10) |
| **(2) One PULL family `learning_engine`** | Med — registrar + roster + verdict + **band** ceremony (`adjudication.py:229`) | High — pull reads at scrape, no write path | Med — the completeness pin must be authored | Med — naming collides with lane `31e4523e` (P3 §8.1 is BLOCKED-on-naming) | Med — census 29→30 / 19→20, one ceremony |
| **(3) Five families** | **High** — 5× registration + roster + verdict | **High** — 5× scrape families | **Low** — 5 label vocabularies to keep declared | **Low** — 5× the AM-2 silent-omission surface | **High** — census +5, five pins |
| **(4) PUSH sink (F24 shape)** | Low — one write-time call | High — no scrape cost | Med — coupled to a global knob (`w5.py:205`) | **Low** — reads dark / `series_absent` until a flip this program refuses to spend | **High** — a flip starts a recurring PG census against `ensemble_prod` + exposition + F24, global, forward-only |

**Ruling: (1).** The five mandated signals are written to the engine's **own substrate** — `engine_runs`,
the board, the receipt ledger, the M1 table — and v1 correctness needs none of them from the door. The
door's only v1 consumer for `learning_engine` signals would be a dashboard that does not exist.

**Three facts, stated so no reader can conflate two increments (AMD-1):** **(i)** the **ENGINE SUBSYSTEM
registers zero `ensemble_engine_*` families** — the engine's own projection module says so (F-1,
`daemon/services/engine/metrics.py:4-5`); **(ii)** **AMD-1's own census increment is ZERO** — this
decision registers nothing and moves no pin; **(iii)** the **baseline is 29 / 19**
(`len(CATALOG_FAMILY_VERDICTS) == 29`; 13 IN + 6 PARTIAL = 19 registered;
`tests/unit/metrics/test_metrics_family_adjudication.py:487-506`) and the program's **SINGLE +1 belongs to
P3 alone** (D2.14). P3's single M1 PULL family (already sanctioned by D2.14) remains the program's only
census +1.

**Riders — the deferred contract, fixed now so the trigger does not reopen the design.** When a consumer
appears, the family is **ONE** `learning_engine` with the five signals as series (the `decision_overlay`
shape), and it must satisfy: **kind-naming** (counters `_total`; gauges `_count`/`_depth`/`_seconds`/`_state`;
a gauge must **never** carry `_total` — the house has **no kind-vs-suffix linter**, only
`^ensemble_[a-z0-9_]+$` at `checkpoint_metrics.py:110`, so the convention is the plan's job, not the
code's); an **AM-2 completeness guarantee** (every label value the engine can emit must be declared in
`allowed_values`, because tier-3 render **silently omits** a series whose label value fails —
`_tier3_allowed`, `checkpoint_metrics.py:1683-1695` — and an omitted series surfaces **nowhere**);
a **completeness pin** comparing the `allowed_values` cross-product against served lines; and an **alert on
`ensemble_metrics_invalid_label_total`** (invalid labels are counted at set-time fold —
`checkpoint_metrics.py:790` → `:876`/`:907`/`:957`). A new family must also pick a **band** (the
zero-headroom precedent: F23 67, `decision_overlay` 411).

**Rejected:** (2) and (3) buy no v1 correctness and add a naming collision with an open lane; (4) spends
the exact flip this program refuses.
**Flip evidence:** a named dashboard or alerting consumer for `learning_engine` signals → adopt (2),
never (3) or (4).

---

### D2 — The liveness floor → **own substrate + the existing route + the posture line**

**Options:**

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **(1) Engine-router floor + posture line** | **Low** — the route is already shipped (`routers/engine.py:270-329`, mounted `api.py:7333-7335`, P6 commit `3c571f070`) | **High** — per-job read, no scrape loop | **High** — one read surface, one auth story | **High** — the 503 is the *designed* fail-closed posture | **Low** — zero flips, zero families |
| **(2) Dedicated liveness route** | Med — new router + auth + 503 contract | High — cheap endpoint | **Low** — duplicates what `/api/engine/jobs` already serves (runs tail `:292-327`) | Med — a second auth surface, the very thing D5.10 rejected for the report | Med — a review surface + scope-cage manifest entry |
| **(3) Flip `limits.metrics_enabled`, serve liveness via the door** | **High** — needs a family first (D1) | **Low** — a census poller against `ensemble_prod` on a 15 s default cadence | **Low** — couples engine liveness to a global collection gate | **Low** — the knob is forward-only for F24 and can darken a family (`availability.py:99-100`) | **High** — recurring PG census + exposition + F24 for zero liveness gain |

**Ruling: (1) — LANDED, in the TWO-SUBJECT form the planner adopted.** The posture line carries **TWO
liveness subjects, not one predicate**: **(1) ENGINE liveness** reads the engine's **own** substrate —
`engine_runs` freshness + outcome, through the **already-shipped** `GET /api/engine/jobs/{job_id}` (scope
`maintenance:read|metrics:read`, fail-closed 503), with **no dedicated liveness route** and
`limits.metrics_enabled` staying OFF (its flip starts a recurring census against `ensemble_prod` + the
exposition body + F24 — global, forward-only, for zero liveness gain); **(2) INSTANCE/MISSION liveness**
reads the `instances` row's status + the mission's own state — **never a job row, never an idle stamp**;
`last_activity_at` age is not liveness, and **an engine run row's recency is NOT an instance's liveness**
(the watchdog defect reborn: without that clause a fresh engine run masks a PAUSED consumer). A
queue-state read **MAY** serve as a **SKIP GUARD** (dedup — D5.5 case (i)); it is **NEVER a liveness
source** — the two reads are different predicates and are never substituted for one another. The line
renders `own_posture · door_state · source_per_signal` (D5.11, D5.12).

**Rejected:** (2) duplicates an existing endpoint behind a new auth surface; (3) is the global, forward-only
cost the plan set refuses to spend.
**Flip evidence:** an automated prober that cannot drive the JSON job-detail route, or an SLO needing a
sub-second health endpoint → then mount the minimal route **inside** the existing `/api/engine` router
(same scope guard), never a new top-level surface.

---

### D3 — Dormancy vs per-job shadow → **accept dormancy (a), with a second proof**

**Options:**

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **(a) Accept dormancy for v1** | **Low** — zero engine-core change; dormancy carried by SHADOW (`phase5 §16.0`) | High — one posture; the spy scales to N jobs | **High** — the single-switch invariant stays intact (`config.py:3460-3481`); `SKIPPED_SHADOW` keeps one meaning | Med — product risk only: "inert reads as broken" (plan-overview §7.1), mitigated by the §2 disclosures | **Low** |
| **(b) Per-job shadow override** | **High** — a new spec field + validation rule (`spec.py:405-450`), the gate edit, the boot-posture renderer (`boot.py:246-280`), resolver semantics | Med — better per-module rollout, but `SERVICES_*_USE_ENGINE` already owns that axis | **Low** — a 4th ladder tier; the dormancy measurement trap doubles (shadow-on vs no-executor vs override) | **Low** — a semantic change to the frozen B.2 design mid-engine-arc; `SKIPPED_SHADOW`'s meaning diverges per job, endangering the pilot gate vocabulary | **High** — a commission of its own, on a lane this program does not own |

**Ruling: (a).** `JobSpec` has **no** per-spec shadow field today (fields are exactly id / meta / trigger /
`max_runtime_s` / `timeout_policy` / `concurrency_class` / `priority` / `retry_max` / `retry_backoff_base_s` /
`retry_backoff_cap_s` / `kill_switch_key` — `spec.py:271-281`). A per-job override is engine-arc lane
territory; if that lane lands one, **adopt it, never fork it**.

**The finding that changes acceptance — the spy proves less than the plan believes.** The gate is
`shadow = self.shadow_active or executor is None` (`execution.py:440`). An **attached** executor under
shadow and a **never-attached** executor stamp the **same** `SKIPPED_SHADOW`. Therefore G5.18's counting
spy proves *registration + due-ness + inertness* but **not attachment**. Acceptance becomes **two proofs**:

- **(i) the dormancy proof** — CONFIRMED as correct for the dormant posture: the spec is registered; the
  tick computes due-ness and records skip evidence; the spy observes **zero** executor invocations across N
  due ticks; nothing downstream is produced (zero artifacts, zero board items, zero enqueues); and
  `SKIPPED_SHADOW` rows accumulate at **3 per interval tick per spec** (~72/day at a 1 h cadence) — the
  honest number, never "zero rows" (S4).
- **(ii) the attachment proof** — an **in-process shadow-off test**: construct the `EngineService` against a
  throwaway DB repo with `shadow_mode=False` and the learning-engine kill key ON, run N due ticks, assert the
  spy sees invocations and the artifacts land. This is the cleaner proof — no boot sweep, no port, no proxy.

**The frozen-binary staged boot remains the end-to-end proof, fenced:** pin
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **explicitly** (never `env -u`, which strips the ambient
guard); scrub `POSTGRES_*` **per variable** (the glob idiom is a silent no-op); use a mktemp `FAKE_HOME`
with an escape guard (never a live-shaped HOME); point `data_dir` at scratch so the report writer cannot
write live `data/reports/`; never print the ambient environment; stub the one proxy LLM call the consumer
enqueue would make. **The flip must happen only inside that fenced boot** — an operator flipping shadow on
live flips it for **all** engine jobs.

**The activation ladder — the multi-switch rule, priced and ordered.** A mechanism guarded by more than one
switch is not enabled by any one of them; the price is the sum, **in order**. For this lane the code's own
order is: **(1)** the per-job kill switch `ENSEMBLE_LEARNING_ENGINE_ENABLED` (`killswitch.py:job_killed`;
unreadable ⇒ `KILL_SWITCHED`, fail-closed; absent ⇒ not killed) → **(2)** the engine-enabled check
(`resolve_job` → `engine_enabled()`) → **(3)** `shadow_mode` false → **(4)** an executor attached. **Four
conjuncts; no single switch produces output.** Ceremony note: a kill-switch **restore is INTERVAL-bound** —
the job must come due again (≤ one hourly interval) before it executes, and AMD-9's first-tick offsets
govern that first post-flip execution.

**Rejected:** (b), on every axis but cost-per-long-term-rollout, where the existing `SERVICES_*` family
already wins. **Flip evidence:** the user's ceremony slips past a release cycle *and* another program
blocks on the audit outputs.

---

### D4 — The receipt route → **(a) ALTER at the two seams, plus five riders (4a–4e: PG mirror · index + retention posture · coverage floor · join-key rename · containment-as-assertion)**

**Options:**

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **(a) `ALTER pok_write_gate_ledger ADD instance_id TEXT NULL` + populate at the two seams** | **Low** — one field, one kwarg, two call sites (`pok_context.py:207`, `pok_ari_seam.py:188`) | Write-**neutral** — the per-slug `RETRIEVAL` rows already exist (`pok_injection.py:690-706`); read = a growing scan (rider 4b) | **High** — reuse the append-only posture (`repository.py:678-686`); the ALTER precedent is `20261107_110003_add_pok_source_tier.sql` | Med — lane `edc5eca8` coordination; the QUERY leg stays instance-less by structure (D4.5) | **Low** — one `.sql` + one mirror line, **zero** new commits |
| **(b) The two-table spec (`knowledge_delivery_receipt` + `knowledge_effect`) now** | **High** — signature changes on shared admission functions (D4.6b) | Best end-state; N new writes/day on hot seams | Med — two tables × (`.sql` + PG mirror) + N carrier wirings | **High** in v1 — a refactor bought before the substrate that would consume it | **High** |
| **(c) JSONB on `instances.metadata`** | Med — the seam must hand the slug list back (`admit_view` discards it, `pok_injection.py:318-329`) | **Low** — unbounded read-modify-write on a hot per-instance row every turn | **Low** — duplicates the ledger; cannot answer a relational per-slug join | Med — RMW hazard; the existing flag write is a boolean (`instance_messaging.py:5415-5432`), the receipt version changes its character | Low $ / high hazard |
| **(d) A `(scope, key)` int counter table** | Low-Med — new repository + table | Writes OK; **no grain** | Med | Med — **"no DDL" is FALSE**: every SQLModel table needs its own `daemon/migrations/versions/*.sql` | Low $ / low value |

**Ruling: (a) — exactly D4.1, and it is a stepping stone, not a dead end.** The join is provably absent in
both directions, and `instance_id` is **already in scope at both seams** (`pok_context.py:118`,
`pok_ari_seam.py:107`) — it is simply not forwarded into `make_retrieval_recorder`
(`pok_injection.py:645-652`). The ALTER costs **zero new rows and zero new commits**.

**Composition with (b) — the migration path.** (b) needs three things (a) does not provide: **per-event
grain** (the `RETRIEVAL` ledger rows carry no `event_id`; `gate_id` exists only on gate-chain rows),
**exclusions** (rejections are not ledger rows today — that is D4.6a's POK-IN work), and **USED** (a
separate substrate; only skills close it, via `skill_usage_records`). Cutover: **no dual-write and no
backfill** — (b)'s receipt table carries event grain + cross-carrier rows and **joins** the ledger for POK's
INJECTED leg on `(instance_id, candidate_slug, created_at)`; pre-ALTER rows are NULL ⇒ coverage labelled
**UNKNOWN-BEFORE**, consistent with D5.3's honesty rule. *Do not* pre-provision `event_id` in the same
migration: a column with no producer is the S-UNPERSISTED shape pointed the other way, and a second ALTER
is cheap under the same precedent.

**Riders.**
- **(4a) PG mirror leg.** Add `instance_id` to `_ensure_postgres_columns` (precedent: `source_tier` in
  `20261107_110003`).
- **(4b) Index — and the POK ledger's OWN retention posture, stated.** The ledger's real index list is
  `daemon/repositories/pok/models.py:511-515` (`idx_pok_ledger_project_id` · `idx_pok_ledger_project_phase`
  · `idx_pok_ledger_project_created` · `idx_pok_ledger_gate_id` · `idx_pok_ledger_entry_id`) plus the
  partial unique `uq_pok_ledger_gate_chain` (`:534`, partial on `gate_id IS NOT NULL`); **none covers
  `instance_id`**. **The retention posture is the ledger's own: there is NO prune, TTL, delete or cleanup
  for `pok_write_gate_ledger` anywhere in `daemon/`** (grep-verified). ⛔ *The earlier `manager.py:1480`
  anchor was WRONG* — that "NO pruning/TTL" sentence belongs to the **advisory nudge-commission**
  ledger, not this one. So the ledger grows ~2,844 rows/day (probe finding, relayed) without bound.
  **AMD-4b bounds the READ (an index on `instance_id`), not the GROWTH** — the growth needs a retention
  policy, which is a separate commission (routed). Add the index after lane `edc5eca8`'s verdict; the
  plan's "no index" posture must cite this retention explicitly.
- **(4c) The coverage floor — a NEW decision (the commission's premise has no counterpart in the tree).**
  Coverage = (rows carrying a non-null `instance_id`) ÷ (rows in the window), published as a 4-tuple.
  **Floor F = 0.90.** When coverage < F, the per-incident **INJECTED** stage renders
  `UNKNOWN-BY-COVERAGE(value, floor, method)` for **every** incident in the window — never "not injected".
  Aggregate counts stay valid as 4-tuples (they do not depend on the join). Pre-ALTER rows sit below the
  floor ⇒ `UNKNOWN-BY-COVERAGE`, which is exactly the honest state. The plan set's UNKNOWN rule is
  *evidence-based* (`phase2-plan.md` T2.5/G2.5; the fifth capture-admission column), **not** threshold-based
  — the floor is therefore authored here, as a named decision, not inherited.
- **(4d) Join-key rename.** G4.3 names `(instance_id, slug, injected_at)`; there is **no `injected_at`**
  column — the ledger's 24 columns carry `created_at`, and a `RETRIEVAL` row's `created_at` *is* the
  injection time. Rename in G4.3 or state the gloss.

**Hot-read-path containment (X1) — VERIFIED SUFFICIENT.** Threading is a pure kwarg pass: `instance_id` is
already an in-scope plain `str` at both seams; the ledger row construction and append both sit inside the
existing per-row try/except (`pok_injection.py:690-706` — "the retrieval metric is lost; the POK block is
unaffected"), and the ari seam additionally wraps its whole build in its own never-raise try
(`pok_ari_seam.py:111-117`). **Two rules: (i) pass the value in — do not move any derivation (repo read,
ContextVar dance) inside `_record`; (ii) no second wrapper is needed.** A failed ledger append costs a
metric, never a POK block, never a query result.

**The funnel and the structural limit.** ELIGIBLE→ADMITTED→INJECTED→USED; **USED is closed for SKILLS
ONLY** (`skill_usage_records`) and is **not computable in principle** for the other carriers — there is
**no `pok_feedback` tool** (repo-wide grep over `daemon/` and `agents/` = 0 hits), `access_count` is
query-path only, and the ledger records injection, not use. `D=0-BY-PROOF` is therefore a **structural
limit, not a gap to be closed**, and must render as a proof, never as a measurement.

**Rejected:** (b) in v1 (price in D4.6b; buys a refactor before the substrate); (c) (D4.2's reasons
verified — unbounded RMW on a hot row, duplicate of the ledger, no relational join); (d) — strictly
dominated, and its "no DDL" framing is false.
**Flip evidence:** lane `edc5eca8`'s audit concluding the ledger is at a size/retention ceiling a column
would breach → (c) as the named fallback; or a measured material per-row write cost → a **second** table
with an event grain and a `(instance_id, event_id, slug)` key, never a mixed-grain table.

---

### D5 — M1 hot-path safety → **dedicated drainer thread + bounded queue, armed only after the flip**

**The sink shape (the reviewer's primary focus).**

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **Drainer thread + `queue.Queue(maxsize=N)` + `put_nowait`** | Med — one thread, one queue, a closed counter-label set | **High** — bounded memory at any call rate; **micro-batch flush (≤5 s or ≤500 rows)** off the hot path | High — one owner (P3); the lifecycle is explicit | **High** — loss bounded by `maxsize` **by construction** | Low — one daemon thread |
| In-loop accumulator flushed by the engine tick | Low | **Low** — the buffer must hold a full hour **pre-flip** | **Low** — couples the flush to a job that cannot run until the user's flip | **Low** — silent weeks of drops while dormant (the rollup job is `SKIPPED_SHADOW`) | Low $ / wrong until the flip |
| Fire-and-forget task | Low | **Low** — unbounded task creation under bursts | Low — cancellation/shutdown discipline is a known foot-gun | **Low** — cancellation leaks | Low $ / hazardous |

**Ruling: the drainer thread.** The invoke sites are async frames, so the sink must never await; the
`put_nowait` path is tuple-build + enqueue inside a try/except-drop — microseconds. **The engine-tick flush
is rejected outright: the rollup job is `SKIPPED_SHADOW` while dormant, so a tick-flushed buffer would fill
and drop silently for weeks.**

**Arming — v1 keeps the inert posture strictly.** The sink is armed by a **per-boot boolean** read from the
environment (`ENSEMBLE_LEARNING_ENGINE_ENABLED` + engine enabled). **Disarmed ⇒ the call site does one
branch and returns** — zero allocation, zero queue operation, no new write path on the daemon's hottest
path at merge time. This is a deliberate trade: the M1 ledger starts cold at the flip instead of
accumulating pre-flip history, and in exchange **v1 ships with zero live write paths** and the "ships
dormant" claim stays literally true.

**Failure policy — DROP-and-COUNT.** A closed counter-label set `{buffer_full, db_error, drainer_dead}`,
readable through the M1 rollup's own summary row (P3 owns the family; **no new family** — D2.14/D3.8). A DB
error at flush ⇒ **one** bounded re-enqueue, then drop-count, never raise. A dead drainer ⇒ loss bounded by
`maxsize` by construction, with lazy resurrection (the rollup job or a tick checks `is_alive()` and
restarts it); no supervisor thread of its own.

**Restart durability — accept in-process loss and DISCLOSE the bound:** ≤ `maxsize` rows plus one in-flight
micro-batch. Zero-loss write-through is rejected (a DB round trip on every model call).

**The cost proof (G3.2) must be re-specified.** An end-to-end p99 measured against the real proxy is
dominated by upstream variance — **dishonest by construction**. It must be: **(a)** an in-process A/B **in the
same process** (sink toggled by env, fixed corpus), segment-timing the tuple build + `put_nowait` and
reporting p50/p99/max; **plus (b)** an end-to-end regression on the mock lane to control provider noise.
The methodology rides the house's `tests/benchmarks/measure_tokens.py`.

**Coverage — the surface, reconciled to the code (round 2c).** The plan's "four invoke sites" was wrong,
and **so was this document's own round-1 "eight"** — it carried `dispatch_no_tools`, which **has no site**
(`current_llm` is `llm_with_tools` or `llm_standard`, and `llm_standard` is ALWAYS tool-bound,
`graph.py:9591`), and `summarizer_snapshot`, whose emission point is `summarizer_compaction`'s own
(`compaction.py:4677`). **`phase3-plan.md` §3.1 is the CANONICAL census** (the label→anchor→tools→reader table; D3.2), and it now
carries the sourced total: **TOTAL SURFACE = 30 emission points — 17 LangChain `.invoke` + 10 raw-SDK chat +
3 embeddings; v1 = 11 in scope, one label per site, NO label without a site; excluded = 19** (the eleven prior
**plus** the eight the **turn-3** re-audit found in neither list — `pok_gate.py:1161`, `memoir_poignancy_service.py:698`,
`memoir_persona_gate.py:1111`, `memoir_reflection_service.py:1366`, `memoir_embedding_worker.py:245`,
`snapshot_search_service.py:854`, `skill_embedding_service.py:153`/`:204`, each verified with its wiring).
**The EMISSION-POINT UNIT and the METHOD NOTE are stated canonically for THIS document in §3.1** (the LLM surface census), which carries both alongside the count; **the phase bodies mirror the same three facts** (the body/ledger pattern) — so "stated once" is scoped to this document, not to the set. **This list IS the v2 extension list** — v1 stays **11**,
the exclusion is **ENUMERATED at 19**, and the rollup is a **LOWER BOUND**; do **NOT** silently widen v1
without a new decision. The 11 in scope: **eight in `daemon/graph.py`** — `:9842` dispatch ·
`:9900` dispatch_heal_retry (the W2 heal-once re-invoke) · `:10311` post_compaction · `:10340`
post_compaction_heal_retry · `:3285` pre_terminal_repair · **`:2081` summarizer_loop_repair**
(`LoopRepairer._summarize_loop`) · `:12544` watchover_check · `:12670` watchover_snapshot — **plus**
`compaction.py:4677` summarizer_compaction · `symptom_repair_engine.py:799` summarizer_symptom ·
`skill_search_service.py:1574` skill_selector (raw SDK ⇒ `response.usage.*`, not `usage_metadata` ⇒ the
**dual reader**). **The other 19 sites are NAMED as the v2 extension list** (`phase3-plan.md` §3.1's COVERAGE
block) — v1 does not cover them, their tokens are absent from M1, and **the per-instance rollup is therefore a
LOWER BOUND wherever they fire**. This document does **not** claim a fully-enumerated surface: it claims
**11 measured against §3.1's census — 30 emission points, v1 = 11, excluded = 19 — the excluded sites named
there**.

**The one-table shape.** `ts` · `instance_id` (nullable) · `project_id` · `agent_id` (nullable) · `model` ·
`site` (a **closed** vocabulary of **eleven**, one per in-scope site: dispatch · dispatch_heal_retry ·
post_compaction · post_compaction_heal_retry · pre_terminal_repair · summarizer_loop_repair ·
watchover_check · watchover_snapshot · summarizer_compaction · summarizer_symptom · skill_selector —
`dispatch_no_tools` and `summarizer_snapshot` were DELETED from this document's round-1 eight: the first has
no site, the second shares `summarizer_compaction`'s emission point) ·
`prompt_tokens` · `completion_tokens` · `total_tokens` (nullable) · `usage_missing` (flag). The rollup stays
a **recursive CTE over `instances.parent_id`** (D3.4 — never `instance_hierarchy`, whose rows are transient
and would silently lose every revived child's tokens). **Record `instance_id IS NULL` rows — never skip
them:** a skipped row corrupts the *global* total, while the CTE simply excludes NULLs (a NULL instance
cannot root a lineage) and `site` attributes orphan tokens to the non-instance surfaces. Nullable token
columns cover upstream silence (`usage_missing`) — the S-DEGENERATE guard.

**Pruning — the prune must not be owned by a learning-engine job.** A `SKIPPED_SHADOW` job never prunes, so
an M1 table whose prune rides the rollup job grows unbounded through the dormancy gap. Name an **always-on
daemon maintenance** owner (the house's existing sweep idiom).

**Never repeat the tool-usage tap's deliberate `instance_id` drop** (`tool_usage_observation.py:255-271`;
key `(day, project_id, tool_name, agent_id)`) — that drop is exactly the failure the receipt exists to
detect.

---

### D6 — The consumer's termination clock → **(b′) read the recorded terminal task timestamp; the wait is deleted**

**Options:**

| Option | Complexity | Scalability | Maintainability | Risk | Cost |
|---|---|---|---|---|---|
| **(a) Inline wait, as D5.6 reads it** | Low — the mechanism exists | **Low** — the tick dispatches due jobs **sequentially** (`execution.py:196-198`): a multi-hour wait stalls **every** engine job and stops the watchdog's liveness stamp | **Low** — wait + gate + extend + wedge in one executor | **Low** — watchdog false-stall (`watchdog.py:137-147`); the extend-wedge stamps `dead=1` at hold > 2× `max_runtime_s` (`execution.py:229-260`) | **High** — holds a `to_thread` thread and the tick for hours |
| **(a2) The wait, made tick-safe** | **High** — modifies the shared tick loop (engine-arc territory) | High | **Low** — a special-cased concurrency path in the core loop | Med — concurrency bugs in the core | **High** — engine-core surgery in P5 |
| **(b′) Read the recorded terminal timestamp at gate time** | **Low** — one `SELECT`, no wait | **High** — the tick is untouched | **High** — the clock is one recorded column read at one site | **High** — written by a **status-guarded terminal transition** (`task/repository.py:4771-4772`), **effectively-once** (the guard makes the UPDATE a no-op for an already-terminal task) and restart-durable; skew ≈ 0 against a 12 h clock | **Low** — nothing held |
| **(c) The consumer self-reports** | Med — a new write contract at ari termination | High | **Low** — a second writer for a fact the DB already records | **Low** — a crash before the report means the clock never resets | Med — prompt-lane + write-path work |

**Ruling: (b′).** `task.completed_at` **exists** (`task/models.py:275`) and is written **set-once** via
a **status-guarded terminal transition** — `UPDATE task SET result = :result, completed_at = :completed_at WHERE id = :task_id AND status = :status_completed` (`task/repository.py:4771-4772`; the failed path `:4884-4885`; the cancel path `:4972`) — **effectively-once** and durable across restarts. ⛔ **The `COALESCE(completed_at, …)` at `:3466` is NOT this column** — it sits inside `UPDATE message_queue … WHERE message_id = :task_message_id`, i.e. the **MESSAGE_QUEUE's** column. The clock reads
`MAX(task.completed_at)` over the prior consumer ari's task rows. `instances` has **no** terminal
timestamp (verified: only `last_activity_at`, `boot_re_drive_at`, `created_at`, `updated_at` — and
`updated_at` is auto-bumped on every update, `instance/models.py:199-201`, so it is unusable as a terminal
mark). `engine_runs.finished_at` stays the **receipt**, never the **clock**.

**The plan's rejection of (b) attacks a strawman.** D5.6 rejects "(b)-only" because "polling the ari
instance's `status` each tick would make `finished_at` the **observation** time, not the termination — a
silent skew under load." That is a correct objection to **polling a status**; it is **not** an objection to
**reading a recorded, set-once completion timestamp**, whose skew is ≈ 0 and which needs no polling at all.
The objection must be re-aimed at what it actually forbids.

**The gate's case (i) predicate must be WIDENED.** "A RUNNING consumer ari exists" does not cover: a
**dead-lettered** consumer (no completion timestamp, no running instance), and a **stuck `PROCESSING`
background job** after a restart, which wedges the `system_background_queue` head (`concurrency_limit=1`).
The predicate becomes: *the consumer instance is RUNNING **or** the consumer job is in a non-terminal
queue state*.

**The dead-letter case must fail OPEN to delivery.** No completion timestamp **and** no running consumer
⇒ the prior consumer is gone ⇒ **enqueue**, with a counted event. Reading it as "never terminated" is
precisely D5.7's named fear — a permanently throttled consumer. "Autonomy throttled, delivery never" is
the invariant (D3.7); the same must hold for the clock.

**D5.7's mechanism drifts.** The plan says a restart mid-wait leaves the run row with `finished_at IS NULL`.
The column is nullable, but **the one write path never writes NULL**: `append_run` happens only inside
`stamp_terminal` at terminal time (`state.py:141-159`), and `stop()` cancels with no stamp
(`engine.py:147-168`). The operational consequence stands — the gate would read the stale last-terminal run
— but the mechanism is **row-absence**, not a NULL row. Under (b′) the consequence disappears entirely: the
clock no longer depends on the engine's stamping at all.

**F.1 dissolves.** With no wait there is no wall-clock ceiling to choose: no `extend_ceiling_seconds` for
this lane, and the consumer's `max_runtime_s` becomes the **gate-evaluation budget** (seconds) with
`timeout_policy="cancel"` — the plan's `timeout_policy="extend"` for the consumer is withdrawn.

**Batcher and front-door read — confirmed as decided** (D5.4/D5.5/D5.10; greenfield, no code exists to
verify): one board item per **action group**, whole-group FIFO packing (≤ 8 reports / ≤ 40 actions per
batch), an oversized group escalates; and the **single front-door read is the report artifact's JSON** —
pending set and ledger rollup in one call — **never a new REST route** (a new route is a new auth surface
with its own 401/302/503 story, for data its only consumer already has).

**Rejected:** (a) and (a2) — (a) blocks the sequential tick and trips the stall watchdog; (a2) is
engine-core surgery this program does not own; (c) creates a second writer and a crash window.
**Flip evidence:** proof that a consumer ari's terminal task row completes materially earlier than instance
termination (a finalization/attestation lag exceeding minutes) ⇒ a terminal-lag bound is needed.

---

### D7 — The census dedup key → **confirm the key, pin the per-kind ids, add a dangling-alias audit row**

**The key is confirmed** — `(source_kind, source_id)` with `CONTINUITY_JOBS` as the alias table (12
`ContinuitySpec` rows, `engine/estate.py:68-158`, carrying `job_id → services_attr → default_seconds →
category → service_tag → module_info`). But **stability fails by mechanism for three of the six kinds**:

| Kind | `source_id` | Rename-stable? |
|---|---|---|
| schedule | the schedule uuid PK (`source/models.py:81`; the name is a separate column) | **Yes** |
| job-queue fire | inherits the schedule uuid via `dispatch_intent` (`dispatch_intent.py:126`) | **Yes** |
| board output | the task execution id | **Yes** |
| engine_job | the spec id — **upsert BY id**, but the id is a convention-frozen **name**, and the mechanism expressly permits "a rename is a re-registration with an explicit migration note" (`engine/models.py:133-141`) | Convention only |
| daemon_loop | the qualified module path (the R7 grep discipline) | **No — name-derived** |
| db_view | the view name | **No — name-derived** |

⇒ **D1.10's own rationale ("names are not stable ids") is violated by three of the six kinds.** And
`CONTINUITY_JOBS` is name-derived on **both** sides (legacy = `services_attr` + `module_info`; spec =
`job_id`), so a legacy rename without an `estate.py` edit **dangles the alias and double-counts one surface
as two**.

**Riders.**
- **Pin the per-kind `source_id` semantics** — a uuid wherever a uuid exists; a frozen name plus the
  migration-note discipline where convention is the only mechanism.
- **Add a dangling-alias row to the registry's self-audit** (D1.12): a dangling alias is a *self-audit
  finding*, not a silent split. The census can detect it — the `module_info` the alias names is not found by
  the code-derived census.
- **The census-state truth table — with TWO UNKNOWN cells**, over (legacy_enabled, spec_registered,
  last_run_outcome): armed-and-fired (either leg fires; the alias makes it **one** surface) · armed-never-fired ·
  disabled (neither leg) · stopped (armed one-shot, fired-once then terminal — orthogonal to the alias) ·
  **UNKNOWN** when legacy is off but a spec is registered (cannot distinguish "disabled" from
  "armed-pending-flip"; calling it "stopped" would violate D1.15's definition of stopped) · **UNKNOWN** when
  a spec is registered but the engine flag is unreadable (the flag must be R4-read at the read site).

**Rejected:** name-dedup on the surface name (D1.10's rejected alternative, and now shown to be unstable for
half the kinds); dropping the alias table (it is the only thing preventing a legacy/engine pair from
inflating the population and the cost rollup); silently assigning the `central-maintenance-weekly-v2` owner
(D1.13 — carried unresolved with the candidate set; a guess would convert a visible disagreement into a
silent number).
**Flip evidence:** an in-tree rename without an `estate.py` edit ⇒ move kind `engine_job` to
`engine_jobs.id` (the uuid).

---

### D8 — The Ari prompt artifact → **one artifact, two sections — as a separate human-lane ceremony**

**The shape is right; the sequencing is wrong as carried.** One artifact (`agents/ari/workflow.md`) carrying
two sections — the **System Report duty** and **`## Nest-management authority and its boundary`** — so one
regen, one re-pin, the four invariants and one approval lane land both. But:

- **The plan already routes the duty without a file write.** T5.12: "via the DB-versioned prompt lane,
  **NEVER a file write** … the approval is a human session's, not this lane's" (`phase5-plan.md:174`), and
  §11.5's observable shows **no** file and **no** baseline change after merge. ⇒ the two-section merge is a
  **second act** and must be scoped **outside T5.12**, or it contradicts G5.10/R5.9's own observable.
- **The write path is already closed.** `check_write` (`daemon/tools/prompt_artifacts.py:265-300`) refuses
  at exactly two call sites (`filesystem.py:1985` write_file, `:2466` edit_file) and fails closed on its own
  exception; reads are unguarded. The DB lane is create → submit → approve (**HUMAN SESSION ONLY**) →
  select (`daemon/routers/prompts.py:801-828`, `:700-735`, `:616-663`, `:828-867`). The POK row
  `learning-engine-03-ari-prompt-is-artifact` is binding: **no agent may write it.** No task in the plan
  implies an agent write — **consistent.**

**The seal ceremony, verified.** `scripts/protection/generate_prompt_artifact_baseline.py` hashes **file
bytes** (sha256 per file, sorted, sha256sum-compatible; `--check --tree <dir>`) · the re-pin site is
`SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`) with the ari entry at `:1454` · the
**four invariants** are: (1) the seal map has exactly **35 rows** (`:505`); (2) every sealed row matches
real bytes — "0 stale" (`:511`); (3) re-pinned rows **moved** — anti-cosmetic (`:529`); (4) untouched rows
keep base values — anti-blanket-restamp (`:539`); plus the partition invariant (`:550`).

**Which invariant bites.** (1) no · (2) **YES, BY DESIGN** — any byte change to `workflow.md` REDs until its
pin moves; that *is* the tripwire, and it is satisfied by the re-pin, not by weakening the test · (3), (4),
(5) no, provided **only** `workflow.md`'s row moves.

**The `workflow.md`-specific traps.** `count(DUTY_HEADER) == 1` per duty file (`:362-371`) · the duty block
must be the **last** top-level section (`:374`) · the block's bytes are sha-pinned (`:387`) · `report_anomaly`
exactly once (`:464`) · the tail assumption (`_cardinal_count(text[:-len(DUTY_BLOCK)])`, `:483-488`) is only
correct while the block is the file's suffix. ⇒ **`workflow.md` must NOT adopt the `## Reporting Anomalies`
header** — that would make it a duty file subject to the block-sha / last-section / cardinal tests and RED
the suite. (Verified: `workflow.md` carries no duty block today — "## Reporting Anomalies": workflow 0 /
rule 1 / soul 0.) A **distinct** header is required, and the new section must sit **before** any
tail-sensitive content.

**The sharp edge — the terminology pin.** `agents/ari/rule.md` == **exactly 1** case-insensitive `plane`
(the backing note); `workflow.md` == **0**; `soul.md` == **0**; a whole-file token match, mutation-proven
(`tests/unit/test_ari_pm_terminology_pins.py`). ⇒ a Nest-management section containing the token **"Plane"**
— **even inside a verbatim Emperor quote** — REDs the suite. **The pin is checked BEFORE the merge; if the
verbatim grant needs the token, the pin is amended first (a human-lane act).** The text is never reworded
to satisfy a test, and a RED suite is never accepted as "a review note".

**Placement.** `workflow.md` (the duty is a **procedure** — what to do when a report arrives) is the ruling;
`rule.md` is the rejected alternative (it already hosts boundary-style duties, but it carries the EXACTLY-1
pin and the System-Report duty is a procedure, not a prohibition). **No second carrier exists:** the
Nest-management text has 0 hits in `agents/` (net-new content — every pin collision above is prospective),
and — **outside §11.6's planned insertion, where the grant now sits verbatim** — it appears in no other plan
document; "System Report" is in no ari prompt artifact; `rule.md:323`'s "## Reporting
Anomalies" is the **different** `report_anomaly` tool duty.

**Evidence correction (round 1).** The reviewer's CG-9 statement that "EMPEROR VERBATIM returns 0 hits
across all thirteen files" is **OVERSTATED**: there are **4** hits — `_commission-brief.md:24`,
`dark-switch-registry.md:15`, `phase1-plan.md:26`, `plan-overview.md:30` — and **every one of them is the
PROVENANCE RULE itself** (the sentence stating that the Emperor's words are credited only where an
in-tree artifact attributes them), **not** the grant. **The substantive finding stands, in the qualified form
the body now carries (`phase5-plan.md:473`):** **no document OUTSIDE §11.6's planned insertion text carries the
grant text** — the Nest-management text has 0 hits in `agents/`, and the section title appears only in this
document. ⛔ The earlier "0 in the plan set" was **false at HEAD**: **the plan set carries ten `EMPEROR VERBATIM`
occurrences** (**5** in `phase5-plan.md`, including the grant itself at `:460`; the other five are
provenance-rule occurrences) — plus this document's own mentions, which are excluded from that count. The
honest count is **four provenance-rule occurrences outside P5 §11.6's insertion**. The corrected statement is the one to quote.

---

## 2. The decisions the plan routed upward — closed, with two open

| Id | Question | Ruling |
|---|---|---|
| **F.1** | The concrete `max_runtime_s` value per spec | **PARTLY DISSOLVED by AMD-6 — the `extend_ceiling_seconds` half is WITHDRAWN; the concrete-value half is STILL OPEN.** The wait is gone: the amended D5.6 is the recorded set-once clock, the engine tick is **never held**, `timeout_policy="cancel"`, and `phase5-plan.md` §14 item 1 is struck through ("DISSOLVED by AMD-6"). **What remains open is the concrete `max_runtime_s` per spec** — the consumer's is the **GATE-EVALUATION BUDGET** (read the clock, evaluate the four cases, enqueue), **NOT the ari's runtime**; `validate_spec` enforces `SPEC_MAX_RUNTIME` > 0 (`daemon/services/engine/spec.py:405-450`) but **the house's values are not in this tree**, so no number is invented here |
| **F.2** | The artifact retention N=30 | **N = 168, stated in TIME not count.** At the **hourly** cadence, N=30 retains ≈ **30 hours**. The artifact **is** the front door's only read payload (D5.10), so its life *is* the front door's read window; 30 h covers the 12 h consumer backoff but not a human read. 168 batches ≈ 7 days, with a per-artifact size budget and the same sweep. The artifact is still **not** the ledger (board items + `engine_runs` are), so a sweep never loses a record |
| **F.3** | The per-job shadow override | **NOT v1 — see D3.** Accepted dormancy with a two-proof acceptance; adopt an engine-arc per-job switch if it ever lands, never fork it |
| **F.4** | The kill-switch-key family phrasing cost | **RULED AT ROUND 2h — LAND THE RENDER CHANGE.** `ENSEMBLE_LEARNING_ENGINE_ENABLED` is kept (the husk precedent is rejected — an unlabelled semantic inversion), and the phrasing cost is **fixed, not merely disclosed**: **the boot posture line renders the engine's own state under its own `ENSEMBLE_LEARNING_ENGINE_ENABLED` label — not a generic "enabled", and not inside the "USE_ENGINE family"** — a one-line render change in this lane's own boot block, not a shared-surface change. **This is compatible with dormancy**: it changes what the posture line *says*, not whether anything executes. **Carrier: `D5.16` now carries it** (`phase5-plan.md:114` — *"the posture line **RENDERS** the engine's own state"*, with *"a gate leg (T5.7's render + G5.9) asserts the line carries the label AND the engine's state"*). **AMD-9 is LANDED** |
| **F.5** | The RESULTS-ingest format | **RULED HERE — the registry's row set IS the format** (D1.1): a RESULTS contribution is a registry row (or rows) carrying the same fixed column set and the same 4-tuple rule; no new wire format is invented. **⇒ CLOSED (round 2i) — `decisions.md` D.8 has ALIGNED to this ruling** (`decisions.md:423`: *"a disagreement between two normative documents is not an open item — it is a stale state"*; *"the open-item count returns to TWO"*). **F.5 is RULED, not open** |
| **F.6** | The `central-maintenance-weekly-v2` owner | **CARRIED UNRESOLVED** (D1.13) — the row is counted, the candidate set is recorded, and the 8-vs-9 disagreement is named in the accuracy statement. A guess would convert a visible disagreement into a silent number |
| **F.7** | The P2/P5 report-shape seam | **P2 owns the contract, P5 renders it** (P5 §15.2: "Where P2's rewritten text and this doc's §3.1 disagree on order, **P2 wins**"). The eight-section spine and the rendering rules live in P2; P5 owns the machinery that produces the artifact. One order, one owner |
| **The reason-token vocabulary** | Where the receipt's `refused_by_reason` tokens come from | **NAMED DEPENDENCY — NOT YET COMMITTED.** `daemon/services/snapshot_reason_codes.py` **does not exist in this tree** (verified). The vocabulary is owned by the **snapshot-substrate lane** (`31e4523e`). **Rule:** consume the constants **BY NAME** once committed; until then carry the **published lexemes with a documented mapping** — **never re-derive them**. **Owner:** `31e4523e` (the enum); **P4 · T4.2** (the consumer, which captures the reason token at `admit_view`). **Blocking condition:** T4.2 is blocked on the enum's commit for the reason-token vocabulary; the interim mapping is a **published, reviewable table**, not a re-derivation. **Resolution action:** on the lane's commit, re-point T4.2's constants at `daemon/services/snapshot_reason_codes.py` **by name** and delete the local mapping in the same change. |
| **F.8** | The `UNCLASSIFIED` subtype escape hatch | **RETAIN as a subtype value, not a subtype.** A row whose read site cannot be classified is `UNCLASSIFIED` with the **missing field named** — never folded into "off" (D1.5: an unreadable switch is not an off switch) and never counted in `switches_off_count`; it is counted in `switches_unverified_count` |
| **NEW** | The six first-tick staggering values (P5 §16.3) | **AMD-9** — the six numbers are authored below |

**THE GENUINELY OPEN ITEMS (round 2c — re-read against the FINAL bodies).** **The residuals that touch the
bodies are closed; the carried-unresolved and not-yet-committed items stand as recorded.** **Two items remain
genuinely open, and only two**:
**(1) the concrete `max_runtime_s` value per spec** — the consumer's is the gate-evaluation budget (read the
clock, evaluate the four cases, enqueue), **not** the ari's runtime; `validate_spec` enforces
`SPEC_MAX_RUNTIME` > 0 (`daemon/services/engine/spec.py:405-450`), but the house's values are not in this
tree, so **no number is invented here**.
**(2) the FD-1..FD-7 definitions** — a routed research task (`decisions.md` Part D, D.2): seven canonical
ids with **no in-tree definition**, hence **not emittable**; the emitter's closed-set assertion can be
built while the FD half is empty.
**F.5 (the RESULTS-ingest format) is NOT an open item** — it is **RULED** here (the registry's row set IS
the format, D1.1) and **`decisions.md` D.8 has been CLOSED to match** (`decisions.md:423`: *"a disagreement
between two normative documents is not an open item — it is a stale state"*; *"the open-item count returns to
TWO"*). There is no third item.

**R2 — CLOSED.** The `decisions.md` Part F residual this document recorded at round 2 **has
been fixed in the bodies**: the ledger's Part F Options and closing paragraphs now carry the amended
set-once / receipt / `cancel` form — **verified by content against `decisions.md` §F.1** (the strings
"D5.6 prescribes" and "the consumer waits" both return **0 hits**). This document's open-decisions table (§2)
remains the architect's statement of what is open; it **no longer supersedes anything** in Part F, because
Part F now agrees with it.


## 3. Carried vocabularies, invariants and the honest gaps

### 3.1 The LLM surface census — the count, the unit, and the method note (canonical for THIS document; the phase bodies mirror it)

**THE COUNT** (sourced to `phase3-plan.md` §3.1, the canonical census; D3.2): **TOTAL SURFACE = 30 emission
points — 17 LangChain `.invoke` + 10 raw-SDK chat + 3 embeddings; v1 = 11 in scope, one label per site, NO
label without a site; excluded = 19.** The 19 excluded are enumerated in §3.1 (the eleven prior plus the eight
the **turn-3** re-audit found in neither list), each verified with its wiring; **that list IS the v2 extension list** — v1
stays **11**, the exclusion is **ENUMERATED at 19**, the rollup is a **LOWER BOUND**, and v1 is **not** widened
without a new decision.

**THE EMISSION-POINT UNIT** (stated in `phase3-plan.md` §3.1 and both D3.2 rows): one site = **one model
invocation that produces usage, however reached** — an inner `_do_chat_call`/`_factory` **IS** the emission,
the outer `invoke_raw_with_failover` is the **path**; a test-only branch is **not** a site.

**THE METHOD NOTE — why a call-expression census undercounts (the reason this document's round-1 list was
short):** a bound-method callable handed to `asyncio.to_thread` (`asyncio.to_thread(llm.invoke, …)`) — or to
`invoke_raw_with_failover` — is an **ATTRIBUTE reference, not a `Call` node**, invisible to an AST `Call`-scan
(the likely reason `graph.py:2081` was missed); a census must also match the attribute-reference form
(`\.invoke\s*,`) and the raw-SDK factory pattern.

**The seven dark-switch SUBTYPES** (the registry's **eight** instances — the plan-overview's "for all eight"
was a slip about the instance count, not a ninth subtype; **REMEDIATED** at `plan-overview.md:72`, which now reads
**"EIGHT INSTANCES ACROSS SEVEN SUBTYPES"**): **S-OFF** (flip a key) · **S-UNREACHABLE** (grant a
capability) · **S-UNCALLED** (wire a caller or retire) · **S-DEGENERATE** (real input, not a switch) ·
**S-UNSHIPPED** (release-payload change) · **S-SET-BUT-SOURCELESS** (fix producers) · **S-UNPERSISTED** (add
a column). The load-bearing invariant: **a switch whose read site is dark is DARK, not OFF**; `has_gate`
and `gate_effective_state` are separate columns (D1.4), and an unreadable row is counted in
`switches_unverified_count`, never in `switches_off_count` (D1.5).

**The emission vocabulary — the commission's set, the plan's extension, and the front-door relay.**
The **commission** carries **S1–S6 + FD-1..7** (`_commission-brief.md:170-173`, C9): **S1**
two-ceilings/two-populations · **S2** stale-snapshot-survives-restart · **S3**
headline-describes-dark-behavior · **S4** structural-zero-reported-as-store-property · **S5**
denominator-wrong-by-construction · **S6** key-queried-by-wrong-name-reads-as-absent — plus census
**FD-1..7**. The **plan** adds **S7** (switch-scope misread; D-CM-1, `consolidation-map.md` §6).

**Five further names — reason-code-collapse · wrong-subject · proxy-for-state · turn-end≠dead ·
render-time-silent-drop — are FRONT-DOOR-RELAYED, not commission-carried:** the commission's own C9 does
not contain them. (Round-1 correction: this document originally attributed all eleven to "the
commission", which violates the provenance rule at `plan-overview.md:27-38` — the commission's words are
credited only where an in-tree artifact attributes them.) Because the emitter **REFUSES** an unregistered
label (`LABEL_UNREGISTERED` + a counter), the five relayed shapes have no home until they are mapped or
added as new label rows, and the plan's **S7** and **FD-1..7** are absent from the relayed list.

**The count is now DERIVED from the landed reconciliation table** (`phase2-plan.md` D2.16 + §4.0b):
**names enumerated = 19 · rows in the table = 13** · **14 canonical ids** (`S1`–`S7` + `FD-1..FD-7`) ·
**7 defined** (`S1`–`S7`) · **7 emittable** (`S1`–`S7`)** — the FD family stands as **one row** for seven
names. The five front-door-relayed rows are **ALIASED onto existing canonical ids** — they add
rows to the table but **no ids** to the closed set. The **FD-1..FD-7 family carries NO in-tree definition**
⇒ it is **NOT emittable** today, and it is one of the two genuinely open items in §2.

**The registry row schema — reconciliation (AMD-12).** The commission's 11-field shape and P1's computed
18-column shape (§2.1) overlap but are not equal. The commission's fields that P1 did **not** carry are
exactly the multi-switch semantics the multi-switch rule needs. **AMD-12 adds seven named columns** to P1's
schema and separates the two read-method ids — **landed**: P1 §2.1 now lists the seven columns in a table
and states the declaration/read-site split once (`phase1-plan.md:65-69`).

**The multi-switch rule, priced and ordered** — see D3: the learning engine's activation is a **four-conjunct
ladder** (per-job kill switch → engine-enabled → shadow off → executor attached) and **no single switch
enables it**; the price is the sum, in that order.

**The two honest gaps stand, and are stated rather than filled.**
- **`self-audit-02` / `self-audit-03`** — five `pok_query` attempts returned `self-audit-01`,
  `staleness-01`, `admission-01` and two unrelated rows; **no body is asserted** for 02/03. They are
  carried as unresolved and must not be reconstructed by inference.
- **The six first-tick values** — resolved here (AMD-9).

**The drift taxonomy's four forms, applied to THIS document.** (1) unowned artifacts · (2) split artifacts ·
(3) wrong subject · (4) **DESTROYED CONTENT** — a rewrite deletes a body while every cross-reference
survives, which is invisible to cross-reference checks. The self-check applied before finishing: this
document **adds** to the plan set (the AMD pattern — planner documents are **not** rewritten), so no plan
body is deleted; every plan anchor, decision id, gate id and section reference cited above was re-verified
to exist in the plan documents; and the four decisions this stage **reverses** (D3.2, D5.6, D5.7, F.1) are
recorded as reversals with their replacement text, not as edits — so the old bodies remain
cross-referenced and auditable. **The reconstruction applied the same check to this document itself**: a block
replacement with a bad end marker consumed §3–§5; the loss was detected by line count, and the sections
were reconstructed with every accumulated edit applied and every pointer re-derived by content.
**The reconstruction was independently verified** (re-audit, turn 3); and **the §5.1 landing table's integrity
is a GATE, not a prose claim** — gate **G5.28**, task **T5.16** — the script **T5.16 writes** (`scripts/audit/plan_pointer_check.py`; **absent at HEAD**, a deliverable).
**Method:** extract every `(file, line, quote)` triple from the table; assert the cited line contains the quote;
**re-run on every change**. **The count is the script's output, not this document's** — at the round-2g commit — the pointer re-pin after P9/P9b finished — the script reports **41 of 41 holding** (38 long-quoted + 3 short-quoted triples; bare `file.md:NN` citations are not pointers). *(The earlier prose form — "41 pointers all
hold" — was the second regression of this kind: two pointers went blank when `decisions.md` shifted, and prose
could not see it. A prose claim about pointers is exactly the shape this program reports on.)*
§3's drift taxonomy carries all four forms with no gap; **13 of 14 sampled cross-references resolve**; **no
orphaned headings and no dangling "as above"**; and the reconstruction-loss probe (ten pre-fix sentences held
from turn 2) found **7 verbatim, 2 altered with meaning preserved and disclosed inline, 1 split — no silent
meaning change**. **No pristine copy of the lost sections existed, so that verification is evidence, not
proof.**

---

## 4. Consolidated Findings Register

Severity ordered; the highest-severity + most specific variant of each concern is kept.

| # | Sev | Finding | Evidence | Fix |
|---|---|---|---|---|
| 1 | 🔴 | The plan's "four invoke sites" understated the LLM-call surface — and **this document's round-1 "eight" was also wrong**: it carried `dispatch_no_tools` (no site — `llm_standard` is always tool-bound, `graph.py:9591`) and `summarizer_snapshot` (shares `summarizer_compaction`'s emission point). **The code-grounded recount: v1 = 11 sites in scope, one label per site; §3.1's census is canonical — **30 emission points, v1 = 11, excluded = 19** — and the 19 excluded sites are the named v2 extension list, so the rollup is a LOWER BOUND** | `phase3-plan.md` §3.1 (the canonical label→anchor→tools→reader table); `graph.py:9842/:9900/:10311/:10340/:3285/:2081/:12544/:12670`; `compaction.py:4677`; `symptom_repair_engine.py:799`; `skill_search_service.py:1574` | AMD-5 |
| 2 | 🔴 | The plan's implied sink shape (in-process accumulator flushed by the engine tick) **dies pre-flip** — the rollup job is `SKIPPED_SHADOW` while dormant ⇒ the buffer fills and drops silently for weeks | execution.py:440; D2.14 (zero real registrations) | AMD-5 |
| 3 | 🔴 | The plan's consumer wait (D5.6-a) blocks the engine's **sequential** tick for the whole wait and stops the stall watchdog's liveness stamp; the extend-wedge stamps `dead=1` at 2× `max_runtime_s` | execution.py:196-198, :229-260; watchdog.py:137-147 | AMD-6 |
| 4 | 🔴 | The plan's rejection of option (b) attacks a strawman (polling a status vs reading a recorded set-once timestamp); `task.completed_at` exists and is written by a **status-guarded terminal transition** (effectively-once, restart-durable); ⛔ `:3466` is the MESSAGE_QUEUE's `COALESCE`, not this column | task/models.py:275; task/repository.py:4771-4772 | AMD-6 |
| 5 | 🔴 | The dead-lettered consumer is not covered by the skip-if-RUNNING guard, and a stuck `PROCESSING` background job after a restart wedges the `system_background_queue` head | D5.7; job_queue/models.py:195, :224-236 | AMD-6 |
| 6 | 🔴 | `shadow = shadow_active or executor is None` ⇒ an attached-but-shadowed executor and a **never-attached** executor stamp the **same** `SKIPPED_SHADOW`; the counting spy therefore proves registration and inertness but **not attachment** | execution.py:440; P5 §16.4 / G5.18 | AMD-3 |
| 7 | 🔴 | The two-section artifact merge contradicts the plan's own observable (T5.12 shows no file/baseline change after merge) and would trip the `workflow.md == 0 'plane'` whole-file pin — **even inside a verbatim quote** | phase5-plan.md T5.12, §11.5; test_ari_pm_terminology_pins.py | AMD-8 |
| 8 | 🔴 | The **five front-door-relayed** emission names (reason-code-collapse · wrong-subject · proxy-for-state · turn-end≠dead · render-time-silent-drop) have no home in the plan's closed set, while the plan's S7 and FD-1..7 are absent from the relayed list; the emitter REFUSES an unregistered label, so five real shapes would be refused and three real labels would be missing | `_commission-brief.md:170-173` (the commission carries S1–S6 + FD-1..7 only); D2.2/D2.3; phase2-plan.md T2.2 | AMD-11 |
| 9 | 🟡 | The commission's "coverage floor ⇒ every incident UNKNOWN" guard has **no counterpart** in the twelve plan documents — the plan's UNKNOWN rule is evidence-based, not threshold-based; the floor must be authored as a NEW decision | plan grep (12 docs); phase2-plan.md T2.5/G2.5; D2.5 | AMD-4c |
| 10 | 🟡 | The receipt ledger has **no retention posture of its own** — no prune/TTL/delete for `pok_write_gate_ledger` anywhere in `daemon/` (grep-verified) — and no index covers `instance_id` ⇒ the hourly receipt read is a growing scan. **AMD-4b bounds the READ, not the GROWTH** | `daemon/repositories/pok/models.py:511-515` (the index list) + the partial unique `uq_pok_ledger_gate_chain` (`:534`); no-prune grep over `daemon/` | AMD-4b |
| 11 | 🟡 | G4.3's join key names `injected_at`, which **does not exist** — the column is `created_at` | repositories/pok/models.py (24 cols, AST) | AMD-4d |
| 12 | 🟡 | `(source_kind, source_id)` is uuid-stable for three kinds and **name-fragile** for three; `CONTINUITY_JOBS` is name-derived on **both** sides ⇒ a rename without an `estate.py` edit double-counts one surface as two | source/models.py:81; dispatch_intent.py:126; engine/models.py:133-141; estate.py:68-158 | AMD-7 |
| 13 | 🟡 | The census-state truth table needs **two** UNKNOWN cells; naming the (legacy-off, spec-on) cell "stopped" would violate D1.15's definition of stopped | D1.15; P1 census decisions | AMD-7 |
| 14 | 🟡 | An M1 table whose prune rides a learning-engine job grows unbounded through the dormancy gap (a `SKIPPED_SHADOW` job never prunes) | D2.14; execution.py:440 | AMD-5 |
| 15 | 🟡 | The metrics door's only v1 consumer for the engine's signals would be a dashboard that does not exist; the AM-2 silent-omission surface and the lane-`31e4523e` naming collision are pure cost | decision_overlay shape; checkpoint_metrics.py:1683-1695; P3 §8.1 | AMD-1 |
| 16 | 🟡 | G3.2 as an end-to-end p99 against the real proxy is dominated by upstream variance — dishonest by construction; it must be an in-process A/B plus a mock-lane regression | tests/benchmarks/measure_tokens.py (exists) | AMD-5 |
| 17 | 🟡 | At the hourly cadence, keep-last-30 retains ≈ **30 hours**, and the artifact **is** the front door's only read payload (D5.10) ⇒ the retention must exceed the 12 h consumer backoff plus a human read window | D5.25; D5.10; P5 §16.1 (hourly) | AMD-9 (F.2) |
| 18 | 🟡 | D5.7's stated mechanism is wrong: a cancelled engine run leaves **NO row** — the one write path never writes a NULL `finished_at`; the consequence stands, via row-absence | state.py:141-159; engine.py:147-168; models.py:378-380 | AMD-6 |
| 19 | 🟡 | The FD-1..7 census-label definitions are **undefined in every in-tree document** (a routed research task) ⇒ **7 of the 14 canonical ids have no definition** (the FD family), and the emitter's closed-set assertion can be built while the FD half is empty | decisions.md Part D, D.2; phase2-plan.md G2.3 | AMD-11 |
| 20 | 🟢 | A kill-switch **restore is INTERVAL-bound** ⇒ up to one hourly interval passes between the ceremony and the first execution; the ceremony must say so | execution.py:300-306 (restore semantics) | AMD-3 |
| 21 | 🟢 | The M1 one-table shape needs a `site` closed vocabulary (11 labels), a dual usage reader, an `usage_missing` flag, and `instance_id IS NULL` rows **recorded** (a skipped row corrupts the global total) | D3.2; skill_search_service.py:1574; compaction.py:4677 | AMD-5 |
| 22 | 🟢 | Anchor drifts to re-stamp at implementation: `checkpoint_metrics.py` is at `daemon/` (not `daemon/services/`); the "AM-17/AM-18" text is at `metrics.py:213`; `vocab.py` is at `metrics_query/wiring/vocab.py`; the shadow gate is at `execution.py:440` (the plan set cites `:436-452` correctly); `engine/metrics.py:5`'s "P6 owns the family ceremony" contradicts D2.14 (P3 owns the +1) | worker re-greps; D2.14 | AMD-10 |
| 23 | 🟢 | The plan-overview's "for all eight" is a slip about the **instance** count; there are **seven subtypes** and **eight instances** | plan-overview §P1 | AMD-10 |

---

## 5. Plan Amendments (ADDENDUM PATTERN — planner documents are NOT rewritten)

> **Must-carry (block reviewer sign-off): AMD-1..AMD-9, **AMD-11** and **AMD-14** · Should-carry: AMD-10,
> AMD-12 · Routed: AMD-13.** *AMD-11 was reclassified from should-carry to must-carry by the planner at
> round 2 (CG-5); this document's classification follows the bodies, not its own round-1 list.*

### 5.1 The landing table — where each amendment lands (added in amendment round 1; refreshed round 2c)

> **NAMESPACE (read before the table).** `AMD-1`..`AMD-14` in **this** document are the **learning-engine**
> namespace and are the only amendment ids this program recognises. Two amendment ids in the planner's
> bodies belong to **another lane** and are cited here, qualified: `phase5-plan.md:901` cites
> **engine-arc AMD-7** (the `service_tag` UNIQUE hardening) and `phase5-plan.md:913` cites
> **engine-arc AMD-1(a)** (the "a spec carries no executable" rule). **Neither is superseded by this
> document's `AMD-7`** (the census dedup key) **or `AMD-1`** (no metrics family in v1). `AMD-14` was added
> in round 1; the numbering of AMD-1..AMD-13 is unchanged so every cross-reference stays valid.
>
> **This table is the address the planner's per-phase header lines point at.** Each planner phase header
> ("architecture-recommendation.md AMD-n applies to this phase; where this body and an amendment disagree,
> the amendment wins") resolves to exactly one row below. Every row names a **task id** and a **gate id**,
> and the superseded body text is cited by **file:line** so the planner can match it without guessing.
>
> **Pointer rule (round 2c — the plan set is FINAL and QUIESCENT).** ⛔ **THE QUOTED CONTENT IS THE
> DURABLE IDENTIFIER; THE LINE NUMBER IS RE-DERIVABLE BY CONTENT.** Every pointer below was **re-derived
> by finding its quoted text** in the final bodies and reading the line it lands on — never by trusting a
> previously recorded number — and every one was then asserted to **EXIST and HOLD THE QUOTED TEXT**. The
> quote stays in the row so the next reader can re-derive it. **This table's integrity is checked by a
> script, not by prose — gate `G5.28`, task `T5.16`, **the script T5.16 writes** (`scripts/audit/plan_pointer_check.py`, absent at HEAD): it extracts every
> `(file, line, quote)` triple, asserts the cited line contains the quote, and is re-run on every change.**
> The **STATUS** column is a column (not
> prose buried in a cell) so it can be asserted by script: **LANDED** = the body carries the amendment,
> proven by the quoted evidence phrase in that row; **PART** = the body carries part of it and the
> remainder is named; **OUTSTANDING** = the body still carries the pre-amendment design.
>
> **THE TWO EVIDENCE DOCUMENTS ARE EVIDENCE, NOT BODIES.** `consolidation-map.md` and
> `dark-switch-registry.md` carry **no `**Amendments:**` header** — by the planner's ruling an amendment
> **never silently overrides a MEASURED row there**; a conflict is a **defect to surface**, not a
> precedence to apply. They are unchanged since round 1 and are cited here as evidence only.

| AMD | lands in (phase · task · gate) | body text superseded (file:line) — the **quoted content** is the durable identifier | body edit required | STATUS |
|---|---|---|---|---|
| **AMD-1** | **P3** · T3.5 + T3.9 · G3.7 + G3.10 · **P2** · D2.14 + §8 · G2.12 | phase3-plan.md:80 — "THE TIER-3 DISCIPLINE APPLIES TO ANY FAMILY THE PROGRAM REGISTERS"; phase3-plan.md:159 — "Correct the stale engine-module comment"; phase3-plan.md:270 — "The stale engine-module comment is CORRECTED, not quoted"; phase2-plan.md:243 — "ZERO FAMILIES, ZERO FLIPS"; phase2-plan.md:244 — "the engine registers zero families (F-1)"; decisions.md:311 — "P5 registers ZERO metrics families" | **DONE** — the three facts now ride in the bodies: the ENGINE registers zero `ensemble_engine_*` families (F-1); AMD-1's own increment is ZERO; the baseline is 29/19 and the single +1 is P3's | **LANDED** — phase2-plan.md:243 carries "The census pin moves 29→30 / 19→20 **by P3 alone**" and :244 "the engine registers zero families (F-1)"; D3.9 carries the tier-3 discipline for ANY registered family |
| **AMD-2** | **P2** · T2.7 · G2.2 · **P5** · T5.7 · G5.9 | phase2-plan.md:201 — "AMD-2's THREE FACTS, LANDED"; plan-overview.md:142 — "TWO SUBJECTS, NOT ONE PREDICATE"; phase2-plan.md:201 — "an engine run row's recency is NOT an instance's liveness"; phase2-plan.md:201 — "NEVER a liveness source" | **DONE** — the posture line carries **TWO liveness SUBJECTS, not one predicate**: (1) ENGINE liveness reads `engine_runs` (freshness + outcome) via the shipped `GET /api/engine/jobs/{job_id}`; (2) INSTANCE/MISSION liveness reads the `instances` row's status + the mission's state — never a job row, never an idle stamp. A queue-state read MAY serve as a **SKIP GUARD**; it is NEVER a liveness source | **LANDED** — plan-overview.md:142 and phase2-plan.md:201 carry the load-bearing clause; the never-substituted rule is in the same row |
| **AMD-3** | **P5** · T5.13 + T5.14 · G5.18 + **G5.24** | phase5-plan.md:1143 — "AMD-3'S SECOND DORMANCY PROOF — THE IN-PROCESS SHADOW-OFF ATTACHMENT PROOF" | **DONE** — the counting spy is **paired** with the in-process shadow-off attachment proof, because `shadow = shadow_active or executor is None` makes an attached-but-shadowed executor and a never-attached executor stamp the same `SKIPPED_SHADOW` | **LANDED** — G5.24 states the pairing and the reason in full |
| **AMD-4** | **P4** · T4.1 + T4.8 · G4.3 + G4.11 + G4.12 + §6 Fence 7 · **P2** · D2.15 + T2.11 · G2.14 | phase4-plan.md:260 — "(instance_id, candidate_slug, created_at)" (the corrected join key — **G4.3's row**; the prior `:97` was **T4.9's pack-registration row**, which merely NAMES the tuple in its pack text — the containment-at-the-wrong-row defect iteration 002 caught); phase4-plan.md:136 — "zero propagated exceptions" (§6 Fence 7); phase2-plan.md:114 — "D2.15" (the coverage-floor decision); phase2-plan.md:328 — "G2.14" (the coverage-floor gate) | **DONE** — join key corrected to `(instance_id, candidate_slug, created_at)`; the `instance_id` index; the coverage floor **F = 0.90** as a decision + a gate + the `UNKNOWN-BY-COVERAGE` rendering; the containment as an **assertion** with its own gate | **LANDED** — phase4-plan.md:269 restates the four assertions; D2.15/G2.14 carry the floor; and the live register row (`decisions.md:527`) now carries the corrected posture — **no prune/TTL/delete anywhere in `daemon/`**, index list `pok/models.py:511-515` + the partial unique at `:534` — **R1 is CLOSED** |
| **AMD-5** | **P3** · T3.2 · G3.2 | decisions.md:254 — "The sink is written at the ELEVEN LLM-call sites"; decisions.md:255 — "DEDICATED DRAINER THREAD" | **DONE** — **11 call sites in scope of a 30-emission-point surface** (§3.1's census canonical — 17 `.invoke` + 10 raw-SDK chat + 3 embeddings; **19 excluded**, enumerated there as the v2 extension list; the rollup a LOWER BOUND); the dedicated drainer thread + `queue.Queue(maxsize=N)` + `put_nowait`; the engine-tick flush **deleted**; the drop labels closed; arming after the flip | **LANDED** — D3.2 names the eleven sites with one label each; D3.3 names the sink shape |
| **AMD-6** | **P5** · T5.4 · G5.6 · §14 item 1 (struck) | decisions.md:273 — "THE CLOCK IS A RECORDED SET-ONCE TIMESTAMP — NO WAIT"; phase5-plan.md:310 — "The consumer gate, four cases + restart"; phase5-plan.md:637 — "DISSOLVED by AMD-6" | **DONE** — the clock is the recorded set-once `MAX(task.completed_at)`; `engine_runs.finished_at` is the RECEIPT, never the clock; the engine tick is **never held**; `timeout_policy="cancel"`; `"extend"` is withdrawn | **LANDED** — G5.6's tail reads "**no engine run row exists to leave un-terminated**" and asserts the dead-letter fail-open branch; §14 item 1 is struck through. **R2 is CLOSED** (§5.2) |
| **AMD-7** | **P1** · T1.8 + T1.9 · AC7 + AC8 | phase1-plan.md:253 — "THE CENSUS KEY's PER-KIND `source_id` SEMANTICS ARE PINNED"; phase1-plan.md:254 — "A DANGLING-ALIAS ROW IS PART OF THE REGISTRY's SELF-AUDIT"; phase1-plan.md:255 — "THE CENSUS-STATE TRUTH TABLE HAS TWO UNKNOWN CELLS" | **DONE** — the three riders, one decision each | **LANDED** — D1.19/D1.20/D1.21 each carry one rider |
| **AMD-8** | **P5** · T5.12 (unchanged) + **§11.6** (new) · G5.10 | phase5-plan.md:444 — "THE NEST-MANAGEMENT CEREMONY — HANDOFF (scoped OUTSIDE T5.12)"; phase5-plan.md:470 — "PROVENANCE CORRECTION" | **DONE** — the two-section merge is a separate human-lane ceremony **scoped outside T5.12**, with the ordering, the distinct header, the pin-before-merge rule and the corrected provenance statement | **LANDED** — §11.6 carries the scope; the provenance correction carries the corrected evidence (4 hits, all the provenance rule) |
| **AMD-9** | **P5** · §16.3 + T5.1 · G5.19 + G5.1 · **D5.16** (the render element) | phase5-plan.md:985 — "THE SIX NUMBERS (AMD-9 — authored at the architecture stage and landed here)"; phase5-plan.md:1138 — "the three windows are PAIRWISE DISJOINT"; decisions.md:240 — "N = 168"; **`D5.16`** (`phase5-plan.md:114`) — "the posture line **RENDERS** the engine's own state" under its `ENSEMBLE_LEARNING_ENGINE_ENABLED` label, with "a gate leg (T5.7's render + G5.9) asserts the line carries the label AND the engine's state" | **DONE — all 3 elements:** the six values (210/45 · 480/60 · 900/120) with the pairwise-disjoint windows; retention **N = 168** in TIME; the boot-posture render change — the posture line renders the engine's own state under its **`ENSEMBLE_LEARNING_ENGINE_ENABLED`** label, not a generic "enabled" and not inside the "USE_ENGINE family", **carried by `D5.16` with its gate leg T5.7's render + G5.9** | **LANDED** — all three elements (the six numbers, N = 168, the render element) |
| **AMD-10** | **P3** · T3.9 · **G3.10** (the engine-module comment) · **P1** · D1.18 (the count phrasing) · plan-overview | phase3-plan.md:159 — "Correct the stale engine-module comment — `daemon/services/engine/metrics.py:5-6`"; phase3-plan.md:270 — "The stale engine-module comment is CORRECTED, not quoted"; phase1-plan.md:252 — "EIGHT INSTANCES ACROSS SEVEN SUBTYPES"; plan-overview.md:72 — "EIGHT INSTANCES ACROSS SEVEN SUBTYPES" | **DONE — THE LANDING SITE MOVED.** The comment half is **P3** (T3.9 + G3.10), not P1: the comment lives in the engine module and **P3 owns the single +1**; **phase1's T1.13/AC10 are POINTERS to it** ("no phase owns it twice"). The seven-subtypes/eight-instances half landed as **P1 D1.18** + the overview line; the seed's "eight instances map onto six subtypes, S-UNSHIPPED empty" is a **DIFFERENT TAXONOMY over the same eight instances** — both numbers stand | **LANDED** — G3.10 asserts the comment is CORRECTED, not quoted, and names P3 as the owner of the single +1; D1.18 and the overview carry the both-numbers form |
| **AMD-11** | **P2** · T2.2 + T2.11 · G2.3 · §4.0b · D2.16 | phase2-plan.md:115 — "ONE RECONCILIATION TABLE"; phase2-plan.md:115 — "names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable"; decisions.md:534 — "RECLASSIFIED from should-carry to MUST-CARRY"; decisions.md:550 — "FRONT-DOOR-RELAYED" | **DONE** — one reconciliation table is the authoritative closed set; the count is derived from it (**names enumerated = 19 · rows = 13 · 14 canonical ids · 7 defined · 7 emittable**); the five front-door-relayed names are **aliased onto existing ids**; the FD family carries **no in-tree definition** ⇒ **NOT emittable** | **LANDED** — the reconciliation table carries the reconciled shape; the reclassification carries must-carry; the attribution carries front-door-relayed |
| **AMD-12** | **P1** · T1.1 · AC1 | phase1-plan.md:69 — "PLUS the seven named columns below (AMD-12)" | **DONE** — the seven named columns, with the declaration/read-site split stated once (one `read_method_id` cannot serve both sides) | **LANDED** — the columns are listed as a table in §2.1 with the split |
| **AMD-13** | **P4** · T4.7 · G4.10 · **`decisions.md` Part D** | decisions.md:343 — "Part D — Routed follow-ups"; decisions.md:356 — "The FD-1..7 census-label definitions — a RESEARCH TASK" | **PARTIAL BY DESIGN** — the routed items are recorded with owners; **one of them is still OPEN** (the FD-1..FD-7 definitions) | **PART** — the FD research task is open; the other routed items have named owners |
| **AMD-14** | **P3** · §8.1 (the rider) + T3.5 · **G3.7** · **`decisions.md` Part G G-1** | phase3-plan.md:240 — "The same-change rule binds this phase (decisions.md Part G G-1)"; decisions.md:686 — "WHOEVER LANDS AN EMITTER OWNS ITS `allowed_values` ROWS" | **DONE** — the same-change rule, bound into the phase that registers the family: the declaration and the emitter land in the SAME change, or neither lands | **LANDED** — decisions.md:686 is a DECISION row in Part G; phase3-plan.md:240 binds it to P3 |

**AMD-1 — No engine-signals family in v1; the deferred PULL-family contract is fixed (fixes 🟡-15).**
D1 is ruled (1), with **three facts that must appear wherever this increment is discussed**:

**(i) THE ENGINE SUBSYSTEM REGISTERS ZERO `ensemble_engine_*` FAMILIES** — F-1, stated in the engine's own
projection module (`daemon/services/engine/metrics.py:4-5`: "This is NOT a metrics family — no
`ensemble_engine_*` family is registered here (F-1)").
**(ii) AMD-1's OWN CENSUS INCREMENT IS ZERO** — this decision registers nothing and moves no pin.
**(iii) THE BASELINE IS 29 / 19 AND THE PROGRAM'S SINGLE +1 BELONGS TO P3 ALONE** (D2.14) — P3's M1
family; `phase2-plan.md:243` already says "The census pin moves 29→30 / 19→20 **by P3 alone**".

The deferred contract is recorded so the trigger does not reopen the design: when a consumer appears, the family
is **ONE** `learning_engine` with the five signals as series; kind-naming (counters `_total`; gauges
`_count`/`_depth`/`_seconds`/`_state`; **a gauge must never carry `_total`** — the house has no
kind-vs-suffix linter, so the convention is carried by the plan); every emittable label value declared in
`allowed_values` (tier-3 render **silently omits** a failing series, `checkpoint_metrics.py:1683-1695`, and an
omitted series surfaces nowhere); a completeness pin comparing the `allowed_values` cross-product against
served lines; an alert on `ensemble_metrics_invalid_label_total`; and a **band** choice. Never five
families; never a PUSH sink.

**AMD-2 — The liveness floor.** *(No 🟡-n row: this is a design refinement, not a defect fix — 🟡-15 is AMD-1's, and no §4 row points here.)*
`limits.metrics_enabled` stays **OFF**. Liveness is served from the engine's own substrate and read through
the **existing** `GET /api/engine/jobs/{job_id}` (`routers/engine.py:270-329`, mounted `api.py:7333-7335`),
rendered by the posture line (`own_posture · door_state · source_per_signal`). **No dedicated liveness
route**; if one is ever justified it mounts **inside** the existing `/api/engine` router with the same scope
guard, never as a new top-level surface.

**AMD-3 — Dormancy accepted, and acceptance becomes TWO proofs (fixes 🔴-6, 🟢-20).**
(a) is adopted. G5.18's counting spy is **confirmed** for the dormant posture and **paired with an in-process
shadow-off attachment proof** (EngineService against a throwaway DB repo, `shadow_mode=False`, the
learning-engine kill key ON, N due ticks, the spy observes invocations and artifacts land) — because
`shadow = shadow_active or executor is None` makes the dormant evidence unable to distinguish "attached but
shadowed" from "never attached". The frozen-binary staged boot is retained with its fences (explicit
`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0`; per-variable `POSTGRES_*` scrub; mktemp `FAKE_HOME` + escape
guard; `data_dir` at scratch; no ambient-env print; stub the one proxy LLM call) and the flip happens **only
inside that boot** — a live flip affects all engine jobs. The ceremony must also state that a restore is
**interval-bound** (≤ one hourly interval to the first execution). The activation ladder is published: per-job
kill switch → engine-enabled → shadow off → executor attached — **no single switch enables it**.

**AMD-4 — The receipt route (fixes 🟡-9, 🟡-10, 🟡-11).**
(a) is ruled: `ALTER pok_write_gate_ledger ADD instance_id TEXT NULL`, populated at the two seams
(`pok_context.py:207`, `pok_ari_seam.py:188`) — zero new rows, zero new commits — coordinated with lane
`edc5eca8` **before** the ALTER, with the receipt read published only after its verdict. Riders:
**(4a)** add `instance_id` to the PG mirror leg (`_ensure_postgres_columns`; precedent `20261107_110003`);
**(4b)** add an index covering `instance_id` — the POK ledger has **no retention posture of its own**
(no prune/TTL/delete anywhere in `daemon/`; the real index list is
`daemon/repositories/pok/models.py:511-515` + the partial unique at `:534`), so the hourly read is a
growing scan and the plan's "no index" posture must cite the retention; the index bounds the **read**, not
the **growth**;
**(4c) AUTHOR the coverage floor as a new decision** — coverage = (rows with a non-null `instance_id`) ÷
(**that carrier's** rows in the window, keyed by `source`), published as a 4-tuple
`(value, method, coverage, timestamp)`, with the CANNOT-DERIVE branch (not separable by `source` ⇒ UNKNOWN ⇒
every incident UNKNOWN, never a negative); **F = 0.90**; below F the per-incident INJECTED stage renders
`UNKNOWN-BY-COVERAGE(value, floor, method)` for every incident in that carrier/window, never "not injected";
aggregate counts stay valid 4-tuples. **CORRECTED 2026-12-05 to follow the body (`phase4-plan.md` D4.14 /
G4.11): the prior global-window denominator was the S5 wrong-denominator shape; the body is authoritative
for the decision's content.**
**(4d)** rename G4.3's join key to the real column `(instance_id, candidate_slug, created_at)`.
**(4e) THE CONTAINMENT IS AN ASSERTION, NOT PROSE.** The planner lands **G4.12**: *a forced
ledger-append failure yields — the POK block still renders, the query result still returns, exactly one
counted drop, zero propagated exceptions.* The prose already holds (`pok_injection.py:690-706` +
`pok_ari_seam.py:111-117`); the gate makes it **testable** and stops it regressing into a block.
**Containment is confirmed sufficient** — pass the value in; no derivation inside `_record`; no second
wrapper. **No `event_id` pre-provisioning** (a column with no producer is the S-UNPERSISTED shape inverted).
The migration path to the two-table spec is named: (b) JOINS the ledger for POK's INJECTED leg; no dual-write,
no backfill; pre-ALTER rows are `UNKNOWN-BEFORE`.

**AMD-5 — M1 hot-path safety (fixes 🔴-1, 🔴-2, 🟡-14, 🟡-16, 🟢-21).**
The sink is a **dedicated drainer thread + `queue.Queue(maxsize=N)` + `put_nowait`**, never awaiting, never
raising; the flush is a micro-batch (≤ 5 s or ≤ 500 rows) off the hot path. The engine-tick flush is
rejected (the rollup job is `SKIPPED_SHADOW` while dormant). The sink is **armed by a per-boot boolean**
(`ENSEMBLE_LEARNING_ENGINE_ENABLED` + engine enabled): disarmed ⇒ one branch and return, so **v1 ships with
zero new live write paths**. The failure policy is **DROP-and-COUNT** with the closed label set
`{buffer_full, db_error, drainer_dead}`; a flush DB error gets one bounded re-enqueue, then drop-count; a dead
drainer loses at most `maxsize` rows plus one in-flight micro-batch (the bound is **disclosed**, not
eliminated) and is lazily resurrected. **Coverage: 11 sites in scope of a 30-emission-point surface** (§3.1 canonical — 17 LangChain `.invoke` + 10 raw-SDK chat + 3 embeddings; **19 excluded**) — `graph.py` × 8
(`:9842`, `:9900`, `:10311`, `:10340`, `:3285`, `:2081`, `:12544`, `:12670`) plus `compaction.py:4677`,
`symptom_repair_engine.py:799` and `skill_search_service.py:1574`, with a **dual usage reader**
(`usage_metadata` **or** raw `.usage`) and a **closed `site` vocabulary** of eleven labels; **the 19 excluded sites are
the named v2 extension list, so the rollup is a LOWER BOUND**. The one table carries `instance_id`
**nullable** (NULL rows are **recorded**, never skipped — a skipped row corrupts the global total while the
CTE excludes NULLs), nullable token columns and an `usage_missing` flag. The rollup stays a recursive CTE over
`instances.parent_id`. **The prune is owned by an always-on daemon maintenance surface**, never by a
learning-engine job. G3.2 is re-specified as an in-process A/B (segment timing, p50/p99/max) plus a
mock-lane regression — never an end-to-end p99 against the real proxy.

**AMD-6 — The consumer's clock (fixes 🔴-3, 🔴-4, 🔴-5, 🟡-18).**
D5.6 is **reversed**: the engine does **not** wait for the ari. The 12 h clock reads the **recorded**
terminal timestamp — `MAX(task.completed_at)` over the prior consumer ari's task rows (`task/models.py:275`;
written by a **status-guarded terminal transition** at `task/repository.py:4771-4772` — effectively-once, and ⛔ **not** the `COALESCE` at `:3466`, which is the MESSAGE_QUEUE's column) — never a polled status and never
`engine_runs.finished_at` (which stays the receipt). The plan's rejection of (b) is corrected: it objects to
polling a status, which is not what (b) does. The gate's case (i) predicate is **widened** to "the consumer
instance is RUNNING **or** the consumer job is in a non-terminal queue state"; the dead-letter case (no
completion, no running consumer) **fails OPEN to delivery** with a counted event — never "never terminated",
never a permanently throttled consumer. D5.7's mechanism is corrected (a cancelled run leaves **no row**;
the column is nullable but the one write path never writes NULL). F.1 dissolves: no wait ⇒ no
`extend_ceiling_seconds`, and the consumer's `max_runtime_s` becomes the gate-evaluation budget with
`timeout_policy="cancel"` (`"extend"` withdrawn).

**AMD-7 — The census key (fixes 🟡-12, 🟡-13).**
`(source_kind, source_id)` + `CONTINUITY_JOBS` is **confirmed**, with three riders: (i) **pin the per-kind
`source_id` semantics** (a uuid wherever a uuid exists — schedule, job-queue fire, board output; a
convention-frozen name plus the migration-note discipline for engine_job; the qualified module path for
daemon_loop; the view name for db_view); (ii) add a **dangling-alias row** to the registry's self-audit
(D1.12) — a rename without an `estate.py` edit must surface as a self-audit finding, not a silent split;
(iii) adopt the census-state truth table with **two UNKNOWN cells** — (legacy off, spec registered) and
(spec registered, engine flag unreadable) — and never label the first "stopped".

**AMD-8 — The ari artifact (fixes 🔴-7).**
One artifact (`agents/ari/workflow.md`), two sections, **as a separate human-lane ceremony scoped OUTSIDE
T5.12** (whose observable shows no file and no baseline change after merge). The sequence is: DB draft → human
approval → the human/system side updates the file → **one** seal-pin move → **one** baseline regen. The
`workflow.md` traps are binding: **do not** adopt the `## Reporting Anomalies` header (it would make the file
a duty file subject to the block-sha / last-section / cardinal tests); use a distinct header; place the new
section before any tail-sensitive content. The **terminology pin is checked BEFORE the merge**: `workflow.md`
== 0, `rule.md` == exactly 1, `soul.md` == 0, whole-file and mutation-proven — if the verbatim grant needs the
token "Plane", **the pin is amended first**; the text is never reworded to satisfy a test and a RED suite is
never accepted as a review note. No agent writes the artifact (POK row `learning-engine-03`).

**AMD-9 — The six first-tick values, the retention, and the kill-switch phrasing (fixes 🟡-17, F.1/F.2/F.4).**
The six numbers are **210/45** (`learning-engine-report`), **480/60** (`learning-engine-cost-rollup`),
**900/120** (`learning-engine-consumer`) — all offsets > the 120 s boot SLO, the three
`[offset, offset+jitter)` windows **pairwise disjoint** (so the projected offsets are distinct for **every**
boot seed and G5.19 is structural, not probabilistic), each window clear of the husk band and the estate's
300 s club, and the order **report → rollup → consumer** so the consumer's first tick has a pending batch and
the token facts. The artifact retention is **N = 168** (≈ 7 days at the hourly cadence — N=30 is ≈ 30 hours,
which does not cover a human read of the front door's only payload), stated in **time**, with a per-artifact
size budget; the artifact is still not the ledger. The boot posture line must render
`ENSEMBLE_LEARNING_ENGINE_ENABLED` under **its own** label rather than inside the "USE_ENGINE family" — a
one-line render change in this lane's own boot block, not a shared-surface change. **STATUS: LANDED (round 2i).** `D5.16` now carries the contract (`phase5-plan.md:114`): *"the posture line
**RENDERS** the engine's own state"* under its `ENSEMBLE_LEARNING_ENGINE_ENABLED` label, and *"a gate leg
(T5.7's render + G5.9) asserts the line carries the label AND the engine's state."* All three elements of
AMD-9 are landed; the render change is compatible with dormancy (it changes what the line *says*, not whether
anything executes).

**AMD-10 — Anchor and count hygiene (should-carry; fixes 🟢-22, 🟢-23).**
Re-stamp at implementation: `daemon/checkpoint_metrics.py` (not `daemon/services/`); the "AM-17/AM-18" text at
`metrics.py:213`; `metrics_query/wiring/vocab.py`; the shadow gate at `execution.py:440`; and drop the
"for all eight" phrasing in favour of **seven subtypes / eight instances** — **REMEDIATED** at
`plan-overview.md:72` (**"EIGHT INSTANCES ACROSS SEVEN SUBTYPES"**), verified by content (`:72` holds the
quote). Fix the stale
`daemon/services/engine/metrics.py:5` comment ("P6 owns the family ceremony" ⇒ P3 owns the single +1,
per D2.14). String-pin, do not line-pin.

**AMD-11 — The emission vocabulary and the FD definitions (MUST-CARRY — reclassified at round 2; fixes
🔴-8, 🟡-19).**
**LANDED.** One reconciliation table (`phase2-plan.md` D2.16 + §4.0b) is the authoritative closed set, and
the count is **derived from it**: **names enumerated = 19 · rows in the table = 13** · **14 canonical ids**
(`S1`–`S7` + `FD-1..FD-7`) · **7 defined** (`S1`–`S7`) · **7 emittable** (`S1`–`S7`) — the FD family stands
as **one row** for seven names. The **commission** carries **S1–S6 + FD-1..7** (13 names,
`_commission-brief.md:170-173`); the **plan** adds **S7** (D-CM-1); the five further names
(**reason-code-collapse · wrong-subject · proxy-for-state · turn-end≠dead · render-time-silent-drop**) are
**FRONT-DOOR-RELAYED** — never commission-carried — and are **ALIASED onto existing canonical ids**, so
they add rows to the table but no ids to the set. The **FD-1..FD-7 definitions** remain a routed research
task: seven canonical ids with **no in-tree definition** ⇒ **not emittable**; the emitter's closed-set
assertion can be built while the FD half is empty — which is why the FD family is one of the two genuinely
open items in §2.

**AMD-12 — The registry row schema gains the multi-switch columns (should-carry).**
P1's computed schema (§2.1) gains seven named columns so it can carry the commission's shape and the
multi-switch rule: `declared_value` · `declared_read_method_id` (the declaration side and the read-site side
are **two** methods, not one) · `agreement` (declared vs behaved — agree / disagree / unreadable, making
"the declared value is not evidence of behaviour" machine-readable) · `zero_semantics` (what a zero means for
this row) · `switch_set` (the switches guarding the mechanism) · `enabling_sequence` (the ordered steps) ·
`enabling_actor` (who performs each step). `subtype` ≡ `provisional_subtype`; `fix_class` ✓;
`behaved_observation` ≡ `effective_value`; `behaviour_method` ≡ `read_method_id`.

**AMD-13 — ROUTED (out of this program).**
(a) The **FD-1..7 definitions** remain P2's research task, now with a deadline relative to the emitter
(AMD-11). (b) The **POK tool surface must pass the instance id** for the QUERY leg (D4.5's named follow-on).
(c) The **`engine_jobs.id` uuid flip** for the census key, triggered by the first in-tree rename without an
`estate.py` edit. (d) The **per-job shadow override**, if the engine-arc lane lands one — adopt, never fork.
(e) The **`pok_feedback`-class instrumentation** that would make USED computable for POK — a separate
commission, since `D=0-BY-PROOF` is a structural limit, not a to-do.

**AMD-14 — THE SAME-CHANGE RULE for `allowed_values` (must-carry; added in amendment round 1; fixes
CG-10).**
**Whoever lands an emitter owns its `allowed_values` rows.** **Owner:** the phase that lands the emitter
(P3 for `learning_engine_cost`; any later phase for its own family). **Blocking condition:** lane
`31e4523e`'s naming contract is **live and blocking on P3** — §8.1 fixes the *shape* (prefix, cluster
assignment, label-vocabulary shape) while the family id and metric names stay negotiable. **AMD-1 does not
dissolve it:** AMD-1 re-scopes the tier-3 discipline to **any** family the program registers — declare
`label_keys` + `allowed_values` + a **completeness pin** (the `allowed_values` cross-product against the
served lines) + the `ensemble_metrics_invalid_label_total` alert + **kind-naming** (counters `_total`;
gauges `_count`/`_depth`/`_seconds`/`_state`; **a gauge must NEVER carry `_total`**) — with a **band**
chosen for `learning_engine_cost`. **Resolution action:** P3's T3.5 declares the rows in the **same
change** that lands the emitter; a family whose `allowed_values` are owned by another lane **waits** for
that lane's shape; and a later family **may not add a label value the emitter's owner did not declare** —
the emitter's owner must extend the declaration in the same change that introduces the value. **Lane
`31e4523e` owns the vocabulary SHAPE; P3 owns the DECLARATION.**

### 5.2 Residuals in the FINAL bodies — surfaced, not edited

The plan set is quiescent, so these are **defects to surface**, not edits in progress. An amendment never
silently overrides a MEASURED row in the two evidence documents; the same rule is applied here to the
bodies' own register.

| # | Where | What it says | Why it is a residual |
|---|---|---|---|
| **R1** | **CLOSED** — verified by content — `decisions.md` Part E.4, the live **AMD-4** register row (`:525`) | **was:** the row cited `daemon/manager.py:1480` for "no pruning/TTL" — the **advisory nudge-commission** ledger's sentence, not the POK ledger's. **now:** the row reads *"the POK ledger has **no prune/TTL/delete anywhere in `daemon/`** (grep-verified) and its own index list (`daemon/repositories/pok/models.py:511-515`, plus the partial unique index at `:534`) carries **no index covering `instance_id`**"* — **verified by content**; `manager.py:1480` occurs in **zero** plan bodies | **No residual.** The conclusion (add the index; the read grows) and the evidence now agree |
| **R2** | **CLOSED** — verified by content — `decisions.md` Part F §F.1 | **was:** the Options paragraph prescribed `timeout_policy="extend"` and the closing paragraph said the consumer waits. **now:** both carry the amended set-once / receipt / `cancel` form — **verified by content**: the strings "D5.6 prescribes" and "the consumer waits" return **0 hits** in `decisions.md` | **No residual.** The amended D5.6 is the recorded set-once clock and `engine_runs.finished_at` is the **receipt, never the clock**. This document's §2 agrees with Part F and supersedes nothing |
| **R3** | **CLOSED** — verified by content — the CG-9 provenance correction, carried twice (`decisions.md:539` and `phase5-plan.md:473`) | **was:** both carriers cited `phase1-plan.md:25` and `plan-overview.md:29` — off by one. **now:** both cite **`phase1-plan.md:26`** and **`plan-overview.md:30`** — **verified by content** at both sites | **No residual.** The substance was never in dispute: 4 hits, all the provenance rule; no document carries the grant |
| **R4** | `consolidation-map.md` — the frozen census row **"Attach the engine jobs, dormant (P2)"** | the row records the **pre-amendment P2 assignment** of the attach and points at `P2 G2.1–G2.3` | **every amended body assigns the attach to P5** (`phase2-plan.md:81` — "P5 owns the attach"). The census is **frozen evidence**: an amendment never silently overrides a MEASURED row there, and the planner **surfaced** the conflict with a CAVEAT (`consolidation-map.md:341`: "the amended plan bodies assign the attach to P5; this row records the pre-amendment P2 assignment … the conflict is SURFACED here, never [silently overridden]"). **Surfaced, not overridden** — exactly the §5.1 rule for the two evidence documents |

### 5.3 RATIFICATION — the planner's id-census gate (**RULED AND LANDED** — G5.27 / T5.15)

**Ruled: ACCEPTED**, with **one addition** — and the addition **has landed**: the planner folded the declared
pairing list into **G5.27** (`phase5-plan.md:321`) and **T5.15** (`:178`, the
**the script T5.15 writes** (`scripts/audit/plan_set_id_census.py`, absent at HEAD) + its pack), and G5.27's own text cites this section as the ratification
(*"THE DECLARED PAIRING LIST (ratified — arch §5.3)"*). **Closed, not pending.**

**The gate as the planner built it.** The grammar is `D\d+\.\d+[a-z]?` · `D\.\d+[a-z]?` · `T\d+\.\d+` ·
`G\d+\.\d+` · `R\d+\.\d+` · `AC\d+` · `AMD-\d+`, plus the families the files actually use
(`E\d+\.\d+` · `C\d+` · `R\d+` · `E\d+`); **`P\d+` is a LABEL family** — classified and excluded from
exactly-once. **Exactly-once is PER TABLE**, because the body/ledger agreement design *sanctions* the same
decision id appearing in both a phase body and the ledger, and task ids legitimately appear in a task table
*and* an effort table. The three resolution classes (**heading / external / pointer**) are **printed, not
absorbed**.

**The one addition — a DECLARED PAIRING LIST.** Per-table exactly-once is a loophole as it stands: an
*unsanctioned* duplicate would pass, because the gate cannot tell a sanctioned body↔ledger pair from a
copy-paste error. So the gate must carry a **declared pairing list** — every id that **may** appear in more
than one table (the body↔ledger pairs, the task↔effort rows, the §15.3 pointer rows) — and assert:
**(i)** every multi-table id **is ON that list**; **(ii)** no id appears in **3 or more** tables. A
multi-table id that is *not* on the list is a **defect**, not a pass.

**Why this is the right shape.** It keeps the planner's insight (per-table, because duplication is
sanctioned by design) while making the sanction **explicit and enumerable** rather than implicit — the same
move this document made for the landing table: the quote is the durable identifier, the list is the
durable sanction.

**THE DISPOSITION AS LANDED (G5.27, decided 2026-12-03).** The list has three parts: **(a)** the
**body↔ledger pairs** — every D-id's phase §3 row + its `decisions.md` Part C row; **(b)** the
**task↔effort rows** — every T-id's §4 + §5 rows; **(c)** the **§15.3 pointer rows, DECLARED BY ID**:
`D5.3`, `D5.10`, `D5.11`, `D5.12`, `D5.17`, `D5.18`, `D5.19`, `D5.20`, `D5.21`, `D5.22`. **The ten are ON
the list**, with the stated reason — *a decision RESTATED BY POINTER in a later phase after relocation
(P5→P2)* — **the span is PER-ID, not uniform** (the planner is landing per-id expected counts in
G5.27/T5.15):
- **5 positions** for `D5.3`, `D5.10`, `D5.11`, `D5.12`, `D5.17`, `D5.18` — **four in the two phase bodies**
  (phase2 §3's decision row, phase2 §11.1's relocated-id register, phase5 §3's pointer row, phase5 §15.3's
  pointer register) **plus the `decisions.md` Part C ledger row**, sanctioned under clause (a);
- **4 positions** for `D5.19`–`D5.22` — **three in the two phase bodies** (they have **no phase2 §3 body row**:
  `phase2-plan.md:327`'s **G2.13** places **six as decision rows in §3 and four as an explicit §11.1 mapping**)
  **plus the `decisions.md` Part C ledger row**.

Every span is a **declared restatement, never a second body**. **The three assertions, as landed:**
**(i)** every multi-table id **is ON the list** — a multi-table id NOT on the list is a **DEFECT**, not a pass;
**(ii)** **no id appears as a row in 3+ tables EXCEPT the ten declared by id** — any OTHER id at 3+ is **RED**;
**(iii) each of the ten is ≤ its PER-ID EXPECTED COUNT** — **5** for the six (`D5.3`, `D5.10`–`D5.12`,
`D5.17`, `D5.18`), **4** for the four (`D5.19`–`D5.22`) — so **a sixth-position row for a five-id, or a
fifth-position row for a four-id, is RED**. Assertion (iii) closes the hole where the ten were exempt from any
upper bound. The gate is **RED** on any duplicate, any
fused row, and any id with no parseable row and no resolution; every resolution is classified
`heading` / `external` / `pointer` and **PRINTED, never silent**; and `P\d+` is a **LABEL family** —
classified `label`, excluded from exactly-once, the classification printed.

---

## 6. Risks (post-amendment)

- 🟡 **The ceremony is the long pole.** The feature's output arrives only after a user-owned flip; until
  then every acceptance claim rests on the two proofs of AMD-3. If the flip slips past a release cycle, the
  lane's evidence ages — mitigated by the in-process proof, which does not depend on the ceremony.
- 🟡 **The M1 sink is the only component whose failure is daemon-wide.** Every other piece of this program
  is inert until the flip; the sink's blast radius is the hottest path in the daemon. Mitigated by
  never-raises + `put_nowait` + arming-after-the-flip (AMD-5) — the residual is that the sink code is
  exercised in production only after the ceremony.
- 🟡 **Lane `edc5eca8` is on the same table P4 alters** — the ALTER must wait for its verdict; the
  coordination is named in P4 §8.1a and is a gate, not a note.
- 🟡 **The receipt join is only as good as its coverage.** Below the floor the report says so (AMD-4c), but
  a floor is a threshold, and thresholds invite the wrong-denominator shape (S5) if the denominator is not
  published beside it. The 4-tuple is mandatory wherever the floor is quoted.
- 🟡 **The ledger grows unbounded — and that is the POK ledger's OWN posture, not a borrowed one.** No
  prune/TTL/delete exists for `pok_write_gate_ledger` anywhere in `daemon/` (grep-verified), so ~2,844
  rows/day (probe finding, relayed) accumulate forever; the disk and scan cost is created by the program
  and owned by no phase. **AMD-4b's index bounds the READ, not the GROWTH**; the retention policy is a
  separate commission (routed).
- 🟢 **The registry's own accuracy is the report's first credibility claim.** If the census's two
  UNKNOWN cells are ever collapsed into "stopped" or "disabled", the accuracy statement becomes false — the
  exact shape the program exists to detect.
- 🟢 **Anchor drift is a process risk only** — string-pin, not line-pin (AMD-10).

---

## 7. Decisions Pending (Emperor / user — none block the reviewer)

**SCOPE — read this before the list.** The "**two genuinely open**" claim (§0, §2, §9) counts **open DESIGN
items only**: **(i) the concrete `max_runtime_s` value per spec; (ii) the `FD-1..FD-7` definitions.** Those
two are the only items between this document and a design-complete verdict. **The list below is NOT that
list** — it is the set of **non-design calls** (Emperor/operator timing or policy), each decided outside the
architecture. **Three non-design calls, zero of them design-open: the two counts do not contradict, because
they count different things — this sentence is the reconciliation.**

1. **The engine-arc flag flip (timing only — a non-design call).** The ceremony that makes any of this produce
   output. The ordering is published (per-job kill switch → engine-enabled → shadow off → executor attached)
   and the restore is interval-bound. The user's call on *when*; the lane's call is only that it is a
   **four-switch** act, not a one-switch act.
2. **The artifact retention 168 vs 30 (an operator call).** The default is 168 (≈ 7 days) on the reasoning in
   F.2; a disk budget that argues otherwise is an operator call.
3. **The terminology-pin amendment, if the verbatim grant needs the token "Plane" (a human-lane call).** A
   decision made **before** the merge, never after.

**RULED — no longer pending: the kill-switch-family render change (F.4 / D5.16).** `D5.16` now carries the
requirement (`phase5-plan.md:114` — the posture line **RENDERS** the engine's own state under its
`ENSEMBLE_LEARNING_ENGINE_ENABLED` label) and `plan-overview.md:391` says so; **AMD-9 is LANDED.** **The gate half is landed too** (the planner's P15/P16): G5.9 carries the label
assertion verbatim — *"the rendered block ALSO contains `ENSEMBLE_LEARNING_ENGINE_ENABLED` as the engine's own
label — not a generic 'enabled', not the 'USE_ENGINE family' phrase"* (`phase5-plan.md:313`). **Requirement
AND verification are both carried; nothing about F.4 remains open on this document's side.**

## 8. Carried-unresolved operational questions (each named with its owner, or the explicit absence of one)

**SCOPE.** None of these is a design item. Each is an **operational** question carried into implementation,
named with its owner — or, where no owner exists yet, that absence is stated. **The two open DESIGN items are
§7's scope note, not this list**; so the "two genuinely open" claim is not contradicted by six entries here.

1. **The M1 prune's owner** — the house's always-on maintenance surface is the right home, but **the specific
   sweep is unnamed: the owner is ABSENT at sweep granularity** (the requirement — never a learning-engine
   job — is fixed).
2. **The `usage_missing` proportion** — owner: **the implementation lane**. If the summarizer and selector
   paths report usage inconsistently across providers, the ledger's completeness becomes a census item; the
   shape (a flag, never a guess) is fixed, the threshold is not needed for v1.
3. **The `central-maintenance-weekly-v2` agent_id (F.6)** — **CARRIED UNRESOLVED, owner ABSENT** (D1.13): the
   row is counted, the candidate set is recorded, the 8-vs-9 disagreement is named in the accuracy statement.
   A guess would convert a visible disagreement into a silent number.
4. **The `UNCLASSIFIED` adjudication owner (F.8)** — **owner ABSENT**: who adjudicates a row whose read site
   cannot be classified. The behaviour is fixed (the row is `UNCLASSIFIED` with the missing field named,
   counted in `switches_unverified_count`, never folded into "off"); the adjudication owner is not.
5. **The P2/P5 report-shape seam (F.7)** — **owner NAMED**: P2 owns the contract and P5 renders it ("where
   P2's rewritten text and this doc's §3.1 disagree on order, **P2 wins**") — a pointer, not an open question.
6. **The engine's `boot_id` as the jitter seed** — **CLOSED by design**: AMD-9's disjointness guarantee holds
   for **any** seed, which is exactly why it was chosen over "distinct bases"; recorded, not open.

## 9. Verdict

**READY FOR REVIEWER, conditional on AMD-1..AMD-9, AMD-11 and AMD-14 (must-carry).** The plan set is faithful to its
commission and buildable as written; the eight decisions are ruled on the five axes with named rejections and
flip conditions. Three plan decisions do not survive contact with the code (D3.2's call-site count, D5.6's
wait, D5.7's hazard mechanism) and one commission premise has no counterpart in the tree (the coverage
floor) — each is corrected by an amendment rather than a rewrite, so the planner's bodies stay auditable.
The engine's posture is unchanged and honest: **v1 ships fully inert**, and the acceptance criterion is
*provably inert and provably attached*, not "the report appears".

**Amendment round 2d** (the confirmation pass) closed the two blocking one-line edits — the operative verdict
now gates on **AMD-11** (**§9's verdict** — cited by section, not by line: a self-pointer's line number drifts whenever this document grows, which is the same defect the landing table's pointer rule exists to prevent), and the three missed citations (`plan-overview.md:72` ×2, `:142`) were
re-pinned — plus the five cosmetic fixes (§3.1's scoped canonical claim, the R-order, the round labels, §2's
heading). **Amendment round 2e** closed the four blocking-ish edits: **§5.3's PER-ID EXPECTED COUNTS** (5 for
`D5.3`, `D5.10`–`D5.12`, `D5.17`, `D5.18`; **4** for `D5.19`–`D5.22`, which have **no phase2 §3 body row** —
`phase2-plan.md:327`'s G2.13 places six as decision rows and four as an §11.1 mapping) **plus assertion (iii)**
(each of the ten ≤ its expected count; a sixth-position row for a five-id is RED); the stale **"other 11"** →
**"other 19"**; the **qualified grant claim** (no document OUTSIDE §11.6's planned insertion carries the grant
text; the plan set carries ten `EMPEROR VERBATIM` occurrences, four provenance-rule outside P5 §11.6's
insertion); **"stated once" scoped to this document** (the phase bodies mirror it); and the **turn-vs-round**
labels with the 2d history entry. **Amendment round 2f** re-pinned two pointers that went blank when
`decisions.md` shifted (`:546`→`:549`, `:683`→`:686`) and made the pointer check a **gate** (`G5.28`/`T5.16`). **Amendment round 2g** re-pinned the **nine** pointers
shifted by P9's own insertions — `phase5-plan.md` `:313→:315`, `:446→:449`, `:472→:475` (§11.6's provenance
correction), `:639→:642` (§14's struck item), `:987→:990`, `:1140→:1143`, `:1145→:1148`, and `decisions.md`
`:549→:548`, `:686→:685` — and recorded the extractor's own rule: **38 long-quoted + 3 short-quoted (`D2.15`,
`G2.14`, `N = 168`) = 41**, with bare `file.md:NN` citations excluded. **41 of 41 hold.** (A first-match resolver
briefly pointed two of them at the new G5.28 row at `:327`, which quotes both strings — corrected to the
semantically correct rows.) **THE AMBIGUITY WAS NOT MERELY THEORETICAL — approver iteration 002 caught TWO
LIVE instances:** the AMD-4 row cited `phase4:97` for the join tuple, which **containment-satisfied at T4.9's
pack-registration row** (T4.9 merely NAMES the tuple in its pack text) while the real owner is **G4.3's row at
`:246`**; and `phase4:139` was a blank line where the fence lives at **`:130-134`** (now `:134`, §6 Fence 7).
**The gate now covers it:** G5.28 gains the clause *"resolve by the row's id, never by quote search"*
(planner-landed, T5.16's script written to it, absent at HEAD). **The disclosed ambiguity was a real defect
class, caught by the reviewer, with the instrument amended rather than the finding softened.**
**Amendment round 2c** (the plan set FINAL and QUIESCENT) refreshed the landing table against the final
bodies: every pointer was **re-derived by content** and asserted to exist and hold its quoted text; the
STATUS became its **own column**; **13 of 14 amendments are LANDED** (round 2i: **AMD-9 flipped to LANDED** — all three elements, the boot-posture render element now carried by `D5.16` at `phase5-plan.md:114` with its gate leg T5.7's render + G5.9) and **AMD-13 is PART** (routed, with one
open item); the three site corrections were applied (the closed set is **14 canonical ids**, not 21;
"7 of the 14"; AMD-11 is **must-carry**); **AMD-10's landing site moved to P3** (T3.9 + G3.10) with P1's
T1.13/AC10 as pointers; **Part F** was rebuilt as the truthful open-decisions table with exactly **two**
open items; and **ONE residual in the final bodies is surfaced in §5.2** — **R4**, the census's frozen **P2** attach row (`consolidation-map.md:332`) against every amended body's **P5**, surfaced by the planner's caveat at `:341` and never silently overridden. **R1, R2 and R3 are all CLOSED** — each fixed in the bodies and **verified by content** in this turn (R1 at `decisions.md:525`, R2 at Part F §F.1, R3 at `decisions.md:539` + `phase5-plan.md:473`).

**Amendment round 1** (reviewer `cedc2086` — governor council, 2 models, unanimous; APPROVE-WITH-CHANGES)
is applied. The **landing table** (§5.1) maps every amendment onto its phase·task·gate with the superseded
body cited by file:line, so the amendments are no longer stranded in this document; the **census baseline**
now carries three facts instead of one (AMD-1, AMD-10); the **POK-ledger retention anchor** is corrected
from `manager.py:1480` (the advisory nudge-commission block) to the ledger's own index list and its own
(absent) retention posture (AMD-4b); the **containment rule** becomes a gate (G4.12, planner-landed); the
**same-change rule** is added as AMD-14; the **emission vocabulary** is re-attributed to the commission vs
the front door and deferred to D2.16 for its count (AMD-11); and the **reason-token dependency** on the
un-committed snapshot reason-code enum is named with its owner and blocking condition (§2). **Two of my own
errors are corrected: one wrong anchor, one wrong attribution.**

**Instance IDs:** Worker A `9824dbb8-e2d1-4ac9-bcd7-b0b908969dfe` · Worker B `c91a12b7-f8f5-4179-9286-63a4e705e8cc` · Worker C `5a1c6693-2fb4-4e8a-8d4d-d3f77f66ed98`
