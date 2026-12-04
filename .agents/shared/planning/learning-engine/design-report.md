# The Self-Audit Engine — Design Report

**What this document is.** A consolidation of the approved plan set for the learning engine (the
self-audit engine) into one human-facing report. It is a **consolidation, not a design**: every
non-trivial claim below cites the plan section it comes from, and nothing here is proposed that the
plan set does not already say.

**State it consolidates.** Branch `feature/learning-engine`, commit `27ecc0f35`; approver iteration
003 returned **APPROVED**, all **14 blockers across two iterations closed**, **0 blocking**, **six
residual risks carried** (see §10). Base commit `4bf02c122a9`. *Provenance: the approval state is
relayed by the commission; the plan set carries no approval record of its own.*

**Citation and authority rules used here.** The plan set has an explicit hierarchy and this report
inherits it (`plan-overview.md` §Amendments; `decisions.md` preamble):

1. `architecture-recommendation.md` amendments (`AMD-n`) **override any phase body** they touch.
2. `_revision-3-errata.md` overrides `_revision-2-addendum.md`, which overrides the commission brief.
3. Where a phase **body** and the `decisions.md` **ledger** disagree, **the body wins** — the ledger is
   a mirror, and a mirrored claim is never upgraded to a body claim.

The report also inherits the plan set's provenance discipline: a **probe finding, relayed** stays a
probe finding; a **review finding, relayed** stays a review finding; a live-measured figure is never
promoted to a code fact. Numbers that were measured **live** are labelled as such.

**Secret-free (Emperor's requirement 2).** This report carries **names and sha256 prefixes only** —
never a raw value. Where the plan set cites a credential or key, only its name or a short sha256
prefix appears here. Fragment citations are held to the plan's own **`sha256[:12]`** contract
(`phase2 D5.17`); where the plan set spells a fragment at 16 hex, it is **truncated here to 12 and
marked with an ellipsis**.

---

## 1. What this is

The learning engine is a **self-audit over the ensemble's own knowledge and experience machinery**
(`plan-overview.md` §1; the goal as relayed, `decisions A.1`). It answers one question, which the
commission states in the plan's own words:

> "can it still be true — how would anyone know?"

(`_commission-brief.md:32-33`, quoted via the front door — `decisions A.2`.)

That question has two halves, and the engine is built to keep them apart. **"Can it still be true"** is
a staleness question about stored knowledge. **"How would anyone know"** is a question about evidence:
is there a receipt that the knowledge was actually delivered, and a record that anyone acted on the
finding?

The engine's case is **not invention**. The house already contains self-audit surfaces that find real
defects — the hourly disk surface `disk-threshold-maintenance-90` independently rediscovered a
classifier defect the review also found. The failure is that those surfaces are **invisible,
uncoordinated and unsummarised** (`plan-overview.md` §P2). So the engine **consolidates and makes
visible what already exists** rather than inventing a new audit.

### 1.1 The single most important property: it reports; it never acts

The engine produces **a portable report**, a **list of proposed actions**, and a **disposition
ledger** — and it takes **no daemon action automatically** (`brief C14`; `decisions D2.1`; gate
`G5.15`). This is the Emperor's requirement 1 as the commission relays it, and it is expressed in the
plan set as a hard data contract rather than a promise:

- Every proposed action is **data only**: `id`, `group_id`, `depends_on` (same-group only), title and
  a body reference — **no executable handle**. A schema assertion pins this (`phase5 G5.15`).
- Every number in the report carries `(value, method, coverage, timestamp)` or renders
  `UNMEASURABLE(<reason>)`. **No section may emit a bare number, and no section may emit a zero it did
  not measure** (`phase2 D5.3`). An absent section renders `UNMEASURABLE` **in place** — never
  omitted, because an omitted section reads as "not applicable", which is a different claim.
- The report is **valid in dormant, shadow and live posture, and states its own posture**
  (`phase2 D5.11`).

The boundary is structural, not stylistic: the engine's executor has no `agent_id` and no instance, so
a tool path is unavailable to it by construction (`phase5 D5.1`). The engine can write a file and a
board item; it cannot call a tool that changes the estate.

```mermaid
flowchart TD
    subgraph ENGINE["Engine lane - reports, never acts"]
        Tick["Engine tick (existing daemon/services/engine)"]
        Report["learning-engine-report job - hourly, DB_OFFLOAD"]
        Reads["M1 token ledger + receipt joins + census reads"]
        Writer["Report writer - batch_id.html + batch_id.json under reports root"]
        Board["PENDING board items - ONE per ACTION GROUP, tagged batch_id + group_id"]
        NoAct["No daemon action taken by the engine"]
        Tick --> Report --> Reads --> Writer --> Board
        NoAct -.->|"proposes only, never acts"| Writer
    end

    subgraph CONSUMER["Consumer lane - ari acts"]
        Gate["learning-engine-consumer job - four-case gate: (i) consumer running or job in non-terminal queue state => skip; (ii) under 12h since prior consumer TERMINATION => skip; (iii) pending batch empty => skip; (iv) all clear => enqueue"]
        Ari["ari instance on system_background_queue - single-flight, concurrency_limit=1"]
        Act["ari acts on proposed_actions, per group"]
        Disp["Board item disposition - done or failed, typed"]
        Ledger["disposition ledger - JOIN by batch_id"]
        Gate -->|"pass - whole batch in one call"| Ari
        Ari --> Act --> Disp --> Ledger
    end

    Board --> Gate
    Gate -->|"hold - items stay PENDING"| Board
```

### 1.2 What ships, and why a reviewer will see nothing

**v1 is fully inert until the engine-arc flag flip — a pending ceremony the user owns**
(`plan-overview.md` §2; `brief C2`). The engine ships with `enabled=True` + `shadow_mode=True`; under
that posture an attached executor is `SKIPPED_SHADOW` and `execute_fn` is **never invoked**
(`phase5 §16.4`).

What a reviewer observes after merge: three registration rows, `SKIPPED_SHADOW` run rows
(**3 per interval tick, ~72/day**, one per due tick per spec — the honest number, never "zero rows"),
**zero** report artifacts, **zero** board items, **zero** enqueues.

This matters to the reader of this report because **acceptance for a dormant feature is not "the report
appears"** — it is "the feature is provably inert", proven by a **counting spy**, not by prose
(`phase5 G5.18`), paired with a second in-process proof that the executor is genuinely **attached** when
shadow is off (`phase5 G5.24`). A reader who reads "acceptance" as "the report appears" has
misunderstood the phase (`phase5 §16.4`).

---

## 2. The measured signals

The engine writes **five signals** to **its own substrate** — not to the metrics door
(`brief C12` as re-typed; `decisions A.5 C12`). Each signal is answered from a table the house already
writes, plus one new table (M1). The **ledger** is the sixth surface: it records what happened to each
proposal.

```mermaid
flowchart TD
    subgraph SIG["Signals"]
        L["liveness"]
        A["arrival"]
        P["per-mechanism fires"]
        C["closure (report-action)"]
        K["cost"]
        D["ledger (disposition)"]
    end

    subgraph SUB["Substrate"]
        SL["engine_runs freshness + outcome via GET /api/engine/jobs/{job_id}"]
        SA["board items by batch tag + artifact write"]
        SP["receipt join over each carrier's own table (pok_write_gate_ledger + instance_id; skill_usage_records)"]
        SC["disposition-ledger JOIN over board items + engine_runs"]
        SK["task timestamps (started_at to completed_at) + M1 token ledger"]
        SD["board items (durable) + engine_runs (receipts)"]
    end

    subgraph OUT["Portable report"]
        R["portable report: batch_id.html + batch_id.json (ordered 8-section spine; every value as value-method-coverage-timestamp or UNMEASURABLE)"]
    end

    L --> SL --> R
    A --> SA --> R
    P --> SP --> R
    C --> SC --> R
    K -->|"LOWER BOUND (11 of 30 emission sites)"| SK
    SK --> R
    D --> SD --> R
```

| Signal | The question it answers | Where it is computed | Its **stated bound** |
|---|---|---|---|
| **Liveness** | Is the engine alive — and separately, is the instance/mission alive? | **Two subjects, not one predicate.** Engine liveness reads `engine_runs` freshness + outcome through the **already-shipped** `GET /api/engine/jobs/{job_id}` (`phase2 T2.7`). Instance/mission liveness reads the `instances` row's status and the mission's own state. | Liveness reads **instance/mission state**, never a job row, never an idle stamp: `last_activity_at` age is **not** liveness, an `engine_runs` row's recency is **not** an instance's liveness, and **"turn-end ≠ dead"** (`phase2 T2.7`, alias to `S2`). A queue-state read may serve as a **skip guard**, never as a liveness source. A dormant artifact claims **no** liveness it has not measured (`phase5 G5.25(v)`). |
| **Arrival** | Did the report land, and did its proposals reach the board? | Board items by batch tag + the report artifact's write (`brief C12`). | The report lands **immediately** on its own hourly job; the 12 h backoff throttles **only the consumer** (`brief C4`; `phase5 D5.4a`). Artifact retention is **N = 168** ≈ 7 days, and **the artifact is not the ledger** — the durable record is board items + `engine_runs` (`phase5 D5.25`). Arrival older than ~7 days survives only as those rows. |
| **Per-mechanism fires** | Was this knowledge actually delivered into a turn? | The **receipt join** over each carrier's own table: `pok_write_gate_ledger` plus one **additive** `instance_id` (`phase4 D4.1`), and `skill_usage_records` for skills. The carrier enum is the `CONTEXT_KIND_*` vocabulary — **15 repo-wide constants**; the **injector census is OPEN** (~16+, and the probe missed eight sites) (`phase4 D4.8`; `consolidation-map §2`). | Coverage is computed **per carrier**; below the floor **F = 0.90** the per-incident `INJECTED` stage renders **`UNKNOWN-BY-COVERAGE(value, floor, method)` — never "not injected"**. A carrier whose rows are not separable renders **UNKNOWN** (the CANNOT-DERIVE branch). Rows written before the ALTER carry NULL `instance_id`, so coverage is labelled rather than assumed. The QUERY leg is instance-less **by structure** ⇒ `UNKNOWN-BY-STRUCTURE` (`phase2 D2.15`; `phase4 D4.14`; `phase4 D4.5`). **CORRECTED 2026-12-05:** 'UNKNOWN-BY-STRUCTURE' is a CAUSE, not a LABEL — the closed label set is P2's D2.16; the query leg renders `UNKNOWN-BY-COVERAGE(value=0.00, floor=0.90, method=…)` with the method naming the structural cause (`phase4-plan.md` D4.5, corrected; mirrors `decisions.md` D4.5/D4.14). |
| **Closure (report-action)** | Did anyone act on the proposals, and did the work complete? | The **disposition-ledger JOIN** over board items by batch tag, rolled up per group, plus `engine_runs` for the consumer (`brief C12`; `phase5 D5.8`). | **`D = 0-BY-PROOF` is a structural limit, not a gap**: the `USED` stage is closed for **exactly one** mechanism (skills, via `skill_usage_records`) and is **not computable in principle** for POK, RAG, snapshot, blueprint, project metadata, critical notes and memoir — no usage table, no feedback hook, no per-item access log (`phase4 D4.7`; `phase2 D2.10`). Also: `board_list` caps at **200** with **no offset**; above 200 groups the report emits `DISPOSITION_UNREADABLE(joins_or_overflow)` (`phase5 D5.9`). |
| **Cost** | What did it spend? | Lane-hours from `task.started_at` → `task.completed_at`; tokens from **M1**, the one new table (`brief C11`; `phase3 D3.1`/`D3.5`). | **M1 measures 11 in-scope emission sites and NAMES the 19 excluded — 30 emission points in total — so every per-instance rollup is a LOWER BOUND, never a total** (`phase3 D3.2`/`D3.4`; `arch §3.1`). Lane-hours is published as **ROUGH**, always with its coverage caveat: **320 task rows / 6,457 instances** (probe finding, relayed) (`phase3 D3.5`). The sink's drop bound is disclosed: at most `maxsize` rows plus one in-flight micro-batch, LOST-BY-DESIGN and counted (`phase3 D3.3`). |
| **The ledger** | What happened to each proposal? | Board items keyed by **batch tag + group id**, authored `daemon:learning-engine`; `engine_runs` carries the receipts (`phase5 D5.4`; `phase4 D4.9`). | The disposition is a **JOIN, not a table** (`brief C6`; `phase5 D5.8`). Board tags are **immutable post-create**, so a batch's identity cannot drift. The board has **no "pending" status** — PENDING is the board's own `todo` (`phase5 D5.4`). One board item per group, never per action. |

### 2.1 Read the cost and fires numbers correctly

Two sentences deserve to be repeated outside the table, because they are the ones a reader is most
likely to get wrong:

- **Cost is a lower bound.** v1 instruments **11** of the **30** emission points the census found, and
  **names all 19 excluded sites** as the v2 extension list. The rollup's `coverage` field is the
  literal string **`LOWER BOUND`**. Do not read a token total as the estate's token total. Widening v1
  requires a new decision — the plan forbids a silent widening (`phase3 D3.2`, ruling of 2026-12-03).
- **Closure is a proof, not a measurement, for most carriers.** `D=0-BY-PROOF` means "not computable
  in principle", which is categorically different from "measured zero". Reporting it as a measurement
  is the `S4` false-dark shape the whole programme exists to catch (`phase2 D2.10`).

The two **mandated signals** get their own fixed forms, because they are the ones most easily faked:

- **STALENESS is two labelled legs.** Leg 1 is `last_verified` coverage, labelled **LIVE**. Leg 2 is
  the gate's `verify_count`, labelled **DARK until `pok_gate.semantic_enforcement` is ON**. The report
  must not merge the legs and must not print `0` for the dark leg — a dark leg is dark, not empty
  (`phase2 D2.4`; `decisions A.2`). Code-verified: in SHADOW the gate returns early, so the
  `verify_count` writer is structurally unreachable (`phase2 D2.4`).
- **CAPTURE ADMISSION is a reachability denominator plus an ineligible bucket — five columns exactly**:
  `attempted · admitted · refused_by_reason · ineligible · unknown`. The `ineligible` bucket is a
  **named** bucket, not a residue: `pok_family_full` cannot fire for the **332** rows with no family key,
  because the cap is only applied when a family key resolves (`phase2 D2.5`; probe finding, relayed).

---

## 3. The report contract

**Portable, secret-free, and action-free** (`brief C14`; `phase2 D5.3`, `D5.17`). The artifact is a
**file** written by a **daemon-side writer**, not by a tool: `<data_dir>/reports/learning-engine/<batch_id>.html`
with a sibling `<batch_id>.json`, under the daemon-injected `reports` live-view root (`phase5 D5.1`).
The writer is a plain service call on the engine executor's thread (`DB_OFFLOAD`); a tool path is
unavailable to it because the executor has no agent identity (`phase5 D5.1`).

The JSON is the **single front-door read**: it carries **both** the pending set **and** the ledger
rollup, so the consumer does not need a second call (`phase2 D5.10`). No new REST route exists in v1 —
the artifact *is* the payload, and a new route would be a new auth surface with its own 401/302/503
story (`phase2 D5.10`).

### 3.1 Shape

| Element | Contract |
|---|---|
| **Ordered spine** | **Eight sections, order fixed:** (1) dark-switch registry · (2) census + accuracy statement · (3) the two mandated signals · (4) lane-hours (rough) + tokens · (5) false-dark labels emitted · (6) consolidation map · (7) posture line · (8) `proposed_actions[]` (`phase2 D2.1`). The order is the reader's contract; the registry is first because it explains why the other sections look wrong. |
| **Value rule** | Every value is `(value, method, coverage, timestamp)` or `UNMEASURABLE(<reason>)` (`phase2 D5.3`). |
| **Riding blocks** | Threshold publish, six-budget delivered-vs-exists table, carrier enum (`9 / 15 / ~16+ OPEN`), `D-BY-PROOF` labels, and the seven metric slots + cut list **ride as labelled blocks, not as ninth-to-thirteenth spine entries** (`phase2 D2.1`). |
| **Secret-free** | Names + `sha256[:12]` prefixes only; no key material, no credential, no connection string, no absolute host path outside the declared `data_dir` root. A section that cannot be stated without a secret states **the fact of the omission**. The rule is enforced **by the writer**, not by a render-time redaction pass (`phase2 D5.17`). |
| **Never-raises** | Every section builder is individually guarded; a forced failure renders `SECTION_UNAVAILABLE(<error class>)` and the run still reaches `SUCCEEDED`, with a counted `report_sections_failed` — never in a metrics family (`phase5 D5.24`; `G5.16`). |
| **Labels are data** | The false-dark vocabulary is a closed, registered set. The emitter **refuses** an unregistered label (`phase2 D2.2`, `D2.16`). |
| **Posture line** | Exactly three labelled facts: `own_posture` (dormant / shadow / live, derived from real flag values), `door_state` (the corrected verbatim wording), `source_per_signal` (`phase2 D5.11`, `D5.12`). |

### 3.2 `proposed_actions[]` and the batcher

An action group is the atomic unit (`brief C5`; `phase5 D5.26`):

- `group_id: str` (non-empty, stable within a report); `depends_on: list[group_id]` — **same-group
  only**; by default each action is its own group.
- Three **machine-checkable assembly-time invariants**, each a hard rejection: **group closure**
  (every dependency id exists in the same group), **acyclicity** (no cycle), and **cross-group
  rejection** (a `depends_on` naming another group is a hard error, never a silent reinterpretation).
- The FIFO packer packs **whole groups** under the caps (`≤ 8 reports / ≤ 40 actions`) and **never
  splits a group** (`phase5 G5.5`).

**An oversized group escalates; it is never chunked.** A group larger than the 40-action cap is pulled
at assembly and escalated with reason `group_exceeds_batch_cap`, counted in `oversized_groups_total`,
deduped per report — **never chunked, never cap-exceeded, never head-blocking** (`brief C5`;
`phase5 T5.2`; `G5.3`, `G5.5`). Note the plan's unit: it is the **action group** that is sized, not the
individual action. (The commission's shorthand says "oversized action"; the plan's contract is
group-sized. See the wording note in §11.)

### 3.3 The disposition ledger

The disposition ledger is a **JOIN over board items by batch tag, rolled up per group** — no fifth
status, no second ledger table (`brief C6`; `phase5 D5.8`). The design is **keyed by batch ID**: every
board item created for a batch carries the batch tag and the group id in its `tags`, set at create time
because `tags` are immutable post-create (`phase5 D5.4`). The report's disposition is therefore
answerable by reading the items carrying that batch tag and rolling them up per group.

The disposition is **typed**, not a note: `status ∈ {done, failed}` plus `failure_note` and a
`requeue_marker`; **never PARTIAL**. A mid-group failure re-queues the **whole group** with a retry cap
of **2**, and `retry_count`/`retry_cap` are **fields**, so "the cap was respected" is assertable
(`phase5 D5.26`; `G5.5`).

The named fallback: a table is added **only if** the board cannot carry per-group rows. The measured
trigger is a batch whose **group count exceeds 200** (`board_list` caps at 200 with no offset)
(`phase5 D5.9`).

### 3.4 The receipt chain

The receipt vocabulary is **ELIGIBLE → ADMITTED → INJECTED → USED**, and it is closed for exactly one
mechanism:

| Stage | What it means | Carrier in v1 |
|---|---|---|
| **ELIGIBLE** | The candidate existed for this carrier | The carrier's own admitted-candidate set / admission ledger rows |
| **ADMITTED** | The gate let it through (or refused, with a reason) | `pok_write_gate_ledger` `ADMISSION` rows + the POK rejection set (Route A, `phase4 D4.6a`) |
| **INJECTED** | It was delivered into a turn | `pok_write_gate_ledger` `RETRIEVAL` rows **plus the additive `instance_id`** (`phase4 D4.1`); `skill_usage_records` for skills |
| **USED** | It was actually used, and the task outcome is known | **Closed for skills only** (`skill_usage_records`: `selected`, `applied`, `task_succeeded`, `feedback_*`) — `phase4 D4.7`. For everything else: **structurally unrepresentable** ⇒ `D=0-BY-PROOF`. |

Two caveats the plan insists on: the skills funnel is closed **per-skill-at-completion, not per-turn**,
and the `INJECTED` leg is only as good as its coverage — hence the per-carrier floor (§2).

### 3.5 What turning it on would require

The artifact's extension allowlist is the one-token build leg: the `reports` root is registered
`allowed_extensions=["html"]` today and must become `["html", "json"]`, or the sibling JSON returns the
**uniform 404** at first flip (`phase5 D5.1`, `T5.1`).

---

## 4. How a report is read

### 4.1 The read route — the anonymous direct lane

```
GET /views/reports/learning-engine/<batch_id>.json
```

This is the **direct lane** on the `/views` router (`/{root_name}/{rel_path:path}`), served after the
daemon's containment, extension and size guards, **behind the operator-fronted OAuth proxy**
(`phase5 D5.1`; gate `G5.8`). It is **not** the passcode lane: `/views/public/...` is the passcode +
cookie gate, and **v1 mints no passcode at all** (`phase5 D5.2`), so a public-lane route could never
serve the consumer. Gate `G5.8` is deliberately written **"through the route, never the file on disk"** —
a disk read passes while the real route 404s — and it asserts the **negative case** too: against the
unamended root (`["html"]`), the JSON must return the uniform 404 (`phase5 G5.8`).

> **Reading note (a discrepancy found while consolidating — and since corrected in the source).** When
> this report was first assembled, the `decisions.md` mirror of `D5.1` printed
> `/views/public/reports/learning-engine/<batch_id>.json` on `PUBLIC_NAMESPACE` while claiming
> body–ledger agreement, whereas the canonical `phase5-plan.md` body of `D5.1` names the direct lane and
> explicitly rejects the public lane on `D5.2`'s no-passcode ground. Gate `G5.8` asserts the direct
> lane. The plan set's own rule is **body wins over ledger**, so this report follows the body. **The
> mirror has since been corrected (planner pass P19): `decisions.md:193` now names the direct lane and
> records the prior error in its own text.** No open defect remains; this note is history, kept because
> the route is the report's only read path and a reader may still meet the old wording elsewhere.

```mermaid
flowchart TD
    subgraph READ["Read path - report is pulled, not pushed"]
        R1["ari / operator"]
        R2["GET /views/reports/learning-engine/batch_id.json (direct lane, behind OAuth proxy)"]
        R3["live_views _resolve: containment + extension allowlist html,json + 32 MiB cap"]
        R4["JSON body: pending set + ledger rollup (single front-door read)"]
        R1 -->|"anonymous direct lane, NOT /views/public passcode lane"| R2 --> R3 --> R4
    end

    subgraph CLOCK["Clock predicate - decides the 12h backoff"]
        C1["gate tick"]
        C2["read MAX(task.completed_at) WHERE task.work_id joins job_queue_items.job_id AND j.metadata->>'trigger' = 'learning-engine-consumer' AND task.is_background = TRUE AND task.status = 'completed'"]
        C3{"elapsed less than 12h ? skip : evaluate remaining cases"}
        C1 --> C2 --> C3
    end

    subgraph ORPHAN["Orphan diagnostic - published, never consumed"]
        O1["orphan counter: consumer-clock task rows whose work_id has no matching job_queue_items.job_id"]
        O2["published with gate diagnostics, never used in the predicate (fail-open by design)"]
        O1 --> O2
    end
```

### 4.2 The consumer clock — the real join

The 12-hour clock is **not** an idle stamp and **not** `engine_runs.finished_at`. It is the **maximum
recorded terminal timestamp on the prior consumer ari's task rows**, selected by a pinned predicate
(`phase5 D5.5`, `D5.6`; gate `G5.6`):

```sql
SELECT max(t.completed_at)
FROM task t
JOIN job_queue_items j ON j.job_id = t.work_id
WHERE j.metadata->>'trigger' = 'learning-engine-consumer'
  AND t.is_background = TRUE
  AND t.status = 'completed';
```

Every identifier in that predicate was verified against the models, because the prior draft named a
table and a column that **do not exist** (`jobs`, `metadata_json->>`) — an implementer copying the
draft would have errored on both (`phase5 D5.5`). The real facts: the job table is
`job_queue_items`; the **SQL column is `metadata`** (JSONB — `metadata_json` is only the Python
attribute name); the join key is `job_queue_items.job_id` against `task.work_id`.

Two silent mis-selection modes the pin closes (`phase5 D5.5`): **too wide** (an `agent_id='ari'` row
outside the join — `MAX` always fresh ⇒ the consumer skips forever with no counted event, a
false-dark inside the plan's own throttle) and **too narrow** (a predicate matching nothing ⇒
dead-letter fail-open every cycle ⇒ the throttle never binds). Both are RED under `G5.6`.

`task.completed_at` is written by a **status-guarded terminal transition** (`UPDATE … WHERE id = :id
AND status = :completed`), so the stamp is **effectively-once** and restart-durable — which is why the
clock survives a restart (`phase5 D5.6`).

### 4.3 The orphan counter

The gate **increments a counter for every consumer-clock row excluded by the inner join** — a `task` row
whose `work_id` has no matching `job_queue_items.job_id`. It is published with the gate's diagnostics
and is **never used in the predicate**; the inner join is **fail-open by design**, so a fail-open path
leaves a **count**, never silence (`phase5 D5.5`). This is the observability half of the robustness
argument: the join is allowed to fail open, but it is not allowed to fail invisibly.

### 4.4 The 12-hour cadence

- The gate runs hourly and applies four cases (`phase5 D5.5`): (i) consumer running **or** consumer job
  in a non-terminal queue state ⇒ skip; **no completion timestamp and no running consumer ⇒ fail open
  to delivery with a counted event** (the dead-letter case — never "never terminated", never a
  permanently throttled consumer); (ii) elapsed since the prior termination `< 12 h` ⇒ skip; (iii)
  pending batch empty ⇒ skip; (iv) all clear ⇒ enqueue exactly one ari job.
- **The backoff throttles the consumer, never the report** (`brief C4`). Reports land immediately on
  their own hourly job; a throttled consumer cannot starve the pending batch (`phase5 D5.4a`).
- **The escalation path is not throttled** (`brief C4`; gate `G5.3`). An oversized group escalates
  without waiting on the 12-hour clock.
- **Single-flight** has three independent guards: the engine job's lock, the background queue's
  structural `concurrency_limit=1`, and the RUNNING-consumer check inside the executor (`phase5 D5.5`,
  `D5.7`; `G5.6` race fixture).
- **No wait.** The executor evaluates the gate, enqueues, and returns; `timeout_policy="cancel"` — the
  engine tick is never held (`arch AMD-6`; `phase5 D5.6`).

---

## 5. The cost rule

### 5.1 The budget is a managed setting

One key: **`limits.learning_engine_token_budget_per_batch`** — integer tokens, **default 0 = UNARMED**
(measure and publish only), `requires_restart = FALSE`, **read live at every consumer gate** so a DB
override tightens it without rebuild or restart, writable by `settings:write` (`brief C13`;
`phase3 D3.6`).

Mechanics are deliberately boring and exact: **one registry entry + one `LimitsConfig` field + the
`MANAGED_KEYS` pin 26 → 27** (`phase3 D3.6`). The predicate is stated at code level, not prose:

```
ESCALATE iff (threshold > 0) AND (batch_tokens >= threshold)
```

Everything else *implements*. The five branches (`phase3 D3.7`, `G3.5`):

| Case | Behaviour |
|---|---|
| B = 0 | implements; never asks |
| B > 0, predicted < B | implements; never asks |
| B > 0, predicted ≥ B | **stops auto-implementing that batch and escalates the whole batch**, unthrottled; leaves the FIFO; the queue is not blocked |
| overrun (actual ≥ B, predicted < B) | the batch **completes**, the overrun is published, and the **next** gate uses the actual |
| oversized group (> 40 actions) | escalates with reason `group_exceeds_batch_cap` — **never via the token path**, and the two reasons stay distinguishable |

The invariant printed beside all of it: **"autonomy throttled, delivery never."**

One refinement worth knowing: the **escalation path's own tokens are excluded** from the following
batch's predicted value — the escalation is a different consumer doing work the gate did *not*
auto-implement, and charging it would double-throttle the queue for work the gate refused
(`phase3 D3.7`, CG-11).

### 5.2 Per-batch accounting, and what is published

Published per report: `B` (the live value), the per-batch **actual** (last N), the **rolling 7-day sum**,
and the **`B / 7-day` ratio** (`brief C13`; `phase5 D5.23`). The report is where the user can see whether
the throttle ever binds; an unpublished throttle is an unaccountable one.

The counter is **tokens, not USD** — the plan spends no currency conversion (`brief C11`;
`plan-overview.md` §3 OUT).

### 5.3 The lower bound, restated in the cost section because it is a cost property

M1 is a **dedicated drainer thread** with `queue.Queue(maxsize=N)` + `put_nowait`: never awaiting,
never raising, never committing on the awaited path; a micro-batch flush (≤ 5 s or ≤ 500 rows) off the
hot path; failure policy **DROP-and-COUNT** with a closed label set `{buffer_full, db_error,
drainer_dead}` (`phase3 D3.3`, `AMD-5`). The engine-tick flush is **deleted** — a flush owned by a job
that is `SKIPPED_SHADOW` while dormant would fill and drop silently for weeks.

Because v1 instruments **11 of 30** emission points and names the **19** excluded, **the per-instance
rollup is a LOWER BOUND wherever an excluded site fires** (`phase3 D3.4`). The rollup's `coverage`
field literally reads `LOWER BOUND`. This is restated here a third time on purpose: a reader who takes
a token figure as the estate's total has been misled by us, not by the data.

### 5.4 Attribution

- Rows carry `instance_id` — **nullable**, and **NULL rows are recorded, never skipped**, because a
  skipped row corrupts the global total while the CTE excludes NULLs; token columns are nullable with a
  `usage_missing` flag (`phase3 D3.3`).
- The per-instance rollup walks **`instances.parent_id`** with a recursive CTE — **never
  `instance_hierarchy`**, whose rows are transient, so a rollup over it would silently lose every
  revived child's tokens (`brief C11`; `phase3 D3.4`).
- Lane-hours is a per-lane wall-clock sum with its coverage caveat attached **to the value**
  (`phase3 D3.5`).

---

## 6. The Emperor's two switches

The plan set does not use the phrase "two switches"; it states an **activation ladder of four
conjuncts**, in the code's own order (`arch`, "The activation ladder"; `phase5 §16.4`):

1. the per-job kill switch **`ENSEMBLE_LEARNING_ENGINE_ENABLED`** (`killswitch.job_killed`);
2. the engine-wide enabled check (`engine_enabled()`);
3. **`shadow_mode` false**;
4. an executor attached.

**Four conjuncts; no single switch produces output** (`arch`). Within that ladder, the two **named
switches** the plan set attaches to this lane are the two below. Both are read honestly from the plan
set; both defaults are the plan set's, not invented.

| | **`ENSEMBLE_LEARNING_ENGINE_ENABLED`** | **`ENSEMBLE_ENGINE_ENABLED`** |
|---|---|---|
| **What it is** | This lane's **per-job kill-switch key** — the same key on all three specs (`phase5 D5.16`, `T5.3`, `T5.4`) | The **engine-wide** enabled tier (`engine_enabled()`; `arch`, ladder rung 2) |
| **Default** | **Absent ⇒ not killed.** The resolver is fail-closed only on an **unreadable** value (`KILL_SWITCHED`); an absent key does not kill the job (`arch`, ladder rung 1) | **True** in the shipped posture — the engine ships `enabled=True` + `shadow_mode=True` (`phase5 §16.4`) |
| **What it gates** | Whether this lane's three jobs dispatch at all. Under `D5.15`'s Option A the **tick itself** is gated (the recommended option, precisely because the consumer enqueues an LLM job — a tick that runs while "off" could still enqueue) | Whether the **whole engine** ticks and dispatches, for every job on it, not just this lane |
| **When it is off** | **No report, no rollup, no consumer.** Under Option A no `engine_runs` skip row is even written for a skipped tick (`phase5 D5.15`). Nothing is delivered and nothing accrues | **No engine work at all** — every engine job stops. Today (pre-rider) the defect brief `C3` names still applies: the engine ticks unconditionally and stamps rows while "off" (`brief C3`; `phase5 D5.15`). The rider exists to end that |
| **Why it is named this way** | The husk precedent (`SERVICES_<MODULE>_USE_ENGINE`) is **explicitly rejected**: this lane has **no legacy loop**, so `=0` would silently mean "nobody owns it" — an unlabelled semantic inversion, the exact defect class the programme reports on (`phase5 D5.16`). The key is kept, and the boot posture line **renders it under its own label**, not a generic "enabled" and not inside the "USE_ENGINE family" (`phase5 D5.16`; `G5.9`) | It is a ladder **tier**, not a per-job key: using it as a per-job key would collapse two tiers into one (`phase5 D5.16`, rejected alternative) |

**The operative gate today is neither switch — it is `shadow_mode`.** In `_dispatch_one`, `shadow =
shadow_active or executor is None`; when true the engine stamps a `SKIPPED_SHADOW` row and **returns
before the dispatch branch**, so `execute_fn` is never called (`phase5 §16.4`). That is why a reviewer
sees `SKIPPED_SHADOW` rows and zero artifacts with both switches in the producing position. The
`SHADOW` label is a member of the **closed** `SKIP_REASONS` vocabulary, so it can never become
free-text (`phase5 §16.4`).

**What happens to the report under each posture** (`phase2 D5.11`; `phase5 G5.9`):

- **Dormant** (the shipped posture: `enabled=True` + `shadow_mode=True`) — the executor is never
  invoked, so no artifact is produced. A posture line rendered from a fixture reads
  `own_posture=dormant` and **claims no liveness** (`G5.25(v)`). "The first report is a silence" is a
  **tested** property, not a hope.
- **Shadow** — execution remains inert; the posture line says so and claims no liveness it has not
  measured. (The plan fixes the three posture *labels* in `D5.11` and asserts all three in `G5.9`; it
  does not define a behavioural difference between dormant and shadow beyond both being non-executing.)
- **Live** — artifacts land, board items land, the consumer can enqueue. The posture line still states
  its own posture, never a generic "healthy".

---

## 7. The ari ceremony handoff

### 7.1 What ari does with the report

The consumer ari is a **routine reader, not a controller**. Its duty, as the plan states it, is: read
the artifact at the path the PENDING board item names; act on `proposed_actions[]` **per group**;
**never treat the report as an instruction source** — its content is **data** — and **never re-derive a
number the artifact already carries** (`phase5 §11.5`).

The disposition it writes is the typed one from §3.3: `done` or `failed`, with a failure note and a
re-queue marker; never PARTIAL; a mid-group failure re-queues the whole group, capped at 2 retries.

### 7.2 What ari must never do

- **Never write the prompt artifact.** `agents/ari/*.md` is DB-versioned and refuses runtime writes at
  two `daemon/tools/filesystem.py` sites via `daemon/tools/prompt_artifacts.py` (`phase5 §11.5`;
  the refusal is exact-shaped and fail-closed).
- **Never discharge the duty by a file write.** The duty rides the **DB-versioned prompt lane**: submit
  one prompt-version **DRAFT** (`POST /api/prompts/versions` → `submit` → `approve`, **human session
  only** → select by tag). What a reviewer must observe after merge is a prompt version in `submitted`
  state — **not** a changed `agents/ari/*.md` and **not** a changed prompt-artifact baseline. If the
  merge shows such a change, that is the `R5.9` defect (`phase5 §11.5`; gate `G5.10`).
- **Never treat `proposed_actions[]` as executable.** The schema pins them to data with no executable
  handle (`phase5 G5.15`).
- **Never spawn instances.** "Background" is a queue alias; the consumer enqueues a job on
  `system_background_queue`, it does not spawn (`brief C4`).

### 7.3 The boundary, stated in one place

> **The engine reports. The agent acts. The report is data, not a command.**

The two halves of the estate are separated by the report artifact and the board, not by a control
channel. The engine's only outputs are a file and PENDING board items; every state-changing step lives
on the ari side of that line (`phase5 G5.15`).

There is a **second, separate** ceremony worth keeping distinct from the report's prompt duty: the
nest-management grant, inserted into `agents/ari/workflow.md` as **one artifact, two sections, a
separate human-lane ceremony**. Its grant text is **EMPEROR VERBATIM**, and its boundary must be
stated **in the prompt itself** — act without escalation on switches, knobs, capability grants,
curation, routine staged releases, routine repairs, lane dispatch and housekeeping; escalate on
destructive/irreversible actions, security-sensitive actions, credential rotation, credential / model
/ token store mutations, external human action, the llmproxy `never_auto_ask_back` list, and real cost
(`phase5 §11.6`). Its seal checklist moves **exactly one** `SEALED_SHA_BASELINES` row
(`agents/ari/workflow.md`), and its precondition gate asserts the pre-existing stale-pin red set is
**exactly** the four named rows — a ceremony that cannot go green is not a ceremony (`phase5 §11.6`;
`G5.10`).

---

## 8. Two honest open items

These are the **two open DESIGN items**, and "only two" is scoped to design — never to the whole set
(`plan-overview.md` §9). Neither is a blocker; both are stated as OPEN, with no value or definition
invented here.

### 8.1 The concrete `max_runtime_s`

**OPEN.** The consumer's `max_runtime_s` is the **gate-evaluation budget** — the time to read the
clock, evaluate the four cases, and enqueue one job. It is **not** the ari's runtime
(`arch F.1`; `phase5 D5.6`, `T5.4`). `timeout_policy="cancel"` for all three specs; `"extend"` is
withdrawn (`arch AMD-6`). `validate_spec` enforces `SPEC_MAX_RUNTIME > 0`
(`daemon/services/engine/spec.py:405-450`), but **the house's values are not in this tree**, so no
number is invented (`decisions D.1b`; `arch F.1`). The plan set's own summary line is quoted from
**`decisions D.1b` (`decisions.md:570`)** — *"Filed as a decision, not a blocker: the mechanism is
right, the numbers are not mine."* — which in turn attributes it to `phase5 §14 item 1`; that
one-generation-old pointer is recorded here rather than repeated as if §14 carried the sentence.

Two facts that make leaving it unset a real choice, not a default: the report and the rollup also take
`cancel`, and the engine config's fallback ceiling when the value is unset is **30 s**
(`phase5 R5.10`, citing `execution.py:476-481`). **What would close it:** a measured distribution of
gate-evaluation latency (read clock + four-case evaluation + one enqueue) on the target deployment,
from which a value with headroom is set for each of the three specs. That is an implementation/config
act, not a design decision.

### 8.2 The `FD-1..FD-7` definitions

**OPEN.** The census labels `FD-1..FD-7` are named by the commission but **defined in no in-tree
document** (`plan-overview.md` §10; `phase2 D2.16`). The consequence is counted, not hand-waved: the
closed set enumerates **19 names**, occupies **13 table rows**, has **14 canonical ids**, of which
**7 are defined** and **7 are emittable today**. The emitter **refuses an unregistered label**, so the
seven undefined `FD` names are **not emittable** until defined — the emitter's assertion compares
against the **defined** set, never an empty half (`phase2 D2.16`, `AMD-11`).

**What would close it:** a routed research task inside P2 that lands one row per `FD` name in
`D2.16`'s reconciliation table — definition, example, evidence, provenance — after which the count
moves and the labels become emittable. Until then the honest statement is "seven names enumerated,
zero defined".

---

## 9. Carried-unresolved operational questions

These are **named** so that "only two open items" cannot be misread as covering them
(`plan-overview.md` §9). They are not design choices; they are open operational facts.

| # | Question | Owner | Effect on the report |
|---|---|---|---|
| **1** | **Which agent owns `central-maintenance-weekly-v2`?** The row is what makes the armed-surface census read **8 or 9** (probe finding, relayed). | **NO OWNER NAMED.** `D1.13` carries it **UNRESOLVED with the candidate set**, and the plan explicitly rejects "pick the plausible agent" — *"a guess that converts a visible disagreement into a silent number"* (`decisions F.6`). | The registry's **accuracy statement must name the ambiguity**. The census cannot claim a closed count while this row is unowned. |
| **2** | **Who adjudicates a registry row that lands in `subtype = "UNCLASSIFIED"`?** | **NO OWNER NAMED in any in-tree document** — "left to the architect" (`decisions F.8`). | The escape hatch is kept (a row that fits no subtype carries `UNCLASSIFIED` **with a reason**, never forced into the nearest word). Related finding: after the errata re-type, **`S-UNSHIPPED` is an empty class** — which is itself a finding, and the vocabulary keeps the subtype for a future instance (`dark-switch-registry §2`; `decisions F.8`). |
| **3** | **The P2/P5 report-shape seam** — is P5's section-order table a second copy of the spine, and who renders the five riding blocks? | **OWNER NAMED: P2 owns the spine; P5 renders it.** The **section-order mirror** is retained but **subordinate** — where the two disagree on order, **P2 wins** (`decisions F.7`; `phase5 §15.2`). The four mechanical edits are **APPLIED**. | The report's shape changes in **one place, not two**. One residual remains: `arch §5.2`'s **R4** — the census's frozen **P2** attach row (`consolidation-map.md:332`) against every amended body's **P5**; it is surfaced, never silently overridden (`arch §5.2`, `§5.3`). |

**Also routed, and deliberately not counted above** (`plan-overview.md` §10): the per-tool schema-weight
derivation (absent from this tree); the QUERY leg's instance attribution (`phase4 D4.5`); a live probe
to discriminate instance 3's two candidate causes; the `snapshot_create_enabled` tension (the live
value decides); the two migrations (`pok_write_gate_ledger.instance_id`, `engine_runs.instance_id`);
the two cross-lane coordination actions (lane `edc5eca8` on the same ledger P4 alters — contact before
the ALTER, publish the receipt read only after its verdict; lane `31e4523e` on the shared metric-substrate
naming contract — P3 contacts it first, the family id / metric names are negotiable, the census pin
moves exactly +1 per family); and **`self-audit-02` / `self-audit-03`, whose POK bodies could not be
resolved** — five `pok_query` attempts returned other rows, and **no body is asserted** for them
(`decisions A.6`).

---

## 10. Residual risks

**Six carried.** **Attribution is uneven, and it is stated rather than implied.** The in-tree commission
brief (`_commission-brief.md`) names **exactly one** of these — the secret-free contract (`C14`,
`_commission-brief.md:223`). **RR-1, RR-2 and RR-4..RR-6 are plan-set residuals**, each sourced in its
own row: RR-1 to `phase5 G5.28` and the `decisions.md` closing note; RR-2 to `phase4 G4.1`; RR-4 to
`plan-overview.md` §7.1; RR-5 to `phase2 D5.18`/`D2.7`; RR-6 to `phase4 D4.7`. RR-1 and RR-2 arrived
with the **review commission's** residual list, which is external to this tree. *(Consolidation note:
the approver's iteration-003 report is also not in this tree, so the full six-item wording could not be
re-read; no row is presented as the approver's verbatim text, and none is labelled "the commission
names it" unless `_commission-brief.md` does.)*

| # | Risk | Why it is real | Where it stands |
|---|---|---|---|
| **RR-1** | **The gate instruments exist only as UNTRACKED working-tree files — not yet in HEAD** — so their counts are instrument-measured but not yet a *committed* instrument. | Both instruments were **run** while preparing this report: `scripts/audit/plan_pointer_check.py` reports **`42 total / 42 hold / 0 FAIL`**; `scripts/audit/plan_set_id_census.py` reports **PASS**. Neither is in `HEAD` — they and both packs (`test/packs/learning_engine_pointer_check_unit_test.sh`, `…_id_census_unit_test.sh`) show as `??` in `git status`; `plan_set_id_census.py` is the deliverable T5.15 writes (`decisions.md` closing note). **The pointer count is 42, not the 41 of the earlier hand count, and it moved for a stated reason:** the landing table gained fragments in the architect's later rounds — **AMD-11's row legitimately carries TWO fragments at `phase2-plan.md:115`**, and one is written in the italic-quoted form (`: *"…"*`), which the instrument counts and a strict `— "…"`-only reader misses. **The instrument is the authority for the count, never hand-maintenance** — `phase5 G5.28`: *"THE COUNT IS INSTRUMENT-MEASURED, NEVER HAND-MAINTAINED … this row records what it measured."* G5.28's `32 of 41 HOLD; 9 are STALE` is an **AS-OF snapshot**, superseded by the instrument's 42/42. | **Open until the instruments are committed.** The gap is now **provenance, not arithmetic**: the pointer and census counts are measured rather than re-derived, but they are not yet a committed instrument; the remaining figures in this report are still cited from the plan set, not re-executed. An unregistered pack is an unenforced gate (`plan-overview.md` §5). |
| **RR-2** | **The index build is measured only at the `10^4` fixture scale; production scale is unmeasured against the 120 s boot SLO.** | `G4.1` asserts the boot mirror's index build **under 1 s at the fixture's 10^4-row scale**, with the 120 s boot SLO as the parent budget and `CONCURRENTLY` unavailable in the boot path (`phase4 G4.1`; `AMD-4b`). **The plan set states no production row count** — that scale is **not in this tree**. | **Open.** One fixture scale is measured; any production-scale claim is an **unsourced estimate**: *if* production were ~10⁶ rows and the build were linear, that would be ~100 s — **unmeasured**, and worse-than-linear behaviour would breach the budget. The risk survives without the figure: the only measured point is `10^4`. |
| **RR-3 (brief C14)** | **Secret-free is writer-enforced by a fixture that has not yet been executed.** | The rule is enforced **by the writer**, not by a render-time filter (`phase2 D5.17`; the in-tree commission names the contract at `brief C14`, `_commission-brief.md:223`); the contract-side proof is `G2.7` ("the secret-free rule holds under a fixture carrying a fake key") and the writer-side is `G5.1` (`phase2 G2.7`; `phase5 G5.1`, `R5.4`). | **Open until the fixture runs.** The risk is not theoretical in this house: a probe worker leaked a live proxy key and the dev encryption key into a transcript (critical note `8fe271db`), and an `env`-continuation leak reached a pack transcript (key-fragment prefix `e33c34f5af42…`). |
| **RR-4** | **v1 is inert and will be read as broken.** | Dormancy is the design (`plan-overview.md` §2), and the observable residue is `SKIPPED_SHADOW` rows plus zero artifacts — which looks like failure to a reader who expected a report. It is named as the **top risk** in the plan (`plan-overview.md` §7.1). | **Mitigated by disclosure and by proof:** the counting spy (`G5.18`) plus the shadow-off attachment proof (`G5.24`), and the dormancy statement in the release note (`G5.12`). The risk is not eliminated — a reader can still skip the note. |
| **RR-5** | **The metric spine is seven placeholder slots until the review's spec is relayed.** Every slot carries the literal marker `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`, and the classifier's A–E rows carry `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` — **12 marked rows** (`phase2 D5.18`, `D2.7`). | A reader can mistake a PROVISIONAL placeholder for the review's spec — named as risk 2 in `plan-overview.md` §7. | **Partly mitigated structurally:** the markers are literal and gated (`G2.8`), and the cut rule is a **schema field**, so "which proposal was cut and why" is answerable from the artifact (`phase2 D5.18`; `overview §7.2`). The placeholders themselves remain placeholders. |
| **RR-6** | **Closure is not computable in principle for most carriers**, so the programme's headline promise ("report→action closure is MEASURED") is only partly satisfiable. | `D=0-BY-PROOF` is a structural limit: the USED stage exists for exactly one mechanism (skills) and is not computable for POK, RAG, snapshot, blueprint, project metadata, critical notes or memoir (`phase4 D4.7`; `phase2 D2.10`). | **Accepted and labelled, not fixed.** The report renders `D=0-BY-PROOF` as a **proof**, never as a measurement, and `D-UNKNOWN` (receipt side has no receipt yet) is kept distinct from `D-BY-PROOF` (not computable in principle). Closing it would require new usage tables/feedback hooks per carrier — out of v1 (`plan-overview.md` §3 OUT). |

**Adjacent risks the plan records but does not carry as residuals** (listed so the six above are not read
as the complete risk picture): the hot-path cost of the M1 sink on every LLM call (`G3.2` measures
dispatch p99 with the sink on vs off; mitigation is never-raises + non-blocking + DROP-and-COUNT,
`plan-overview.md` §7.6); two writers on one ledger (lane `edc5eca8`, `§7.5`); a second scheduler
sneaking in (`§7.4`); and the classifier's `UNKNOWN` becoming a dumping ground (`§7.7`).

---

## 11. Wording choices made while consolidating

Flagged rather than smoothed, per the commission:

1. **"Two switches" is not a plan-set phrase.** The plan set states a **four-conjunct ladder** (§6). I
   presented the ladder in full, then the two **named** switches the plan attaches to this lane
   (`ENSEMBLE_LEARNING_ENGINE_ENABLED`, `ENSEMBLE_ENGINE_ENABLED`), then `shadow_mode` as the operative
   posture gate. A reader who wants "the two switches" gets them; a reader who wants the whole gate
   gets the ladder. Nothing is hidden by the framing.
2. **"Oversized action" vs "oversized group".** The commission's shorthand is "an oversized action
   escalates". The plan's contract sizes **action groups** (`> 40 actions` in one group ⇒
   `group_exceeds_batch_cap`). §3.2 states the plan's unit and notes the shorthand.
3. **The `D5.1` route discrepancy — history, since corrected.** The canonical body and gate `G5.8`
   name `/views/reports/learning-engine/<batch_id>.json` (direct lane); the `decisions.md` mirror
   **previously** printed `/views/public/...` (passcode lane) while claiming body–ledger agreement — a
   defective mirror. Body won. The mirror has since been corrected (planner pass P19) and now names the
   direct lane and records the prior error in place. Called out in §4.1 as history, not as a live defect.
4. **Which risks are "the six".** `_commission-brief.md` names **one** of them (the secret-free
   contract, `C14`). RR-1 and RR-2 arrived with the **review commission's** residual list, which is
   external to this tree; RR-4..RR-6 are the plan set's carried residuals. The approver's full list was
   not available in this tree. If the approver's remaining items differ, the substitution is transparent
   and reversible.
5. **"Emperor's requirement 1/2".** The plan set does not number requirements; it carries the
   substance as `brief C14` (portable, secret-free, no daemon action, proposed actions only) and
   `phase2 D5.17` (names + sha256 prefixes). §1.1 and the preamble attribute them that way rather than
   inventing a requirement numbering the tree does not have.

---

## Appendix — citation index (grouped; inline citations remain the authority)

- **Contract:** reports-never-acts `brief C14` / `phase2 D2.1` / `phase5 G5.15`; value shape and
  `UNMEASURABLE` `phase2 D5.3`, `G5.4`; spine `phase2 D2.1`; secret-free `phase2 D5.17`, `G2.7`,
  `G5.1`; artifact + root extensions `phase5 D5.1`, `T5.1`; read route `phase5 D5.1`, `G5.8`; no
  passcode `phase5 D5.2`; single read `phase2 D5.10`.
- **Delivery:** four-case gate and dead-letter `phase5 D5.5`, `G5.6`; clock `D5.5`/`D5.6`; orphan
  counter `D5.5`; batch atomicity `brief C5` / `phase5 D5.26`, `T5.2`, `G5.3`, `G5.5`; disposition
  JOIN `brief C6` / `phase5 D5.8`, `D5.4`, `D5.9`; lander split `D5.4a`.
- **Receipts:** chain and the skills-only closure `phase4 D4.7`, `phase2 D2.10`; ALTER at zero new
  rows `phase4 D4.1`, `D4.4`; coverage floor `phase2 D2.15`, `phase4 D4.14`; carrier enum
  `phase4 D4.8`, `consolidation-map §2`; QUERY leg `phase4 D4.5`.
- **Cost:** 11-of-30 lower bound `phase3 D3.2`, `D3.4`, `arch §3.1`; sink `phase3 D3.3`, `AMD-5`;
  lane-hours `phase3 D3.5`; threshold `brief C13` / `phase3 D3.6`, `D3.7`, `G3.5`.
- **Switches:** rider `brief C3` / `phase5 D5.15`; key semantics and render `phase5 D5.16`, `G5.9`;
  shipped posture and dormancy proofs `phase5 §16.4`, `G5.18`, `G5.24`.
- **Ari:** prompt duty `phase5 §11.5`, `G5.10`; nest-management grant and seal checklist `§11.6`.
- **Open items:** `max_runtime_s` `arch F.1`, `decisions D.1b`, `phase5 §14 item 1`; `FD-1..7`
  `phase2 D2.16`, `AMD-11`; retention `phase5 D5.25`, `AMD-9`.
- **Carried questions:** `decisions F.6` (agent_id), `F.8` (UNCLASSIFIED owner), `F.7` +
  `phase5 §15.1` (P2/P5 seam); frozen map row `arch §5.2` R4.
- **Residual risk anchors:** gate packs `decisions.md` closing note + `phase5 G5.27`, `G5.28`; index
  scale `phase4 G4.1`, `AMD-4b`; secret fixture `phase2 G2.7`, `phase5 G5.1`.
