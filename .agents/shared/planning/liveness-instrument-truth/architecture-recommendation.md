# Architecture Recommendation — Liveness Instrument Truth

**Date:** 2026-11-28
**Worktree:** `/home/nea/ensemble-src-wt-liveness-truth` · branch `fix/liveness-instrument-truth` · base/HEAD `5cc5912f7`
**Plan set (read in full, not edited):** `research-findings.md`, `plan-overview.md`, `phase1-plan.md`, `phase2-plan.md`, `phase3-plan.md`
**Mode:** Standard Design — Council checklist scored 1–2 of 4 (code-only, reversible lane; rulings are local; every option set has a defensible winner). No council convened.
**Analyst instances (all three skills confirmed loaded; all reports adjudicated on evidence — see Appendix A):**
- **A** `2d1b54ef-5491-4c5b-885c-fb19ebbfbb86` — `system-decomposition` — Q1, Q5 ownership, residue
- **B** `370a1b0f-9547-4658-975d-ca09c5a409f0` — `structural-design` — Q2, Q4
- **C** `9060dd0d-016a-4acc-b4b4-cea360183360` — `resilience-design` — Q3, Q5 loop-safety, residual FP/FN census

**Labels used throughout:** **MEASURED** = read from code/plan at `5cc5912f7`, file:line cited. **INFERRED** = a consequence of cited code, not itself read.

---

## 0. Summary

The plan is sound in its core move — a pure, read-side truth surface plus surgical consumer fixes, fenced away from the deferred `wi-d44d10cf` authority refactor. The five open questions all resolve decisively, and none of the rulings expands the lane's scope. Two of them (Q3, Q5) surfaced plan defects that must be corrected before pins are written: the D2-12 gate-leg ↔ watchdog-leg parity map covers **five of six** gate legs and mis-maps one, and the hook's loop-safety argument as written rests on in-process state while the real loss window is *before* the enqueue. Q4 forces a structural amendment (a leaf vocabulary module, and neutral class names) that is free **now** — the module has zero references at HEAD — and expensive after implementation. Q2 is settled by a single frozen probe parameter. Q1 clears the lane to land before the central-core migration and asks the plan to say so explicitly.

---

## 1. Rulings at a glance

| Q | Ruling | Conf. | Dominant reason |
|---|---|---|---|
| **Q1(a)** | Land **P3-2b** and the **P2 W-B reconfigure now** as surgical patches. Do **not** defer to the central-core migration. | **High** | The core exists but is dormant by design and has **no instance-liveness concept**; both edits are verified single-call-site swaps, so migration is a re-point. |
| **Q1(b)** | `daemon/services/liveness_truth.py` (and the vocabulary leaf of Q4) are pure **libraries**, not services. The plan **documents the carve-out explicitly** in two places. | **High** | No loop / interval / thread / `start()`; every probe injected; writes nothing — unlike every de-facto periodic service. |
| **Q2** | **(b) SOFT dependency.** Freeze ONE injected tri-state `user_facing_root_probe` in the §7.1 signature **now**. The stamp is **not** needed for the `NEVER_DISPATCHED` class — only for `policy_exempt`'s root test. | **High** | `dispatch_intent` has **0** occurrences at HEAD; a frozen port turns the husk hand-off into a one-line caller re-point. |
| **Q3** | Wake-source convergence is **sufficient** for v1. A park-reason vocabulary is **not required and must not be minted** (schema or non-schema). | **High** | The notice that fires when a park *releases* **is** the recovery wake; a marker used as a suppressor converts a recoverable park into a permanent strand. |
| **Q4** | **Yes — forward-compatible**, via a **split**: a stdlib-only leaf `daemon/liveness_vocabulary.py` owns enum + flavor + verdict; the classifier imports it. **Rename** the two "lie" classes to neutral names. Six constraints, six pins. | **Med-High** | The leaf split is *forced* by an import contradiction already in the plan; `CLASS_1_RECONCILABLE_LIE` encodes a judgement and a consumer policy — unfit for an authority contract. |
| **Q5** | Owner = **this lane now** (P2-7) **and** an **inherent RDRS responsibility** the migration must inherit. Not owed to `wi-d44d10cf`. Loop-safety = **six pinned constraints**; the durable exactly-once key is the commission row's guarded transition. | **High** | The hook creates no new service and the dormant core cannot host it; `rowcount==1` makes double-retirement structurally impossible across restarts. |

---

## 2. Q1 — The Emperor's central polling/event core directive

### 2(a) Surgical patch now, or defer until migrated? → **Land now.**

**MEASURED facts that decide it:**

1. **The core exists and is dormant by design.** `daemon/services/engine/` (16 modules), `EngineConfig` at `daemon/config.py:3421`, wired at `daemon/api.py:4224-4340`, `CONTINUITY_JOBS` at `daemon/services/engine/estate.py:67-168`. The dormancy truth table at `daemon/config.py:3431-3445` reads verbatim: *"The shipped combination is `enabled=True` + `shadow_mode=True` + zero `USE_ENGINE` flags: **registered, observing, executing nothing**."* All 108 `USE_ENGINE` hits are tests (A, MEASURED). `estate.py:3`: "Phase 1 does not migrate a single module."
2. **The core has no instance-liveness concept.** A grep for `liveness|heartbeat|witness|waiting_children|mission_live|stale_running|zombie` over `daemon/services/engine/` returns only the engine's *self*-health atomics (`_last_tick_monotonic` / `_tick_count`, `engine.py:80/:109-124`; `engine/watchdog.py:74` "Off-loop liveness sampler for the engine"). Nothing about instances, tasks, or commissions (A, MEASURED).
3. **Both edits are genuine single-call-site swaps** — the plan's "re-point, not a rewrite" claim holds. P3-2b's edit is ONE evidence read at `daemon/services/mission_live_guard.py:538` (def `:475`), with both callers covered (`:472` wrapper, `:671` `to_thread`). The W-B reconfigure is the helper at `daemon/services/waiting_children_watchdog.py:1624` plus ONE invocation at `:2002` (result consumed `:2007`). (A, MEASURED.)
4. **Deferral has a named cost.** A1 (dead Leg 1) and A4 (frozen recency) stay live; F-REVIVE's R-C1 explicitly *hands* this lane the W-B gate + `mission_live_guard` + the frozen `last_activity_at` (plan-overview §13.1). Deferring would refuse a handoff.

**Ruling.** The directive's operative clause is *new services → central core*. This lane creates **no** new service (Q1(b)); it changes *what three existing services read and count*, each at one named call site. The literal reading ("updating an old service = migrate it") would make a correctness fix conditional on an unreleased, dormant core — contradicting the same Emperor directive's other clause ("the job/task system needs very stable; false positive or false negative both is bad"). The directive is honored by: (i) the single-call-site property, (ii) an explicit migration seam per task (table below), (iii) reporting core-related gaps upward (§7.3).

**Assumption that would flip it:** if the Emperor intends the directive as a hard *sequencing* gate (no edits to legacy services until migrated), then defer — but that must be said explicitly, because it leaves a known false-positive/false-negative instrument in production indefinitely.

**Migration seam (one row per task — the re-point the core work item inherits):**

| Task | Current home | Re-point to the core |
|---|---|---|
| P2-1 … P2-5 | watchdog legs / W-B / carrier / ratchet / tick stats (`waiting_children_watchdog.py` loop `:2868-2939`) | engine job `waiting-children-watchdog` (`estate.py:150-157`); probes stay library reads; stats → engine job metrics |
| P2-6 | gate reader `child_reports.py:2953-2993` | **not periodic** — a library predicate swap; no core registration |
| P2-7 | RDRS lane 7 hook (`report_delivery_recovery.py:3621` / `:3672`) | engine job `report-delivery-recovery` (`estate.py:84-93`); the hook is an **inherited behaviour**, not a re-point (Q5) |
| P3-1, P3-2, P3-2b | `mission_live_guard.py` seam / anchor / evidence | **not periodic** — the guard stays a shared library consumed by migrated jobs |
| P3-3 | `stale_running_sweep.py:456-488` | **needs a NEW `CONTINUITY_JOBS` row** — the sweep is absent from `estate.py:67-168` today (only `stale-pause` is registered, `:142-149`) → reported upward (§7.3) |

### 2(b) Is `liveness_truth.py` a library? → **Yes. Document the carve-out.**

**MEASURED.** The de-facto definition of a periodic service in this repo is *own loop + interval + thread/task + `start()`*: watchdog asyncio loop `waiting_children_watchdog.py:2868-2939`; stale sweep `start()` `:456` + `create_task` `:459` + `sleep` `:487`; RDRS `start()` `:934-956` with `threading.Thread(daemon=True)`. `liveness_truth.py` has none of these by contract: stdlib-only imports (phase1-plan P1-1 `:46-49`), pure/deterministic, every probe an injected callable, never raises, writes nothing (plan-overview §7.1 constraints 1-4). It has **zero** references at HEAD (B, MEASURED).

**Ruling.** The directive's clause "new services go under the central core" does not apply. The plan should carry that explicitly, in **two places**, so a future reader does not "migrate `liveness_truth` to the core":

- **plan-overview §2.3**, immediately after the directive blockquote — add:
  > *"Scope note (Architect ruling Q1(b), 2026-11-28): `daemon/services/liveness_truth.py` and its vocabulary leaf `daemon/liveness_vocabulary.py` are pure read-side **libraries** — no loop, no interval, no thread, no `start()`, every probe injected, nothing written. They are not periodic services and have no execution model; the central-core directive ('new services go under the central core') does not apply to them. Their **consumers** — the watchdog, the stale-running sweep, RDRS lane 7 — are services and remain on the migration path; each fix in this lane sits at a single named call site so that migration is a re-point (table in §2.3)."*
- **phase1-plan §1** — add constraint **C-8**: *"Library, not service: the module registers no job, starts no loop, owns no timer, and is never listed in `CONTINUITY_JOBS`. Its consumers are."*

**One wording correction rides with this (B, MEASURED):** phase1-plan P1-1 says the module is "stdlib only", but P1-3's `read_non_terminal_instance_ids` *must* import `daemon.constants.TERMINAL_INSTANCE_STATUSES` (`daemon/constants.py:1061-1066`) and lives in the same module. The correct statement of LTC-01 is **"no `daemon.repositories.*` / `daemon.services.*` import"** (what the pin actually asserts). "Stdlib only" is true only of the **leaf** (Q4).

---

## 3. Q2 — The husk lane's Gate-0 intent stamp → **(b) SOFT dependency**

**MEASURED facts:**

- `dispatch_intent` occurs **0 times** in the whole tree at `5cc5912f7`, including this plan set (B). The stamp is a symbol that does not exist.
- `daemon/services/liveness_truth.py` does not exist and has **0** references in `daemon/` + `tests/` (B) — freezing a parameter now costs nothing.
- The precedence-2 `NEVER_DISPATCHED` row requires only **I1 + I6** (plan-overview §8.3); `policy_exempt`'s root test is a *post-classification* derivation (§8.5). The stamp bears **only** on the latter.
- **An in-tree divergence already exists** (B, MEASURED; verified by the architect — Appendix A): `daemon/tools/instance_read.py:1683-1712` (`_husk_flagged_rows`) states verbatim: *"the detector NEVER calls `filter_never_dispatched_ids`: that method's `idle ∧ version == 1` conjuncts are a STATE signature, not an evidence signature, and would silently false-negative a `running`/`version>1` evidence-free row."* So the repo already carries **two** readings of "never dispatched".

**Ruling — (b), in this exact shape.** Add ONE frozen, injected, tri-state probe to the §7.1 signature **before implementation**:

```python
UserFacingRootProbe = Callable[[str], bool | None]
#   arg : instance_id — same shape as every other §7.1 fact-probe.
#   True  : AUTHORITATIVE — this instance IS a user-facing root.
#   False : AUTHORITATIVE — it is NOT.
#   None  : NO STAMP PRESENT ⇒ the classifier applies its STRUCTURAL fallback
#           (parent_id empty AND source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT —
#            the husk's Gate-0 order verbatim, plan-overview §8.5).
#   RAISE : FAULT ⇒ policy_exempt=False (an exemption can never be PROVEN from a
#           failed read); fault token recorded in `reasons`. The CLASS is
#           unaffected — this probe is in NO candidate's required-input set.
#   Consulted ONLY for klass == status_claim_refuted AND flavor == "completed_latest".
def classify_instance_liveness(..., user_facing_root_probe: UserFacingRootProbe | None = None, ...)
```

**Why (b) and not (a) or (c):**

- **(a) HARD dependency — REJECT.** It couples an un-landable lane to an unmerged schema addition that does not exist, and it violates the pure-classifier constraint (§7.1: every fact is an injected probe, never a column read).
- **(c) IGNORE — REJECT as a degraded (b).** It is correct for v1 behaviour but *forces a classifier-body edit later* — a rewrite of a signature §7.1 calls FINAL — when the husk lands. (b) makes the hand-off a **one-line caller-side wiring** of an adapter the husk owns:
  ```python
  def _stamp_backed_root_probe(iid: str) -> bool | None:
      stamp = _read_husk_stamp(iid)   # the husk's reader, its home, its key
      return None if stamp is None else bool(stamp)
  ```
- **The port speaks "is this a user-facing root?", not "what was the dispatch intent."** If the husk's stamp means *intent* rather than *root-ness*, the mismatch is absorbed **in the adapter**, never in the vocabulary (B, INFERRED — the stamp's semantics are unknown until the husk lands).

**Two constraints that ride with the ruling:**

1. **The classifier YIELDS on the predicate, by call-site re-point, never by re-implementation.** Today it calls the canonical bulk API `filter_never_dispatched_ids` (F-HUSK; LTC-18). When the husk lands its `never_dispatched_state_expr` — whether composed *into* that method or landed beside it — the call site changes by at most one line. The `witnesses` map should record **which** predicate was consulted (`"never_dispatched_predicate": "filter_never_dispatched_ids"`) so the two-population divergence is *visible*, not inferred. The class is a **diagnostic**; the husk owns the **operational** predicate.
2. **Three `policy_exempt` guards, one definition (§8.5).** The probe result feeds the existing structural derivation; it does not add a second exemption path. Pins LTC-13…LTC-16 stay as written; add **LTC-23**: *probe `None` ⇒ structural fallback; probe `False` ⇒ `policy_exempt=False` even for a structurally-root-shaped row; probe raise ⇒ `policy_exempt=False`, class unchanged.*

---

## 4. Q3 — Park-reason vocabulary → **Not required in v1; convergence is sufficient; do not mint one**

**Ruled by failure-path walk, not preference (C, MEASURED unless noted).**

### 4.1 The false-positive side (gate-driven park)

After P2, walk both notice paths for a WC parent parked by `_root_completion_gate` (the downgrade at `child_reports.py:6062-6095`):

| Gate leg (blocks the publish) | Watchdog leg after P2 | Parity | Residual? |
|---|---|---|---|
| bus pending `child_reports.py:3060-3062` | Leg 4 bus (`evaluate_mission_live`, `bus_pending_count`) `watchdog:1304` | **ALIGNED** | — |
| mission `:3113-3117` | Leg 5 → shared predicate `:1588-1620` (P2-2) | **ALIGNED by construction** | R-4 narrowing ⇒ *more* notices; pinned F2-B(b) |
| tree-liveness `:3161-3176` | Leg 4 descendants `:1304` | **ALIGNED** | P3's witness anchor moves both sides together |
| pending_count `:3190-3198` (msg READY/PROCESSING/RETRYING) | Leg 1 (task PENDING/RUNNING) `:1357-1381` | **APPROXIMATE** — different row types and status sets | notice may fire ⇒ **benign true positive** (the stuck message needs the wake) |
| **obligations `:3243-3270`** (LEG 6, subtree-scoped, **FAIL-CLOSED**) | **NONE** — Leg 3 is *parent-only* (`_leg_open_report_obligation(parent_id)` → `has_open_obligation_for_parent`, `watchdog:1568-1584`) | **NO PARITY ROW** | **RESIDUAL FP** — see 4.3 |
| freshness `:3266-3267` | (D2-12 says "Leg 3" — **wrong fact**) | **MIS-MAPPED** | none — the wake is the *remedy* (the parent owes a response) |

Four of six legs have a parity leg; the notice is suppressed **while the block holds**. That is exactly the suppression a park-reason marker would provide — without a marker.

### 4.2 Why a marker is harmful, not merely unnecessary

**Q3-7 (the decisive row).** When the block *releases* (e.g. the last commission is retired), Leg 5 no longer holds → the wedge notice fires → `enqueue_message` flips `WC→RUNNING` (`daemon/services/instance_messaging.py:2950-2952`) → the root re-evaluates. **That re-notice IS the recovery wake.** A park-reason marker used as a *suppressor* would silence it and convert a recoverable park into a **permanent strand**. A marker is only ever safe as an *additional* leg — and an additional leg is what wake-source convergence already is.

### 4.3 Residuals the convergence does not close (named, not schema requests)

- **🔴→🟡 The LEG 6 parity gap.** A root parked *only* by `outstanding_report_obligations` (subtree-scoped, FAIL-CLOSED, `child_reports.py:3243-3270`; counter at `manager.py:15035-15060`) has no watchdog counterpart ⇒ a wedge notice can fire on a legitimately-parked root (low harm: the wake is benign; the cost is episode churn / hourly re-notice). **Not closable by a park-reason marker.** Ruling: record as **R-14** (a named residual) + a pin fixture that makes it visible; adding a 6th watchdog wake leg is a **candidate P2 follow-up**, not v1 — it needs the subtree-scoped counter and a fail-closed polarity decision, which F-CORE reserves for the authority. → **Decisions Pending #2.**
- **D2-12 must be corrected before F2-C pins are written**, or the pins will freeze the gap: 6 rows (not 5); "freshness → Leg 3" is wrong (Leg 3 = parent-only report obligation); add the obligations row as "no counterpart — named residual R-14".
- **Three false-negative classes survive v1** — none closed by a marker: Leg 1 holds on a **PENDING-but-unclaimable** task (claim-gate shape, `task/repository.py:2430-2460`); Leg 4 holds on a **husk descendant** (a never-dispatched RUNNING member; F-HUSK owns the predicate, the watchdog does not consult it); Leg 3 holds on a **stuck PENDING/DEFERRED** obligation. The P1 classifier *labels* the husk descendant `NEVER_DISPATCHED`; Leg 4 does not consume it (a follow-up seam, not v1).

### 4.4 Exact text the plan should carry (plan-overview §14 Q3 + O13)

> *"v1 records the wedge-notice suppression mechanism as WAKE-SOURCE CONVERGENCE, not a park-reason field: a gate-driven park is suppressed exactly while its blocking leg has a parity leg in the watchdog, and the notice fires again the moment the block releases — that re-notice IS the recovery wake, so a park-reason marker would convert a recoverable park into a permanent strand. A park-reason vocabulary is therefore NOT required in v1 and is NOT to be minted on any surface (`instances.metadata`, `message_queue.metadata`, `report_injections.deferred_reason`, log-only). The one residual the convergence does not close is the gate's `outstanding_report_obligations` leg (LEG 6), which has no watchdog counterpart; it is recorded as R-14 — a named follow-up, not a schema request. If a future change needs to distinguish park reasons, it must carry a liveness qualifier — a stale park reason must never suppress a notice."*

---

## 5. Q4 — Class vocabulary inside `wi-d44d10cf`'s authority contract → **Forward-compatible, by split + rename**

### 5.1 Ruling

**Design the vocabulary to be ADOPTED, not replaced.** Concretely:

1. **Split into a leaf.** `daemon/liveness_vocabulary.py` — flat at the daemon root, sibling of `daemon/constants.py` — owns `LivenessClass`, `LIVENESS_CLASS_VALUES`, the frozen flavor-token tuples, the reason-token constants, and `LivenessVerdict`. It imports **nothing** from `daemon.*`. `daemon/services/liveness_truth.py` keeps the classifier, the drift sink and the fleet reader, and imports the leaf. A future `MissionCompletionAuthority` imports the leaf; the leaf imports neither ⇒ **no cycle is possible in either direction**. Repositories import neither (the drift sink is wired *by the caller* — phase1-plan `:104-106`). Precedent: `daemon/constants.py` is the established low-layer leaf and documents the exact cycle hazard at `:1072-1075`.
2. **The split is forced, not stylistic** (B, MEASURED). The classifier module *cannot* be stdlib-only — P1-3 mandates a `daemon.constants` import in the same module (see §2(b) correction) — while a vocabulary that a repository-tier or authority-tier consumer may import must be. Two modules, two import budgets.
3. **Rename to neutral names.** `CLASS_1_RECONCILABLE_LIE → status_claim_refuted`; `CLASS_2_CARRIER_MINTING_FAILURE → delivery_carrier_absent`. §8.1's own one-line meanings already say *"the status claims active work but the durable evidence says terminal"* / *"nothing can deliver to it."* The "lie" judgement and the "reconcilable" policy become **reason tokens** (the pattern §8.5 already uses for `completed_not_landed_child`). `class_1`/`class_2` are positional placeholders. **Do it before implementation**: it touches plan-overview §7.1/§8.1/§8.3/§8.5, phase1-plan P1-1/P1-2, phase3-plan D3.7/P3-3, and LTC-02/04/17 — a plan amendment now; a breaking change to a frozen signature + a re-verified pin family later.
4. **`flavor` is a frozen shared contract** (the husk reads `completed_latest` / `failed_or_cancelled_latest` — §13.2 ask 3; the sweep keys on `klass` — D3.7). Flavors do **not** change in the rename.

```mermaid
flowchart TD
    L["daemon/liveness_vocabulary.py<br/>LEAF — stdlib only, imports nothing from daemon.*"]
    T["daemon/services/liveness_truth.py<br/>classifier + drift sink + fleet reader"]
    A["daemon/services/mission_completion_authority.py<br/>FUTURE — wi-d44d10cf, Emperor-gated"]
    R["daemon/repositories/*<br/>never import either"]
    T -->|imports| L
    A -.->|imports, later| L
    R -.->|never| L
    R -.->|never| T
```

### 5.2 The six constraints (what "adoptable" means)

| # | Constraint | Why |
|---|---|---|
| C-1 | The vocabulary encodes **no gate polarity, no block reasons, no consumer policy**. `policy_exempt` is *derived* (§8.5), never a class member. | F-CORE freezes per-leg polarity; the gate's and the watchdog's polarity on the *same* leg is opposite in three places (bus, mission, obligations). The authority's "declared per-leg polarity" is the only place that divergence may live. |
| C-2 | Every class has a **durable core**; non-durable inputs are **additive-only toward `alive_executing`** and never establish a negative class. | §8.2 trust rule; makes the authority's durable-only reading a **coarsening, never a contradiction**. |
| C-3 | **Total over non-terminal instances**; `unknown` is the only residual, and its scope is stated as *"no liveness-relevant candidate matched"* — **not** "evidence unavailable". | Three measured shapes have no class today (message_queue `pending_count`; armed job watch; live-delivery-with-stale-heartbeat). The adoption contract must say so, or they become the authority's silent UNKNOWN. |
| C-4 | A leg's **UNKNOWN maps to our `unknown`, never to a negative class**. | The gate fails open on a fault (proceeds); we must *withhold*, not conclude. |
| C-5 | **Import direction:** leaf ← classifier, leaf ← authority; repositories import neither. | Cycle-freedom by construction (diagram above). |
| C-6 | The **leg → class table is frozen as a pin**, so a polarity change on either side must edit the table. | D2-12 already omitted one leg and mis-mapped one *in prose*; prose is not evidence. |

**Per-class durable core (C-2):**

| Class (neutral name) | DURABLE CORE (must hold) | NON-DURABLE GUARD (may only add) |
|---|---|---|
| `paused` | I1 `status == paused` | — |
| `never_dispatched` | I6 — `filter_never_dispatched_ids` (`instance/repository.py:1007-1107`): `idle ∧ version=1 ∧ ¬∃msg ∧ ¬∃task` | — |
| `alive_executing` | I2 ∧ I3 (live task row ∧ fresh **live** heartbeat) | I8 `has_live_graph_task` True — **positive-only** |
| `waiting_legitimate` | I5 ∨ I10 (bus/report) ∨ (I7 ≥ 1 live non-ghost descendant) | — |
| `status_claim_refuted` | I1 `status ∈ {running, waiting_children, queued}` ∧ latest terminal witness ∈ {completed, failed, cancelled} | ¬`alive_executing` (which may rest on I8) |
| `delivery_carrier_absent` | I1 `status == running` ∧ I2 empty ∧ no final report ∧ an obligation whose Task row is missing | I8 False (redundant for durability; never load-bearing alone) |
| `unknown` | residual — no eligible-and-true candidate | — |

**Leg → class mapping (6 gate legs + 5 wake legs — the frozen table of C-6):**

| Gate leg (`child_reports.py`) | Polarity | Our class | Our fault behaviour |
|---|---|---|---|
| L1 bus `:3057` | fail-OPEN | `waiting_legitimate` / `bus_obligation` | disjunct ineligible ⇒ `unknown` if nothing else |
| L2 mission `:3113` | fail-OPEN (`-1` ⇒ proceed) | `waiting_legitimate` / `mission_commission` | I5 `None` ⇒ ineligible ⇒ `unknown` |
| L3 tree-liveness `:3164` | guard exception fail-OPEN; member-probe-error ⇒ **HOLD** | `waiting_legitimate` / `live_descendants` | `verdict.error` ⇒ `unknown`, never negative |
| L4 pending_count `:3190` | raises ⇒ caller-wrap fail-OPEN | **no class** (message_queue rows are not task rows) — C-3 gap | — |
| L5 obligations (LEG 6) `:3243` | **fail-CLOSED** (HOLD) | `waiting_legitimate` / `report_obligation` | I9 ineligible ⇒ `delivery_carrier_absent` ineligible ⇒ `unknown` — *opposite* of the gate's HOLD on the same leg |
| L6 freshness `:3266` | best-effort empty | none (I4 is the *witness* anchor) | — |

| Wake leg (`watchdog:1203-1207`) | Our class | UNKNOWN routing |
|---|---|---|
| `live_delivery_task` | `alive_executing` **only** with a fresh live heartbeat; live row + stale heartbeat ⇒ no class (C-3 gap) | P2-1 makes a missing probe `None` ⇒ `unknown` |
| `armed_job_watch` | **no class** (not in I2/I5/I7/I10) — C-3 gap | raise ⇒ `unknown` |
| `open_report_obligation` | `waiting_legitimate` / `report_obligation` | raise ⇒ `unknown` |
| `resumable_descendant` | `waiting_legitimate` / `live_descendants` | `verdict.error` ⇒ `unknown` |
| `unsettled_mission_commission` | `waiting_legitimate` / `mission_commission` | raise / `None` ⇒ `unknown` (P2-2) |

### 5.3 Pins to add (beyond LTC-02)

**PIN-1** leaf imports nothing from `daemon.*` (AST over the package — complements LTC-01). **PIN-2** partition totality: every fixture yields exactly one class ∈ `LIVENESS_CLASS_VALUES`, `unknown` the only residual, no two candidates eligible-and-true (generalises LTC-04/05). **PIN-3** durable core: no class concluded from a non-durable probe alone (generalises LTC-17). **PIN-4** no policy: the enum/flavor surface carries no consumer-policy token; `policy_exempt` not derivable from any class member alone. **PIN-5** taxonomy parity: the classifier's chat-source mirror ≡ `CHAT_SOURCE_TYPES` ≡ `USER_ORIGIN_CHAT_SOURCE_TYPES` (extends `tests/test_instance_source_filter.py:201`) — three equal copies exist today (`repositories/instance/repository.py:1355`, `tools/upgrade_journal.py:5426`, `tools/instance.py:3480`); the classifier's structural mirror would be the fourth. **PIN-6** the cross-consumer polarity table (above) frozen.

---

## 6. Q5 — RDRS re-evaluation hook: ownership and loop-safety

### 6.1 Ownership → **This lane builds it now; the plan declares it an inherent RDRS responsibility the migration inherits; not owed to `wi-d44d10cf`.**

**Consistency with Q1(a) (A).** Both are surgical edits to an existing service at a single call site. The hook differs in one property: it introduces a **new outbound side effect** — the *second* direct `enqueue_message` in RDRS (the first, `:1528`, is the sanctioned stuck-wake exception at `:121-134`) with a **new** source constant `system:mission-settled`. That property is exactly why it must be carried as an **inherited behaviour** in the migration spec rather than left as an incidental edit: a migration that re-points lane 7 and forgets the hook re-opens the parked-root wedge. It is **not** a `wi-d44d10cf` question: the hook is a *wake*, not a status write (F-CORE forbids a terminal writer; the hook does not write `instances.status` — the messaging service's auto-resume does, `instance_messaging.py:2950-2952`), and the dormant core has no commission concept to host it.

### 6.2 Loop-safety → six pinned constraints (under F2-G / R-6)

**MEASURED unless noted (C).**

| # | Constraint | Why it is load-bearing |
|---|---|---|
| **LS-1** | **Idempotency key = the commission row's guarded transition.** `transition_commission_state` is `UPDATE … WHERE state='outstanding'`; `rowcount==1` ⇒ this actor retired it (`report_delivery_recovery.py:3621`, `:3700`). A retired commission is never re-admitted by `find_outstanding_commissions`. | This is the **durable, cross-process, cross-restart** exactly-once gate. ≤ 1 wake per commission, by construction. The per-`commission_id` **in-memory** set is belt-and-braces (it dies with the process) — the plan must say which one carries the property. |
| **LS-2** | **Per-anchor in-flight guard, never global.** | A global guard silently drops a concurrent retirement for a *different* anchor (Q5-4). Re-entrancy is structurally impossible anyway — the wake's turn runs on a worker thread, not in the hook's stack — so the guard protects only the enqueue → consumed window. |
| **LS-3** | **Enforce-only placement.** The hook must require `source == "enforce"` (or sit inside the existing `if enforcing:` blocks at `:3606` / `:3688`). | The boolean adapter erases "settled" from "ladder OFF": `anchor_has_unsettled_commission` returns `False` for **both** (`mission_record_reads.py:239-290`; ladder `mission_record_service.py:241-265`). A `dry`/mid-pass flip would read as "settled" and fire a spurious wake. Today both edges are already inside `if enforcing:` — the plan must **pin** that placement so the hook inherits it. |
| **LS-4** | **The real race is BEFORE the enqueue; name the backstop.** Nothing is atomic across the retirement commit and the enqueue commit. The enqueue itself **is** durable in one transaction (`instance_messaging.py:3119` — MessageQueue + Task + `WC→RUNNING`, then `commit`). | A crash in the window strands the anchor with no wake. The **durable backstop is the watchdog's wedge notice** (fires when the block releases and no wake source exists) — reachable *only because* P2-4's ratchet clearing restores it. The plan must name it; no status write may substitute (F-CORE). A "settled-but-never-woken" recovery trigger is a possible follow-up, not v1. |
| **LS-5** | **Timeout caught and counted, never propagated.** The `run_coroutine_threadsafe(...).result(timeout=8.0)` bridge (RDRS pattern `:1523-1540`). | A slow DB must not kill the sweep thread; a lost enqueue that tick falls back to LS-4. |
| **LS-6** | **Benign extras are accepted and counted.** Retiring an *advisory* commission (excluded from the count, RF AC-3) may read as "settled" and fire one extra wake. | Harmless; counting it keeps the hook's behaviour observable (P2-5). |

**The cycle question answered plainly:** re-evaluate → wake → root turn → child reports → a commission retired → re-evaluate is **reachable only through distinct, individually guarded retirements**. Each step consumes a different `outstanding` row; no row retires twice. The in-flight guard is therefore **belt-and-braces**, and the plan should stop presenting it as the loop-safety mechanism.

---

## 7. What the local fixes can and cannot close

### 7.1 Closed locally by P1–P3

| Root cause | Closed by |
|---|---|
| **A1** dead Leg 1 (duck-type `getattr(...,None)→False`, `watchdog:1370-1374`) | P1-4 restore + P2-1 REQUIRED probe (absent ⇒ UNKNOWN) |
| **A2** reader divergence + the second fail-open duck-type (`child_reports.py:2953-2993`) | P1-8 one predicate + P2-2 / P2-6 |
| **A3** ratchet never clears; wedge ticks invisible (`:1009-1046`, `:2739`) | P2-4 clearing rule + P2-5 observability |
| **A4** frozen `instances.last_activity_at` (`mission_live_guard.py:884-885/932/945-949`) | P3-2 / P3-3 witness anchor + P3-2b heartbeat evidence |
| Dead resume-failure write (`manager.py:17077-17085`) | P3-4 |
| Finished-by-fact W-B suppression (`watchdog:1745`; status-filterless SQL `task/repository.py:2897-2917`) | P2-3 |

### 7.2 Cannot close — fenced (surfaced, not fixed)

| Item | Symptom | Cause | Blocking fence | Truth-surface visibility |
|---|---|---|---|---|
| Single terminal authority (RC-1) | Root stays RUNNING after failure/completion | `error_reporting.py:505-508` root skip; drift logged but never written (`task/repository.py:3323-3344`) | **F-CORE** | `status_claim_refuted` + P1-7 WARNING — visible, not fixed |
| Seam E root skip | Parentless failure never flips status | `error_reporting.py:505-508` | **F-HUSK** | `status_claim_refuted` / `unknown` |
| B1 revive asymmetry | Delivered-report child cannot terminalize (`idempotency_skip`) | `child_reports.py:4677-4705` | **F-REVIVE** | `unknown` (a final report exists ⇒ `delivery_carrier_absent` ineligible) |
| Gate-vs-display divergence | Display says idle, gate says busy | gate `mission_record/repository.py:401-452` vs Leg 5 `:137-166`, polarity frozen | **F-CORE** | The surface's purpose (Q4) |
| Per-process graph-task blind spot | Cross-process live task invisible | `manager.py:7384/7425-7427` | none (in-memory map) | Made UNKNOWN-safe: positive-only corroboration (OQ-1) |

### 7.3 Cannot close in v1 — named residuals + upward report (Emperor: *"any related root cause must be reported"*)

| # | Residual | Direction | Cause | Disposition |
|---|---|---|---|---|
| R-14 | LEG 6 obligation-leg parity gap | FP | `child_reports.py:3243-3270` has no watchdog counterpart | Named residual + visible pin; matching leg = candidate follow-up (§4.3) |
| R-4 | Leg-5 tree → anchor narrowing | FP | `watchdog:1588-1620` tree scan removed (D2-4) | Design decision OQ-2; pinned F2-B(b) |
| — | Leg 1 PENDING-unclaimable / Leg 4 husk descendant / Leg 3 stuck obligation | FN | `watchdog:1357-1381`, `:1304`, `:1567-1583` | Three FN classes; none closed by a marker; husk-descendant case is a follow-up seam on Leg 4 |
| — | Hung-but-heartbeating child suppresses the hang notice | FN | `watchdog:2027-2033` | F-REVIVE R-C4/R-C5 (routed) |
| — | Pre-enqueue lost-wake window | STRAND | `report_delivery_recovery.py:3621` → `:1523-1540` | Backstop = wedge notice (LS-4) |
| — | pending_count parity is approximate | FP (benign) | msg READY/PROCESSING/RETRYING vs task PENDING/RUNNING | Accepted true positive |

**Reported upward (core-lane / Emperor):**
1. **`stale-running-sweep` is absent from `CONTINUITY_JOBS`** (`estate.py:67-168` registers only `stale-pause`, `:142-149`). The migration work item needs a new continuity row + `execute_fn` + deadline for it.
2. **The central core has no instance-liveness concept.** The migration must decide where liveness predicates live; this recommendation's answer is: in the **library** (Q4 leaf), consumed by engine jobs — never inside the core.
3. **Two in-tree readings of "never dispatched"** — `filter_never_dispatched_ids` (state signature) vs `_husk_flagged_rows` (evidence signature, `instance_read.py:1697-1701`). The classifier yields to the husk by call-site re-point (Q2); the divergence itself is the husk lane's to resolve.
4. **The LEG 6 parity gap** (R-14) and the **D2-12 map corrections** (§4.3).

---

## 8. Plan corrections handed to the planner (NOT applied by this document)

| # | Where | Correction | Source |
|---|---|---|---|
| P-1 | phase2-plan D2-12 | 6 rows, not 5; "freshness → Leg 3" is wrong (Leg 3 = parent-only report obligation); add the obligations row as "no counterpart — R-14" | C (MEASURED `:3060/3113/3161/3190/3243/3266`; `watchdog:1568-1584`) |
| P-2 | plan-overview §7.1 / phase1-plan P1-1 | Add `user_facing_root_probe` (Q2) **before implementation**; state LTC-01 as "no `daemon.repositories`/`daemon.services` import", not "stdlib only" | B |
| P-3 | plan-overview §5.2 (ownership) | Add `daemon/liveness_vocabulary.py` (NEW, **P1-owned**) to the frozen table; move enum/flavor/reason tokens/`LivenessVerdict` into it | B (Q4) |
| P-4 | plan-overview §7.1/§8.1/§8.3/§8.5; phase1-plan P1-1/P1-2; phase3-plan D3.7/P3-3; LTC-02/04/17 | Rename `CLASS_1_RECONCILABLE_LIE → status_claim_refuted`, `CLASS_2_CARRIER_MINTING_FAILURE → delivery_carrier_absent`; judgement → reason token; flavors unchanged | B (Q4) |
| P-5 | phase1-plan P1-2 candidate table | `instance_repository.get` returns an ORM `Instance` (`repositories/instance/repository.py:650`) ⇒ `row.status`, not `row["status"]`; `source_type` is **not a column** — it is `instance_metadata["source_type"]` (JSON column `metadata`, `models.py:64-67`; read `(row.instance_metadata or {})`), with the `isinstance(source_type, str)` fail-closed check (`tools/instance.py:3513-3514`) | B (MEASURED) |
| P-6 | phase1-plan P1-2 / research-findings §6 | `CHAT_SOURCE_TYPES_FOR_ROOT` is `daemon/tools/instance.py:3480`, not `repositories/instance/repository.py:1355` (that line is `CHAT_SOURCE_TYPES`) | B (MEASURED) |
| P-7 | plan-overview §2.3 + phase1-plan §1 | The library carve-out text (Q1(b)) — two places | A |
| P-8 | plan-overview §14 Q3 + O13 | The wake-source-convergence text (§4.4) + R-14 | C |
| P-9 | phase2-plan D2-9/D2-10 + R-6 | LS-1…LS-6: durable key = rowcount==1; per-anchor guard; enforce-only; pre-enqueue window + wedge-notice backstop; timeout counted; advisory extras counted | C |
| P-10 | plan-overview §9 / consumer map | Add pins LTC-23 (root-probe tri-state) and PIN-1…PIN-6 (§5.3) | B |
| P-11 | phase1-plan P1-9a | Record `witnesses["never_dispatched_predicate"]` so the two-population divergence is visible | B + architect |

---

## 9. Approach comparison (five axes)

| Q | Approach | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|---|
| Q1(a) | **A. Surgical now + migration seam** | Low | n/a (no load change) | Medium (two execution models coexist until migration) | Medium (A1/A4 fixed now; no dependency on a dormant core) | Low | **A** |
| Q1(a) | B. Defer until migrated | High (blocks on an unreleased core; P2/P3 cannot land) | n/a | Low (defects persist; migration must re-discover them) | **High** (false notices + invisible stalls stay live; R-C1 handoff refused) | High | — |
| Q1(b) | Document the carve-out (2 places) | Trivial | — | High | Low | Trivial | **Yes** |
| Q1(b) | Leave implicit | Trivial | — | Low (invites a future "migrate the library" mistake) | Medium | — | — |
| Q2 | (a) Hard dependency | — | — | — | **High** (un-landable; violates the pure-classifier constraint) | — | REJECT |
| Q2 | **(b) Soft — frozen injected probe** | Low | — | High (hand-off = one caller line) | Low | Trivial (0 refs at HEAD) | **(b)** |
| Q2 | (c) Ignore in v1 | Low now | — | Low (body edit later on a FINAL signature) | Medium | Low now / rewrite later | — |
| Q3 | Schema park-reason marker | — | — | — | — | — | Forbidden (F-CORE) |
| Q3 | Non-schema marker (`instances.metadata` etc.) | Low | — | Medium | **High** (suppresses the recovery wake ⇒ strand) | Medium | REJECT |
| Q3 | **Wake-source convergence only** | Low | — | High | Low-Med (named residuals R-14 + 3 FN classes) | Low | **Yes** |
| Q4 | Diagnostic-only (single module, "lie" names) | Low | — | Medium | Medium (authority must *replace*; judgement names leak into a contract) | Low | — |
| Q4 | **Adopt-compatible: leaf split + rename** | Low-Med | — | High | Low | Low-Med (a plan amendment before implementation) | **Yes** |
| Q5 | **This lane now + inherent RDRS responsibility** | Low | — | High | Low (six pinned constraints) | Low | **Yes** |
| Q5 | Defer to the RDRS migration | Medium | — | Medium | High (parked-root wedge persists until an unscheduled migration) | Medium | — |
| Q5 | Owe to `wi-d44d10cf` | High | — | Low | High (Emperor-gated; indefinite; not an authority question) | High | — |

---

## 10. Risks

- 🔴 **D2-12's parity map freezes a gap if pins are written before P-1 lands** — the LEG 6 obligation leg has no watchdog counterpart; one of six rows is mis-mapped. Correct the map *first*.
- 🔴 **The hook's loop-safety argument as written rests on in-process state** and misses the pre-enqueue crash window (LS-1, LS-4). Without the wedge-notice backstop named, a lost wake is a silent strand.
- 🔴 **The husk stamp has no carrier and no agreed semantics** (0 occurrences at HEAD). The port must speak "root decision", not "intent"; the adapter is the designated absorber.
- 🔴 **The rename must precede implementation** — after the module exists it is a breaking change to a FINAL signature plus a re-verified pin family.
- 🟡 **Two in-tree readings of "never dispatched"** — the classifier yields by call-site re-point; the divergence is the husk lane's to resolve. Record the predicate consulted in `witnesses`.
- 🟡 **R-14** (obligation-leg FP) and **three FN classes** survive v1 — named, visible, not fixed.
- 🟡 **P-5/P-6 are implementation traps** — `row["status"]` on an ORM row and `source_type` read as a column would both fail at runtime; the plan text currently carries both.
- 🟡 **The leaf split adds a P1-owned file to the frozen ownership table** (REJECT-grade to violate) — a plan edit, not a code edit.
- 🟢 **Tick observability (P2-5)** makes every suppression direction visible once the unknown / no-evidence / deduped counts reach the loop log.

---

## 11. Decisions Pending (planner / leader)

1. **The rename (P-4).** Recommendation: **yes, now.** It touches five plan sections and four pins while the module still has zero references. If the planner prefers to keep `CLASS_1`/`CLASS_2` as *aliases* during v1, the enum values must still be the neutral strings (values are the contract; names are Python-side).
2. **R-14 — the LEG 6 parity gap.** Recommendation: **accept as a named residual in v1** (visible pin; the wake is benign; the cost is episode churn). Alternative: add a 6th watchdog wake leg in P2 — modest scope, but it needs the subtree-scoped counter (`manager.py:15035-15060`) and a fail-closed polarity decision that F-CORE reserves. Planner's call.
3. **The dead write: `update_status` vs `transition_status_if`** (plan P3-OQ-2 left the CAS as "an Architect option"). Recommendation: **`transition_status_if`** with `allowed_from` = the resume-eligible statuses. Reason: an *unconditional* `ERROR` write from the resume path is a mini terminal writer racing a natural completion — the exact shape RC-1 describes; the CAS bounds it to the expected prior state, at the cost of one line. This overrides a recorded plan ruling, so it is the planner's decision.

---

## 12. Open Questions

- **The husk stamp's semantics** ("dispatch intent" vs "root-ness") — unresolved until the husk lands; absorbed by the adapter by design (Q2).
- **Whether the husk composes `never_dispatched_state_expr` *into* `filter_never_dispatched_ids` or lands it beside it** — plan-overview §13.2's "no re-point" claim assumes the former; the latter is still a one-line re-point but the wording must be corrected.
- **Whether `LIVE_DESCENDANTS_BFS_CAP` can truncate the obligation set** in a way that re-opens R-14 (C, INFERRED — the constant was not read).
- **`has_instance_busy` visibility** — whether it is consulted on the same engine/session as the enqueue (a cross-session gap would weaken LS-2's double-wake protection) (C, INFERRED).

---

## Appendix A — Architect spot-checks (read-only, at `5cc5912f7`)

| Claim | Verified | Evidence read |
|---|---|---|
| The central core is dormant by design | ✅ | `daemon/config.py:3431-3445` — "registered, observing, executing nothing" |
| `CONTINUITY_JOBS` registers RDRS but not the stale sweep | ✅ | `daemon/services/engine/estate.py:67-104` (`report-delivery-recovery` `:84-93`); `daemon/services/engine/` = 16 modules |
| The in-tree husk detector refuses `filter_never_dispatched_ids` | ✅ | `daemon/tools/instance_read.py:1683-1712` — verbatim "NEVER calls … STATE signature, not an evidence signature" |
| Six gate legs, LEG 6 obligations, fail-closed | ✅ | `daemon/services/child_reports.py:3204-3229` |
| Watchdog Leg 3 is parent-only | ✅ | `daemon/services/waiting_children_watchdog.py:1568-1584` — `has_open_obligation_for_parent` |
| Both RDRS retirement edges are inside `if enforcing:` | ✅ | `daemon/services/report_delivery_recovery.py:3606-3609`, `:3688-3691` |
| The enqueue commits in one transaction | ✅ | `daemon/services/instance_messaging.py:3119` |
| `source_type` is metadata, not a column | ✅ | `daemon/repositories/instance/models.py:64-67`; `repository.py:578-582` (`$.source_type`) |

## Appendix B — Attribution

| Finding | A | B | C |
|---|---|---|---|
| Q1(a)/(b) ruling, migration seam table, `stale-running-sweep` gap | ● | | |
| Q2 ruling (soft probe), Q4 split + rename, P-3…P-6, P-10, P-11, PIN-1…6 | | ● | |
| Q3 ruling, D2-12 corrections, R-14, LS-1…LS-6, residual census, P-8, P-9 | | | ● |
| Six-legs correction | | ● (independent) | ● (independent) |
| Spot-checks, synthesis, approach comparison, this document | architect | | |

*End of recommendation. No code, plan file, or schema surface was edited by this lane.*
