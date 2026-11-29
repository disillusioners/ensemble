# Plan Overview: Liveness Instrument Truth

Date: 2026-11-28 — Round 2: 2026-11-28
Author: planner via plan-creation worker (giter lane)
Status: **Draft — Round 2 applied (Reviewer findings C-1…C-8, W-B…W-L, X1; ready for re-review)** (planning only; ZERO code edits landed)
Worktree: `/home/nea/ensemble-src-wt-liveness-truth`
Branch: `fix/liveness-instrument-truth` @ `3b71dd0c31916850358e20497b10436b45dbb2ea` (rebased onto `origin/latest`; the plan's original base was `5cc5912f7`)
Citation ledger: [`research-findings.md`](./research-findings.md) — **the ONE authoritative copy** of every
file:line fact. This overview CITES it (`RF §<n>`) and does not restate its contents.
Phase detail — **the phase files are the per-phase authority; this overview CITES them, it does not
restate them**: [`phase1-plan.md`](./phase1-plan.md) (P1, full) ·
[`phase2-plan.md`](./phase2-plan.md) (**P2 authority**) ·
[`phase3-plan.md`](./phase3-plan.md) (**P3 authority**). §5.3/§5.4 below are **summaries** that point
at those files; where a summary and a phase file differ, the phase file governs its own phase.

---

### Revision 002 — approver round-1 fixes (B1–B4, N1–N4)

*Approver Iteration 001 = REJECTED (4 blocking + 4 non-blocking). This block records the round-1
fixes only — one line per item, with the sites edited. The architecture recommendation and
`.agents/approver/**` were NOT touched (read-only for this lane).*

- **B1** — `_has_live_carrier_task`'s BASE fallback triple is **`True`/`True`/`None`** (the no-repo arm returns `True`, NOT `False`; the docstring `:1120-1124` is stale) ⇒ the base wedge backstop is **SUPPRESSED** (a false negative), not "the notice may fire": `research-findings.md:55` (§1.2 AC-2), `:185` (§2 ledger), `plan-overview.md:313` (§5.3 P2-4), `:860` (CM-4), `:944` (§10 F2-F), `phase2-plan.md:128` (D2-5), `:221` (P2-4), `:366` (§8 F2-F).
- **B2** — `reconcile_turn_mirror` **gains ONE optional keyword-only** `drift_sink: Callable[[dict], None] | None = None` (default `None`) — **additive**; the existing parameters, the `FOR UPDATE` guards and the returned dict's base shape are unchanged: `plan-overview.md:526` (§7.2), `:869` (CM-12), `:975` (R-10), `phase3-plan.md:59` (D3.15 — quote + the TRUE ref `plan-overview.md:526`), `phase1-plan.md:46` (P1-7), `:738` (P1-R7).
- **B3** — `TWP-13`…`TWP-19` each carry **ONE** predicate across the hub and phase1 (TWP-18 "the feed reuses the shared classification" and TWP-19 "the counter increments" added as REAL pins with bidirectional legs; TWP-13's self-contradictory Base-RED cell fixed): `phase1-plan.md:703`–`:709` (P1-9b), `:770` (exit criterion), `plan-overview.md:938` (F1-J), `:1007` (S-20), `:1008` (S-21), `:1208` (D2), `:1209` (D3), `:1287`/`:1296`/`:1297` (§13).
- **B4** — **ONE** unified eligibility input set per class: precedence 5 = **I1, I2, I4** (I9 and I8 excluded — with the reason), precedence 6 = **I1, I2, I8, I9, I10** (I10 folds I5): `plan-overview.md:664`/`:665` (§8.3 rows 5/6), `:677` (the new note), `:644`/`:645` (§8.2 I9/I10), `:717` (§8.4), `:821`/`:822` (§8.6), `:931` (F1-C), `phase1-plan.md:278`/`:279` (P1-2), `:284` (the new note), `:650`/`:653`–`:655`/`:665`/`:677`–`:679` (LTC-06 / LTC-09 / LTC-10 / LTC-11 / LTC-21 / LTC-27 / LTC-28 / LTC-29 fixture clarifications).
- **N-1** — the member-alive leg (P3-2b) keeps the **canonical `NON_TERMINAL_TASK_STATUSES`** ("for LIVE tasks only" = the member's NON-TERMINAL tasks — NEVER narrowed to pending/running) + the new parity pin `PIN-MLG-W5d` / `AC3.2d`: `phase3-plan.md:50` (D3.5), `:70` (P3-2b), `:96` (the pin), `:100` (mutation legs), `:170` (AC3.2d), `plan-overview.md:326` (§5.4 P3-2b), `:590` (§7.4), `:866` (CM-9b), `:1204` (§14.1 P3-OQ-1).
- **N-2** — anchor drift corrected (old→new): `instance.py:116→:130` (`research-findings.md:544`, `plan-overview.md:1111`/`:1127`/`:1299`); `WEDGE_SOURCE :180→:229` (`research-findings.md:174`); `_wedge_notices_enqueued_total` init ⇒ `daemon/services/waiting_children_watchdog.py:752` (`research-findings.md:177`); `report_delivery_recovery.py :3688→:3700` + the `if enforcing:` lines `:3606/:3688→:3607/:3689` (`phase2-plan.md:132`/`:133`/`:134`/`:268`/`:372`, `plan-overview.md:135`/`:971`); `waiting_children_watchdog.py :1140-1146→:1143-1148`, `:1153-1160→:1153-1161`, `:1140-1152→:1143-1148`, `:2016-2026→:2019-2025` (`research-findings.md:58`/`:185`, `phase2-plan.md:126`/`:213`/`:221`); `stale_running_sweep.py :1010→:1011` (`phase3-plan.md:214`); `engine.py :80/:109-124→:85-86/:117-140` — **the only stale copy sits in the READ-ONLY `architecture-recommendation.md:42`; the truth is recorded in `research-findings.md:206`/`:207`**.
- **N-3** — D3.6(a)'s wording aligned to **"retained + added"** (matching D3.10 / P3-3(d)) and the witness leg declared a **per-candidate PYTHON leg applied AFTER the static SQL selection — NOT inside the static SQL builder** (the no-fork rule): `phase3-plan.md:51` (D3.6), `:71` (P3-3), `plan-overview.md:327` (P3-3).
- **N-4** — counts reconciled: AM-1 = **seven** files, F2-B = **seven** pins, P3-2's "task-age test unchanged" → "**6 h horizon** unchanged": `plan-overview.md:311` (P2-2), `:317` (P2-8), `:325` (P3-2), `:940` (§10 F2-B), `:991` (S-4), `phase2-plan.md:28`/`:41`/`:49`/`:318`.

---

## 1. Objective

**Make the system able to answer "what is actually alive right now?" for any instance — and make
every periodic liveness consumer answer that question from durable witness rows instead of a frozen
`instances.last_activity_at` — so that no instance is ever reported healthy while it is not, and
none is reported dead while it is.**

Two concrete, testable outcomes:

1. **A read-side truth surface exists** — `daemon/services/liveness_truth.py` classifies every
   instance into exactly one of seven classes (`ALIVE_EXECUTING`, `WAITING_LEGITIMATE`, `PAUSED`,
   `NEVER_DISPATCHED`, `STATUS_CLAIM_REFUTED`, `DELIVERY_CARRIER_ABSENT`, `UNKNOWN`)
   with a recorded reason trail, and `UNKNOWN` is a **first-class visible answer** — never a silent
   "fine".
   **RENAME MAPPING — THE ONE AUTHORITATIVE COPY (leader-ratified; Architect P-4 / Q4 — applied
   BEFORE implementation; Round 2 W-H: all other files/sites CITE this, never restate):**
   `CLASS_1_RECONCILABLE_LIE ≡ status_claim_refuted` and
   `CLASS_2_CARRIER_MINTING_FAILURE ≡ delivery_carrier_absent`. The former names survive **only**
   as the left-hand side of this mapping (or in a clearly-marked former-name reference); every
   current-use site — enum member, value string, pin tables, test names, precedence tables, the
   residual register — uses the **neutral** names. The **flavor** vocabulary is **unchanged** by the
   rename (`completed_latest` / `failed_or_cancelled_latest` / `no_carrier_running`).
2. **Every liveness consumer reads witness rows** — the watchdog's W-B gate, its wedge ratchet, the
   mission-live guard's zombie anchor, the stale-running sweep, and the root-completion gate's
   mission leg all resolve liveness through **one** shared mission predicate and through
   **durable witness rows**, and `UNKNOWN` never authorizes a destructive action.

**Completion test:** the P1/P2/P3 pin families (§10) are GREEN at head, each predicate change is
**bidirectionally** mutation-proven (base-RED leg + head-GREEN leg, both re-measured at review), and
the lane's own hunk carries the sanctioned P11 marker.

---

## 2. Scope

### 2.1 In scope

| # | Item | Owner phase |
|---|---|---|
| SC-1 | A **new read-side** liveness classifier + fleet read surface (`daemon/services/liveness_truth.py`) **and its stdlib-only vocabulary leaf** (`daemon/liveness_vocabulary.py`, NEW — P1-owned; Architect P-3/Q4). Pure/deterministic; **zero behaviour change for any existing caller**. | P1 |
| SC-2 | Restore `TaskRepository.list_live_delivery_tasks_for_instance` with the exact `93da27b29` semantics (RF §3.1). | P1 |
| SC-3 | Add `TaskRepository.child_has_recent_live_heartbeat` — **live tasks only**, additive; `child_has_recent_heartbeat` is **left untouched** (it has other callers with different semantics). | P1 |
| SC-4 | Add the witness primitive `freshest_witness_at` (+ batch form) over task rows and `message_queue` rows. | P1 |
| SC-5 | Add the **single shared mission-obligation predicate** + its count-shaped primitive in `daemon/services/mission_record_reads.py`. | P1 |
| SC-6 | Elevate `reconcile_turn_mirror`'s `instance_running_without_inflight_task` drift from DEBUG to a structured WARNING **and** feed it to the truth surface — **without** breaking the `turn_transitions` contract or the `FOR UPDATE`/snapshot guards (RF §3). | P1 |
| SC-7 | Watchdog convergence: Leg 1 becomes a **required** probe (missing method ⇒ UNKNOWN, never `False`); Leg 5 swaps to the shared predicate; the W-B gate uses the live-heartbeat witness; the `NO_LIVE_CARRIER` ratchet gains its clearing rule; wedge tick observability. | P2 |
| SC-8 | The root-completion gate's mission leg swaps to the shared primitive (**fail-open polarity preserved exactly**). | P2 |
| SC-9 | The mission→instance re-evaluation hook in `report_delivery_recovery` when a commission is retired. | P2 |
| SC-10 | Witness-anchored recency in `mission_live_guard` (the zombie anchor) and `stale_running_sweep`. | P3 |
| SC-11 | The **dead error write** at `daemon/manager.py:17086-17094` → a real **guarded conditional update** (`transition_status_if(instance_id, InstanceStatus.ERROR.value, allowed_from=RESUME_FAILURE_ALLOWED_FROM)` where **`RESUME_FAILURE_ALLOWED_FROM = ("running",)`** — the CAS form) with a proper error log (no silent swallow). **WC excluded:** the resume path flips PAUSED→RUNNING before dispatch; a WC row receiving ERROR would be the exact mini-terminal-writer shape the CAS prevents — `phase3-plan.md` D3.12 governs; pin `PIN-MGR-CAS-ALLOWED-FROM` pins the exact tuple. The **CAS form is binding** (leader ruling, overriding the recorded P3-OQ-2 wording): an unconditional `ERROR` write from the resume path is a mini terminal writer racing a natural completion — the exact disease this commission cures; the CAS bounds it in one line. | P3 |
| SC-12 | The sanctioned P11 marker for this lane's `daemon/manager.py` hunk(s). | P3 |
| SC-13 | The pin families of §10, incl. the bidirectional base-RED/head-GREEN legs and the UNKNOWN-on-probe-fault pins. | P1/P2/P3 |

### 2.2 Out of scope (with reasons)

| # | Item | Reason |
|---|---|---|
| O1 | **The Emperor-gated `wi-d44d10cf` core-layering refactor** — the single terminal authority, the `MissionCompletionAuthority` consolidation, the per-leg polarity declarations. | F-CORE: design-ready but **GATE-BLOCKED**. Only `wi-d44d10cf` closes single-terminal-authority + display-vs-gate divergence. This lane is the **local instrument + truth-surface** half. **The boundary is documented, not crossed.** |
| O2 | Adding a terminal writer (any always-fires writer of `instances.status`). | F-CORE forbids it; this lane is read-side + surgical consumer fixes. |
| O3 | Adding an `instances` column or a schema migration. | F-CORE forbids it; **no migration is required** by anything in this lane (RF §4 — mission-record read-only helpers need no migration). |
| O4 | Forking the husk's never-dispatched machinery (`_ghost_child_filter`, `filter_never_dispatched_ids`, `never_dispatched_evidence_expr`, the new `never_dispatched_state_expr`), the husk's Gate 1, or Seam E (`error_reporting.py:505-508`). | F-HUSK. This lane **calls** the canonical predicate; it never re-implements it. |
| O5 | The `_liveness_for` vocabulary (`daemon/tools/instance_read.py:293-303` — `:303` is the `return` line; `:304` is blank). | F-HUSK D2.5 routed it away; **untouched**. |
| O6 | Minting a `SESSION_IDLE_BY_DESIGN` config flag. | It does not exist in the tree (RF §1.1 C6) and D7.9 forbids minting one. This lane emits a **structural** `policy_exempt: bool` + a reason token. |
| O7 | The revive-wedge terminalization fix (B1). | **LANDED** on `origin/latest` via `88f30ab86` (v0.31.65); branch tip `b5c80cf95`. This lane is rebased onto it — there is no rebase-onto-this-lane. See §13.1. |
| O8 | F-REVIVE's R-C4 (60 s recency starved-but-live) and R-C5 (other-system wakes count at both sites). | **Routed follow-ups — note, do not take.** D4 changes the *anchor*, not the starvation threshold. |
| O9 | Migrating the watchdog / stale sweep / RDRS lane 7 to the NEW central polling/event core. | **The Emperor's 2026-11-28 directive makes migration a separate work item.** This lane makes surgical fixes to existing periodic services; the migration is surfaced as an explicit boundary + Architect question (Q1). **The directive is NOT silently ignored** — it is escalated. |
| O10 | Editing the `PACKS.md` rows. | Tester-owned hand-off. This lane names the pin files + expected node counts; the tester writes the registration block. |
| O11 | Any change to `daemon/services/job_queue_service.py`, `job_recovery_service.py`, `mission_strand_healer.py`, `work_notifier.py` — the other `evaluate_mission_live` callers (**12 production call sites across 7 files**, per `phase3-plan.md` §10.4). | Not in the frozen file-ownership table. The witness reader is derived **internally** by `mission_live_guard` so **no** caller changes are needed (RF §1.3 AA-2/AA-3). |
| O12 | Touching `daemon/manager.py` beyond the two named hunks (the dead write + the P11 marker). | The frozen ownership table scopes the manager.py edits to `:17086-17094` + the marker. |
| O13 | A `park_reason` field / any schema marker distinguishing a gate-driven park. | F-CORE forbids an `instances` column; the wedge suppression is achieved by the **wake-source gate** instead (see Q3). **Architect Q3 ruling (P-8):** a park-reason vocabulary is **NOT required in v1 and MUST NOT be minted on any surface** (`instances.metadata`, `message_queue.metadata`, `report_injections.deferred_reason`, log-only) — the convergence text is carried verbatim in §14 Q3, and the one residual the convergence does not close is recorded as **R-14**. |
| O14 | **Auto-reconciliation of task/instance drift + an audit row (Req 4)** | **EXPLICIT NAMED DEFERRAL (D2).** v1 detects and counts the drift only; the reconciliation act is husk-owned (D7.2 Gate 1) and the audit-row home is a `wi-d44d10cf` / F-CORE dependency. See **S-20**. |
| O15 | **The root-failure status flip (Req 5)** | **EXPLICIT DEFERRAL (D3).** The destination is husk-owned Seam E (`daemon/services/error_reporting.py:505-508`); this lane adds ONLY a read-side WARNING + counter (`root_failure_unlanded`, P1-7's drift-sink adapter, pin **TWP-17**). The root status flip is **NOT** done here. See **S-21**. |

### 2.3 Boundary flag — the Emperor's central polling/event core directive

> **EMPEROR DIRECTIVE (2026-11-28)** — new services go under the NEW central polling/event core;
> updating an old service = migrate it. This lane makes surgical fixes to existing periodic services
> (watchdog, stale sweep, RDRS lane 7). Migration to the central core is **OUT OF SCOPE** but is
> surfaced as an explicit boundary + Architect question.

> *"Scope note (Architect ruling Q1(b), 2026-11-28): `daemon/services/liveness_truth.py` and its vocabulary leaf `daemon/liveness_vocabulary.py` are pure read-side **libraries** — no loop, no interval, no thread, no `start()`, every probe injected, nothing written. They are not periodic services and have no execution model; the central-core directive ('new services go under the central core') does not apply to them. Their **consumers** — the watchdog, the stale-running sweep, RDRS lane 7 — are services and remain on the migration path; each fix in this lane sits at a single named call site so that migration is a re-point (table in §2.3)."*

**RULING Q1(a) — LAND NOW (Architect, 2026-11-28; leader-ratified).** P3-2b (the member-alive leg's
heartbeat witness) and the **P2 W-B reconfigure** land **now**, as surgical patches — they are
**not** deferred to the central-core migration. The core exists but is **dormant by design**
(`daemon/config.py:3431-3445` reads verbatim: *"The shipped combination is `enabled=True` +
`shadow_mode=True` + zero `USE_ENGINE` flags: **registered, observing, executing nothing**."*) and
has **no instance-liveness concept**; both edits are verified **single-call-site swaps**, so the
migration is a **re-point**, not a rewrite. This lane creates **no** new service (Q1(b)); it changes
*what three existing services read and count*, each at one named call site. The directive is
honored by (i) the single-call-site property, (ii) the explicit migration seam per task (table
below), (iii) reporting core-related gaps upward (the upward-report list at the end of this
section).

**Migration seam (one row per task — the re-point the core work item inherits):**

| Task | Current home | Re-point to the core |
|---|---|---|
| P2-1 … P2-5 | watchdog legs / W-B / carrier / ratchet / tick stats (`waiting_children_watchdog.py` loop `:2868-2939`) | engine job `waiting-children-watchdog` (`estate.py:150-157`); probes stay library reads; stats → engine job metrics |
| P2-6 | gate reader `child_reports.py:3395-3435` | **not periodic** — a library predicate swap; no core registration |
| P2-7 | RDRS lane 7 hook (`report_delivery_recovery.py:3621` / `:3700`) | engine job `report-delivery-recovery` (`estate.py:84-93`); the hook is an **inherited behaviour**, not a re-point (Q5) |
| P3-1, P3-2, P3-2b | `mission_live_guard.py` seam / anchor / evidence | **not periodic** — the guard stays a shared library consumed by migrated jobs |
| P3-3 | `stale_running_sweep.py:456-488` | **needs a NEW `CONTINUITY_JOBS` row** — the sweep is absent from `estate.py:67-168` today (only `stale-pause` is registered, `:142-149`) → reported upward |

**Upward report (Emperor: *"any related root cause must be reported"*):** (1) `stale-running-sweep`
is **absent** from `CONTINUITY_JOBS`; (2) the central core has **no instance-liveness concept** —
the liveness predicates belong in the **library** (§7.1a / §8.6), consumed by engine jobs, never
inside the core; (3) **two in-tree readings of "never dispatched"** — `filter_never_dispatched_ids`
(state signature) vs `_husk_flagged_rows` (evidence signature, `instance_read.py:1697-1701`); the
classifier yields to the husk by **call-site re-point** (Q2) and the divergence itself is the husk
lane's to resolve; (4) the **LEG 6 parity gap** (**R-14**) and the **D2-12 map corrections** (P-1);
(5) Req 4's audit row → `wi-d44d10cf` / F-CORE; Req 5's root-failure flip → husk Seam E; **(6) the
mode-axis of watchdog Leg 5 — `R-15`** (after the convergence swap the shipped `dry` default yields
MORE wedge notices; see §11 R-15).

**Plan-level reading (stated, not silently adopted):** the directive's operative clause is *new
services* → central core; *updating an old service* → migrate. This lane updates three old
services. A literal reading would make the lane conditional on the central core. **Ruling Q1(a):
this lane lands as a surgical patch with an explicit migration seam** (each fix is placed at a
single, named call site so the later migration is a re-point, not a rewrite), and the central-core
migration re-bases on it. The question is **CLOSED** by the Architect's ruling (2026-11-28) — see
§14 Q1 and §14.2.

---

## 3. Confirmed root causes (all re-verified — RF §1-§5)

### RC-1 — No single terminal authority (the umbrella cause)

- `instances.status` has **no always-fires terminal writer**. A normal completion is **three
  transactions** (`complete_task` → `reconcile_turn_mirror` → `child_reports`).
- **Root failure skips the flip**: the error-reporting path returns early for a parentless (root)
  instance — `daemon/services/error_reporting.py:505-508` — so the root's status is never updated.
  *(Husk-owned Seam E — DO NOT TOUCH.)* **(Req 5 — DEFERRED, S-21/O15; read-side observation only:
  this lane adds a WARNING + counter, never the flip.)**
- **The resume-failure path's status write is dead**: `daemon/manager.py:17088` calls
  `self._instance_repository.update_instance(...)`. **`update_instance` does not exist** on the
  instance repository — the real methods are `update_status` (`:1894-1896`) and
  `transition_status_if` (`:1898-1933`). The `AttributeError` is swallowed by
  `except Exception: pass` (`daemon/manager.py:17093-17094`). **The instance stays RUNNING forever.**
- `reconcile_turn_mirror` **detects** the drift (`drift_flags["instance_running_without_inflight_task"]`,
  `daemon/repositories/task/repository.py:3386-3389`) but logs it at **DEBUG** (`:3402-3407`) and
  **never** writes `instances.status`.

### RC-2 — Failure mode A

| ID | Defect | Evidence | Where fixed |
|---|---|---|---|
| **A1** | **Leg 1 is dead.** `TaskRepository.list_live_delivery_tasks_for_instance` was **removed** by `5f28bd29b` ("surface-first doctrine — retire proven-dead by default"), while the watchdog's Leg 1 duck-types `getattr(repo, "list_live_delivery_tasks_for_instance", None)` and returns **`False`** when it is absent (`daemon/services/waiting_children_watchdog.py:1370-1374`). A *deleted method* is therefore indistinguishable from *no live delivery task*. | RF §1.2 AC-1, §2 | P1 (restore) + P2 (required probe) |
| **A2** | **Gate-vs-Leg-5 reader divergence.** The gate reads an **anchor-scoped, non-advisory, cross-epoch** count (`daemon/repositories/mission_record/repository.py:401-452`); Leg 5 reads a **tree-scoped, advisory-inclusive, commission-row-scoped** probe (`find_outstanding_commission_for_worker`, `:137-166`) over `get_tree_ids_permanent(parent_id)`. The two gates can disagree in **both** directions. | RF §1.2 AC-3 | P1 (one predicate) + P2 (both consumers) |
| **A3** | **The wedge ratchet never clears, and wedge ticks are invisible.** `NO_LIVE_CARRIER` is **always** added to the code set (`:2601-2624`); the carrier probe is **PROCESS_REPORT-only** (`:1089-1170`); the ratchet clears only when `_wedge_code_still_holds` returns `False` for every stamped code (`:1009-1050` — the function ends at `:1050`, NON_TERMINAL_CHILDREN branch body `:1045-1049`, sole call site `:2814`). Meanwhile the wedge counter `self._wedge_notices_enqueued_total` (`:2739`) is **surfaced only via the read-only property at `:821-830`** — it never reaches the tick-stats dict / loop log `:2913` (P2-5 fixes this). The **deduped suppressions** (`:2633-2636`) are invisible entirely. | RF §2 | P2 |

### RC-3 — Failure mode B

| ID | Defect | Evidence | Where fixed |
|---|---|---|---|
| **B1** | **Revive asymmetry** — the mint guard makes a delivered-report child unable to terminalize. | RF §7 (F-REVIVE) | **NOT this lane** — `fix/revive-wedge-terminalization` |
| **B2** | **Frozen `instances.last_activity_at`.** It is stamped at enqueue (`instance_messaging.py:3090-3093`), at turn end (`child_reports.py:5533`; `error_reporting.py:245`), and at several other sites (`manager.py:12692`, `child_reports.py:1952,4988,5036,5346,6192`, `job_feedback_observer.py:3678,4556`) — **never on turn progress**. It therefore **blinds** the mission-live guard's zombie anchor (max over NON-ROOT members, `mission_live_guard.py:884-885`, read at `:932`) and, through the mission-live leg, the stale-running sweep. | RF §5 | P3 (witness-anchored recency) |

**Binding POK honoured:** `idle-gate-01-witness-recency-anchor` — recency anchors on **WITNESS rows**
(`task.created_at` / `started_at` / `last_heartbeat_at`, `message_queue.enqueued_at`,
`has_live_graph_task`), **fail CLOSED (BUSY)**, **never** on `instances.last_activity_at`.

---

## 4. Do-not-fork fences (verbatim)

> **F-HUSK** (`fix/never-dispatched-husk-recovery`; worktree `/home/nea/ensemble-src-wt-husk-recovery`;
> ZERO commits, plan set uncommitted there): do NOT fork D2 (`_ghost_child_filter`
> `daemon/services/child_reports.py:3998-4032` / `filter_never_dispatched_ids`
> `daemon/repositories/instance/repository.py:1007-1107` / `never_dispatched_evidence_expr`
> `:147-184` / its NEW `never_dispatched_state_expr`), D7.2 Gate 1 (the NEW read-only
> `TaskRepository.find_terminal_task_on_non_terminal_instances(limit)` + the lane-local class-4
> classifier / FAILED-or-CANCELLED terminalize-to-match repair — `classify_stranded_running_instances`
> stays UNTOUCHED per the current husk plan), D7.3 Seam E
> (`daemon/services/error_reporting.py:505-508`), D2.5 (`_liveness_for` vocabulary — husk ROUTED it;
> we leave it untouched). Honor D7.9: SESSION_IDLE_BY_DESIGN is a CLASSIFICATION CODE
> (COMPLETED-latest ROOT ⇒ exempt; CHILD ⇒ COMPLETED_NOT_LANDED_CHILD; act only on FAILED/CANCELLED
> latest; NEVER re-dispatch). NO config flag of that name exists — our classifier must NOT mint one;
> it emits `policy_exempt: bool` derived structurally (husk Gate-0 order: intent stamp decides if
> present; absent ⇒ `_is_user_facing_root` `daemon/tools/instance.py:3483`) and cites the husk code in
> comments. Husk policy knobs are env (`ENSEMBLE_HUSK_RECOVERY_MODE` default `observe`).

> **F-REVIVE — LANDED in the base tree** (`fix/revive-wedge-terminalization`, branch tip `b5c80cf95`,
> merged to `origin/latest` via `88f30ab86` at 2026-11-28T11:08:37Z / v0.31.65). The old pin
> `c3eded04a` (2026-11-26) and the former claim that it 'has `5cc5912f7` as ancestor' are **REFUTED**
> (`c3eded04a` predates `5cc5912f7`; real merge-base `d7c15d45f`;
> `git merge-base --is-ancestor 5cc5912f7 c3eded04a` → rc=1). This lane is **rebased onto
> `origin/latest` (`3b71dd0c3`)** and re-derives every `child_reports.py` anchor by CONTENT (drift is
> non-uniform). F-REVIVE's landed hunks (+748/−70 across 6 commits) now sit at their NEW line numbers:
> `_mint_guard_suppress_predicate` def **`:120`** (call sites **`:1849`**, **`:5252`**),
> `_OBLIGATION_TRIPLE_COLUMNS` `:553` / `_is_obligation_triple_integrity_error` `:560` (block `:550-577`),
> `:2147-2159`, `:4546-4606`, `:5910-5970`, `:6222-6265`, `_count_actionable_pending_tasks` `:4038`
> (now `*, apply_recency: bool | None = None`, callers wrapped in `with _recency_call_site(True/False):`
> at `:4489` / `:5474`), root-ladder own-queue `pending_count = sum(...)` `:4828`, seam outcomes
> `:4716-4721` / `:5079-5103`, prefix guard `:5250-5303`, CAS `:5517-5536` (the COMPLETED write
> `:5520-5536`, `if rowcount == 0` at `:5537`), mint `:5932-6003`. **Our only `child_reports.py` edit —
> the reader block `:3395-3435` — is disjoint from every landed F-REVIVE hunk** (mechanical proof in
> §13.1). Its R-C1 (`plan.md:785`) HANDS THIS LANE the W-B liveness gate + `mission_live_guard` +
> frozen `last_activity_at`; R-C4 (60 s recency) and R-C5 (other-system wakes) stay routed — note,
> do not take.

> **F-CORE** (`wi-d44d10cf`): five-leg gate consolidation (`MissionCompletionAuthority`, declared
> per-leg polarity) is DESIGN-READY, GATE-BLOCKED, Emperor-gated. This lane must NOT alter any gate
> leg polarity (bus fail-open; mission count fail-open via `MISSION_READ_UNKNOWN=-1`; tree-liveness
> member-probe-error ⇒ HOLD; `pending_count`; freshness resolver), must NOT add a terminal writer,
> must NOT add an `instances` column/migration. Only `wi-d44d10cf` closes single-terminal-authority +
> display-vs-gate divergence.

> **EMPEROR DIRECTIVE (2026-11-28; flag for Architect)** — new services go under the NEW central
> polling/event core; updating an old service = migrate it. This lane makes surgical fixes to
> existing periodic services (watchdog, stale sweep, RDRS lane 7) — migration to the central core is
> OUT OF SCOPE but must be surfaced as an explicit boundary + Architect question.

**Fence-compliance pins (this lane MUST ship them):**

| Pin | Assertion |
|---|---|
| `FC-1` | `daemon/services/error_reporting.py:505-508` is **byte-identical** to the base. |
| `FC-2` | `daemon/tools/instance_read.py:293-303` (`_liveness_for`) is byte-identical to the base (the span ends at the `return` line `:303`; `:304` is blank). |
| `FC-3` | The lane introduces **no** `SESSION_IDLE_BY_DESIGN` symbol / env key / settings key (grep pin). |
| `FC-4` | The lane adds **no** `daemon/migrations/versions/*.sql` file and **no** `instances` column. |
| `FC-5` | The lane adds **no** terminal writer and changes **no** gate-leg polarity: `MISSION_READ_UNKNOWN = -1` stays `-1`; the bus leg stays fail-open; the tree-liveness member-probe-error leg stays HOLD. |
| `FC-6` | The lane's diff against `child_reports.py` touches **only** `:3395-3435` (the reader swap inside `_count_outstanding_mission_commissions`, matched by CONTENT: the `getattr(self._manager, "count_outstanding_commissions", None)` delegation block); **`:3555-3559` (the single caller's `> 0` test + reason string) stays byte-identical** — and F-REVIVE's LANDED hunks (now in the base tree at `:120` / `:1849` / `:5252` `_mint_guard_suppress_predicate`, `:550-577` obligation-triple, `:2147-2159`, `:4546-4606`, `:5910-5970`, `:6222-6265`, `:4038` `_count_actionable_pending_tasks`, `:4828` own-queue, `:4716-4721` / `:5079-5103` seam outcomes, `:5250-5303` prefix guard, `:5517-5536` CAS, `:5932-6003` mint) are untouched. **Re-derivation rule (load-bearing):** line numbers rot on every sibling merge — match every cited `child_reports.py` anchor by SYMBOL NAME + statement text in the CURRENT tree before relying on it (drift from the original base `5cc5912f7` to `3b71dd0c3` is non-uniform: +431/+442/+508/+531/+598/+619). `:3395-3435` overlaps **none** of the landed hunks. |
| `FC-7` | The lane's diff against `daemon/repositories/instance/repository.py` is **empty** (the never-dispatched machinery is called, never forked) and against `daemon/repositories/mission_record/repository.py` is empty (the shared predicate lives in `mission_record_reads.py`). |

---

## 5. Phase map + the FROZEN file-ownership table

### 5.1 Phases

| Phase | Name | Objective | Tasks | Coupling | Status |
|---|---|---|---|---|---|
| **P1** | Truth Surface & Read-Side Authority | Create the classifier, the witness primitives, the restored carrier probe, and the ONE shared mission predicate — **pure read-side, zero behaviour change for existing callers**. | 10 | tight with P2/P3 (they consume its symbols) | pending |
| **P2** | Watchdog & Gate Convergence | Make the watchdog's legs tri-state-correct, converge the gate on the shared predicate, add the ratchet-clearing rule + tick observability, and add the mission→instance re-evaluation hook. | 9 | tight with P1 (symbols); independent of P3 | pending |
| **P3** | Witness-Anchored Recency Consumers & Dead Write | Replace the frozen `last_activity_at` reliance in `mission_live_guard` + `stale_running_sweep`, and fix the dead error write. | 6 | tight with P1 (symbols); independent of P2 | pending |

**Ordering:** P1 → (P2 ∥ P3). P2 and P3 **depend on P1's symbols** and consume them **with zero edits
to P1 files**. P2 ∥ P3 because their file sets are **disjoint**.

### 5.2 FROZEN file-ownership table (one owner per file — REJECT-grade to violate)

| Phase | Owned file | Owned edit | Owner task |
|---|---|---|---|
| **P1** | `daemon/liveness_vocabulary.py` **(NEW — the stdlib-only vocabulary leaf)** | the `LivenessClass` enum + `LIVENESS_CLASS_VALUES` + the frozen flavor-token tuples + the reason-token constants + `LivenessVerdict` — **moved OUT of** the classifier module so a future authority may import the vocabulary without importing a service (Architect **P-3 / Q4**). Imports **nothing** from `daemon.*`. | P1-1a |
| **P1** | `daemon/services/liveness_truth.py` **(NEW)** | the classifier, the fleet read surface, the drift-sink adapter (the **type surface** now lives in the leaf above) | P1-1, P1-2, P1-3 |
| **P1** | `daemon/repositories/task/repository.py` | restore `list_live_delivery_tasks_for_instance`; add `child_has_recent_live_heartbeat`; add `freshest_witness_at` (+ batch); elevate the `reconcile_turn_mirror` drift | P1-4, P1-5, P1-6, P1-7 |
| **P1** | `daemon/services/mission_record_reads.py` | the shared mission-obligation primitive + the predicate adapter | P1-8 |
| **P1** | `daemon/repositories/mission_record/repository.py` | **NO EDIT** — decision recorded in P1-8 (the count path is sufficient; adding a second reader on the same predicate would fork it) | — |
| **P1** | `tests/unit/services/test_liveness_truth_classifier_pins.py` **(NEW)** | the classifier truth-table + policy-exemption + no-knob pins + the root-probe tri-state pin (**LTC-23**) + the vocabulary adoptability pins (**PIN-1…PIN-6**) | P1-9a |
| **P1** | `tests/unit/repositories/test_task_witness_primitives_pins.py` **(NEW)** | the restored probe + live-heartbeat + witness-primitives pins | P1-9b |
| **P1** | `tests/unit/services/test_mission_obligation_predicate_pins.py` **(NEW)** | the shared predicate pins (mode-aware + advisory + cross-epoch + fault) | P1-9c |
| **P2** | `daemon/services/waiting_children_watchdog.py` | **ALL** watchdog edits (Leg 1, Leg 5, W-B, carrier tri-state, ratchet, tick observability, doctrine docstring) | P2-1 … P2-5 |
| **P2** | `daemon/services/child_reports.py` | **ONLY** the reader swap INSIDE `_count_outstanding_mission_commissions` (`child_reports.py:3395-3435` — specifically the `getattr(self._manager, "count_outstanding_commissions", None)` delegation block, itself a second fail-open duck-type of the A1 class) ⇒ `read_mission_obligation(engine, instance_id).count`. The helper keeps its `-1` contract and the `mission_commissions={N}` reason string; **`:3555-3559` stays BYTE-IDENTICAL** (the helper has exactly one caller, `:3555`, so no dead code). | P2-6 |
| **P2** | `daemon/services/report_delivery_recovery.py` | the mission→instance re-evaluation hook | P2-7 |
| **P2** | `tests/unit/services/test_watchdog_truth_convergence_pins.py` **(NEW)** | the watchdog convergence pins | P2-9a |
| **P2** | `tests/unit/services/test_watchdog_wedge_ratchet_pins.py` **(NEW)** | the ratchet + tick-observability pins | P2-9b |
| **P2** | `tests/unit/services/test_mission_obligation_parity_pins.py` **(NEW)** | the gate↔watchdog lockstep parity pins | P2-9c |
| **P2** | `tests/unit/services/test_waiting_children_watchdog.py`, `test_waiting_children_watchdog_wake_sources.py`, `test_a5_wedge_notify_work.py`, `test_vgap_a5_b3_interaction.py`, `test_vgap_episode_hygiene.py` **(EXISTING — amendment AM-1, 5 files)** **plus** (ruling OQ-3) `test_vgap_b3_dberror_failclosed.py` and `test_w_b_watchdog_liveness_gate.py` (P2-8a, 2 files) — **7 in total** | fixture-level amendments only: wire the restored probe, or retarget one assertion to the UNKNOWN semantics. **No assertion is weakened.** | P2-8 / P2-8a |
| **P1** | *(no new file)* — the P1 exit **evidence bundle** | the base-RED / mutation / head-GREEN legs for every P1 predicate change, the FC-1…FC-7 fence sweep, the POK "no `instances.last_activity_at` in new code" grep pin. The pins land inside the P1-9a/b/c files. | P1-10 |
| **P3** | `daemon/services/mission_live_guard.py` | the optional `witness_reader` seam + the witness-anchored zombie anchor + the member-alive leg's heartbeat evidence (P3-2b) + **the three user-visible reason strings at `:1047` / `:1098` / `:1111`** (they mention `last_activity_at` and MUST be rewritten for P3-2's zero-`last_activity_at` exit check) | P3-1, P3-2, P3-2b |
| **P3** | `daemon/services/stale_running_sweep.py` | witness-anchored recency + the Class-2 exclusion | P3-3 |
| **P3** | `daemon/manager.py` | **ONLY** `:17086-17094` (the dead write) + the P11 marker comment, **AND** the module-level constants band `:294-439` (the `RESUME_FAILURE_ALLOWED_FROM` declaration) + its P11 marker comment — **TWO** hunks, BOTH marker-carrying (D3.14) | P3-4 |
| **P3** | `tests/unit/repositories/test_source_gc_repository.py` | **ONLY** the `SANCTIONED_LANE_MARKERS` tuple entry (`:939`) | P3-5 |
| **P3** | `tests/unit/services/test_witness_anchored_recency_pins.py` **(NEW)** | the recency + Class-2-exclusion pins | P3-6a |
| **P3** | `tests/unit/services/test_resume_error_status_write_pins.py` **(NEW)** | the dead-write fix pins | P3-6b |

**Disclosed scope amendments (deviations from the frozen table, named and justified):**

| # | Amendment | Why it is necessary | Mitigation |
|---|---|---|---|
| AM-1 | P2 also owns **amendments** to the existing registered watchdog test files `tests/unit/services/test_waiting_children_watchdog.py`, `test_waiting_children_watchdog_wake_sources.py`, `test_a5_wedge_notify_work.py`, `test_vgap_a5_b3_interaction.py`, `test_vgap_episode_hygiene.py`, **plus (ruling OQ-3) `test_vgap_b3_dberror_failclosed.py` and `test_w_b_watchdog_liveness_gate.py`**. | A `MagicMock` double **auto-presents** the attribute ⇒ "absent" never materializes for it: the auto-attribute is callable, the call returns a `MagicMock` — a **non-list artifact** ⇒ the "no evidence" branch (`False`, per P2C-7), **not** the UNKNOWN branch. What the amendments actually absorb is (a) that artifact classification and (b) the W-B seam re-point (P2-3), which moves the two added files' pins onto the new witness seam. | Named as P2 tasks **P2-8** (fixtures) and **P2-8a** (the W-B seam re-point in the two added files + `test_vgap_episode_hygiene.py` + **`test_vgap_a5_b3_interaction.py`** (`:137`/`:148`/`:556` — the OLD seam; added by this wave)); the amendments are **fixture-level only** (add the method to the double, or retarget one assertion) — no assertion is weakened, and each re-pin keeps the original claim alive on the new seam. The fence-compliance check diffs the *production* files, not the test corpus. |
| AM-2 | P3 owns **one** edit in the registered file `tests/unit/repositories/test_source_gc_repository.py` (the `SANCTIONED_LANE_MARKERS` tuple). | The P11 guard requires the token in the sanctioned tuple. | RF §1.3 AA-5 — extending a registered file owes **no** new PACKS row. |
| AM-3 | P1 owns **no** edit to `daemon/repositories/mission_record/repository.py` although the commission listed it as optional. | A second reader on the same predicate would be a fork; the count path (`count_outstanding_commissions_for_anchor`) already yields the boolean. | Recorded as an explicit decision in P1-6. |

**No other phase may edit a file it does not own.** Duplicate ownership of one edit across phases is
REJECT-grade even when the design is approved.

### 5.3 P2 — Watchdog & Gate Convergence: task list (SUMMARY — the authority is [`phase2-plan.md`](./phase2-plan.md))

| # | Task | Depends On | Acceptance |
|---|---|---|---|
| **P2-1** | **Leg 1 becomes a REQUIRED probe.** `_leg_live_delivery_task` (`:1357-1381`): the `getattr(...,None) → False` duck-type is replaced by a required probe — absent repo / absent method / raising probe ⇒ **UNKNOWN** (never `False`). The W-B doctrine docstring (`:160-188`) is **amended** to carve out REQUIRED probes (the current "UNWIRED is not UNKNOWN" sentence is the A1 enabler — RF §2). **Round 2 (C-7): the OPTIONAL legs 2/3 stay OPTIONAL — unwired ⇒ `False` (the exemption preserved) + ONE rate-limited WARNING per leg per process + `legs_no_evidence_tick`** (detail stays in `phase2-plan.md`). | P1-4 | A parent with a live `process_message` task receives **no** wedge notice; a missing method yields UNKNOWN, not `False` (**F2-A**) |
| **P2-2** | **Leg 5 converges on the shared predicate.** `_leg_unsettled_mission_commission` (`:1588-1620`) stops calling `find_outstanding_commission_for_worker` and calls `mission_record_reads.anchor_has_unsettled_commission` instead; the tree scan and the advisory-inclusive reader are removed. **The Leg 5 dispatch site (`:1338-1351`) becomes tri-state: a `None` leg ⇒ UNKNOWN ⇒ the gate returns `(None, None)` ⇒ no notice (PIN-F2B-07).** | P1-8 | The gate and Leg 5 read the **same** rows and **agree** on all **seven** F2-B pins (`PIN-F2B-01`…`PIN-F2B-07`, **F2-B**); a read fault ⇒ UNKNOWN ⇒ **no notice** |
| **P2-3** | **W-B gate uses the live-heartbeat witness + `has_live_graph_task` as POSITIVE-ONLY corroboration.** `_has_recent_heartbeat` (`:1624-1775`, getattr `:1745`) calls `TaskRepository.child_has_recent_live_heartbeat` instead of the status-filterless `child_has_recent_heartbeat`, **and** consults `has_live_graph_task` **positively only**: `True` ⇒ the child is live ⇒ **suppress** the hang notice; `False` ⇒ **no evidence**, never decisive for any negative (the per-process blind spot harms only the `False` direction — RF §9 U-4). | P1-5 | A COMPLETED child's stale heartbeat no longer suppresses the hang notice (**F2-I**); a `True` graph task still suppresses it (**F2-I**, positive direction) |
| **P2-4** | **Carrier tri-state + ratchet clearing.** `_has_live_carrier_task` (`:1089-1170`) normalizes its three inconsistent fallbacks (no repo ⇒ `True`; missing method ⇒ `True`; raise ⇒ `None` — the **TRUE** base triple, per RF §1.2 AC-2 / §2) to **UNKNOWN**; `_wedge_code_still_holds`'s `NO_LIVE_CARRIER` branch (`:1035-1039`) gains the clearing rule — the ratchet clears when the instance is **terminal** (`TERMINAL_INSTANCE_STATUSES`) **OR** a legitimate wake source exists **OR** any **live delivery** task exists (the widened probe, not the PROCESS_REPORT-only one). | P1-4 | No notice on any carrier-probe fault (**F2-F**); the episode re-arms after each clearing condition (**F2-D**) |
| **P2-5** | **Tick observability.** The wedge notice count and the **deduped-suppression** count reach the tick stats and the loop log (`:2913`); the unsurfaced `_wedge_notices_enqueued_total` (`:2739`) is surfaced; the hang-pass `stats["notices_enqueued"]` (`:2180`) stays distinct. | — | Every tick reports both numbers; a deduped suppression is **visible** (**F2-E**) |
| **P2-6** | **The gate's mission leg swaps to the shared primitive — INSIDE the helper.** `child_reports.py:3395-3435` — the `getattr(self._manager, "count_outstanding_commissions", None)` delegation block inside `_count_outstanding_mission_commissions` (a second fail-open duck-type of the A1 class) is replaced by `read_mission_obligation(engine, instance_id).count`. The helper keeps its `-1` contract and the `mission_commissions={N}` reason string; **`:3555-3559` stays BYTE-IDENTICAL** (the helper has exactly one caller, `:3555`, so no dead code). | P1-8 | `MISSION_READ_UNKNOWN` is still `-1`; the bus leg still fails open; the member-probe-error leg still HOLDS (**F2-H**) |
| **P2-7** | **The mission→instance re-evaluation hook.** In `report_delivery_recovery`, when a commission is retired (`:3582-3670` abandon / `:3672` satisfy) and it was the **last** outstanding commission for the mission, the mission's **anchor instance** is re-evaluated **once** — one-shot, guarded by the retired commission id, with an in-flight re-entrancy guard so it cannot loop. **Anchor resolution (Round 2, C-5):** the anchor = `read_mission_anchor_instance_id(engine, commission.mission_id)` (`daemon/services/mission_record_reads.py:142`; fail-open `None`) and the engine = `self._manager._engine` — RDR holds **no** `_engine` of its own (`__init__` `:749` stores `self._manager`; `InstanceManager` sets `self._engine` at `daemon/manager.py:853`/`:859`); anchor `None` ⇒ **NO re-evaluation** + counted (`mission_settled_reevaluation_skips` +1, reason `anchor_unresolved`); **the commissioner fallback is REMOVED** (commissioner ≠ anchor ⇒ the ANCHOR is woken) — pins `PIN-F2G-08` / `PIN-F2G-09`. **Owner = THIS lane (P2-7) AND an inherent RDRS responsibility the migration must inherit — NOT owed to `wi-d44d10cf`** (Architect Q5): the hook is a *wake*, not a status write, and the dormant core has no commission concept to host it. **Loop-safety is pinned by LS-1…LS-6 — the ONE authoritative copy lives in `phase2-plan.md` D2-9b; see it there (not restated here).** | P1-8 | Exactly one re-evaluation per retirement; a second retirement does not loop (**F2-G**) |
| **P2-8** | **AM-1 fixture amendments** to the **seven** existing watchdog test files — the **five** RF §8 duck-typing files **plus** the **two** added by ruling OQ-3 (`test_vgap_b3_dberror_failclosed.py` and `test_w_b_watchdog_liveness_gate.py`; the AM-1 row in §5.2 is the authority and names all seven) — wire the restored probe on the doubles that lack it, or retarget **one** assertion to the UNKNOWN semantics. **No assertion is weakened.** | P2-1 | The watchdog pack is GREEN; the amendments are fixture-level only |
| **P2-9** | **The three new pin files** — `test_watchdog_truth_convergence_pins.py` (a), `test_watchdog_wedge_ratchet_pins.py` (b), `test_mission_obligation_parity_pins.py` (c). | P2-1…P2-7 | Every F2 pin implemented, deterministic (backdated rows), hermetic; each predicate change carries its base-RED + mutation + head-GREEN legs |

### 5.4 P3 — Witness-Anchored Recency Consumers & Dead Write: task list (SUMMARY — the authority is [`phase3-plan.md`](./phase3-plan.md))

| # | Task | Depends On | Acceptance |
|---|---|---|---|
| **P3-1** | **The witness seam.** `mission_live_guard.evaluate_mission_live` (`:327-336`) gains **one optional keyword** `witness_reader` (default `None`); when absent it derives one **internally** from `instance_repository.engine` (the attribute is `.engine`, not `._engine` — RF §1.3 AA-2). **No caller changes** — **all** call sites (12 per `phase3-plan.md` §10.4) are untouched. | P1-6 | The guard can read witness rows without any caller wiring; the signature change is additive and keyword-only |
| **P3-2** | **The zombie anchor swaps to witness rows.** The anchor becomes `max(freshest_witness_at(member_id) for member in NON-ROOT members)`, with the root's own witness as the **childless-tree fallback**; the member-alive leg's **6 h horizon** is unchanged (the canonical `NON_TERMINAL_TASK_STATUSES` filter is preserved — never narrowed to pending/running; `phase3-plan.md` `PIN-MLG-W5d`); the member-probe-error leg still **HOLDS**. | P3-1 | A tree whose only member has a **frozen** `last_activity_at` but a **live** task row ⇒ the guard **HOLDS** (**F3-B**); the file contains **zero** `last_activity_at` reads |
| **P3-2b** | **The member-alive leg gains a heartbeat witness (HOLD-strengthening).** `_member_live_task_attempt_at` (`daemon/services/mission_live_guard.py:538`) adds `task.last_heartbeat_at` to its evidence **for LIVE tasks only** — a member whose turn started >6 h ago but is heartbeating now HOLDS the tree. **"For LIVE tasks only" means "the member's NON-TERMINAL tasks": the LIVE filter stays the canonical `NON_TERMINAL_TASK_STATUSES` (`daemon/constants.py:1162-1167` = `{pending, running, paused, processing}`) and is NEVER narrowed to pending/running** (narrowing it would drop `paused`/`processing` members and break the "strictly HOLD-strengthening" promise — parity pin `PIN-MLG-W5d` / AC3.2d in `phase3-plan.md`). The **polarity is unchanged** (the leg still HOLDs on a member-probe error) and the **R-C4 60 s recency threshold stays out of scope** (F-REVIVE's routed follow-up — O8). | P3-1, P1-5 | A heartbeating member holds the tree; the leg's polarity, the canonical status set and the 6 h constant are unchanged |
| **P3-3** | **The stale-running sweep.** (a) Witness-anchored recency: the completion-evidence-only recency is **RETAINED and UNCHANGED** and the witness recency is **ADDED** as a **per-candidate Python leg applied AFTER the static SQL candidate selection — NOT inside the static SQL builder** (the SQL builder is not forked — the no-fork rule; `phase3-plan.md` D3.6/D3.10); (b) a **carrier-absence exclusion leg** that consumes **P1's `classify_instance_liveness`** (`klass == DELIVERY_CARRIER_ABSENT` — the neutral name per the §1 rename mapping ⇒ SKIP; the classifier is the only source of the I10 "unfulfilled obligation" input, §8.3): a carrier-absent instance is **NOT** terminalized — it needs a carrier, not a status flip; (c) the "no non-terminal task" hold (leg 2) keeps the **canonical `NON_TERMINAL_TASK_STATUSES`** at BASE (`daemon/constants.py:1162-1167` = `{pending, running, paused, processing}`), **relaxed at HEAD per D3.9 (B3)** to `{pending, running, processing}` (drop `paused`) so the completed-latest + paused-leftover fixture is SELECTABLE while a paused task with NO completion evidence stays excluded by clause (iii) — a **pinned delta** vs P1-4's pending/running-only probe, never silently narrowed; (d) the **age bound is unchanged** (`DEFAULT_AGE_BOUND_SECONDS = 7200`) and **no new config knob** is added — `daemon/config.py` is not edited. | P1-2, P1-4, P1-5, P1-6, P3-1 | A completed-latest stalled child is **caught** (**F3-C**); a `DELIVERY_CARRIER_ABSENT` instance is **not** terminalized (**F3-D**); the leg-2 status-set delta is pinned |
| **P3-4** | **The dead error write.** `daemon/manager.py:17086-17094` — `update_instance(...)` ⇒ the **CAS form** `transition_status_if(instance_id, InstanceStatus.ERROR.value, allowed_from=RESUME_FAILURE_ALLOWED_FROM)` where **`RESUME_FAILURE_ALLOWED_FROM = ("running",)`** is the module-level frozen tuple in the **module-level constants hunk** (the `:294-439` band) — a **SECOND** manager.py hunk, separate from the resume-failure block `:17086-17094`, BOTH marker-carrying (WC excluded: the resume path flips PAUSED→RUNNING before dispatch — see §2.1 SC-11; pin `PIN-MGR-CAS-ALLOWED-FROM`) — **NOT** an unconditional `update_status` (leader ruling, overriding the recorded P3-OQ-2 wording: an unconditional `ERROR` write from the resume path is a mini terminal writer racing a natural completion; the CAS bounds it to the expected prior state at the cost of one line) — and the bare `except Exception: pass` ⇒ a logged failure (the failure is **never** silent). **BOTH** hunks carry the sanctioned **P11 marker** comment. | — | After a resume failure the instance's status is `ERROR` (and **only** if it was still in a resume-eligible status); the failure is logged (**F3-A**) |
| **P3-5** | **The P11 sanctioned token.** Add this lane's token to `SANCTIONED_LANE_MARKERS` (`tests/unit/repositories/test_source_gc_repository.py:939`) — **disjoint** from all **nine** existing tokens (RF §1.3 AA-4; AST-counted per `phase3-plan.md` §10.5). | P3-4 | The lane's **both** `manager.py` hunks (the resume-failure block `:17086-17094` and the module-level constants band `:294-439`) are accepted; any **other** lane's `manager.py` drift still REDs (**F3-F**) |
| **P3-6** | **The two new pin files** — `test_witness_anchored_recency_pins.py` (a) and `test_resume_error_status_write_pins.py` (b). | P3-1…P3-5 | Every F3 pin implemented with its base-RED + mutation + head-GREEN legs; the P11 gate file is **43 passed / 1 upstream-baseline failed** (the 1 RED is base-attributed — RF §1.3 AA-6) |

---

## 6. Coupling map

```mermaid
graph TD
    P1["P1 — Truth Surface & Read-Side Authority<br/>liveness_truth.py (NEW)<br/>task/repository.py<br/>mission_record_reads.py"]
    P2["P2 — Watchdog & Gate Convergence<br/>waiting_children_watchdog.py<br/>child_reports.py (:3395-3435)<br/>report_delivery_recovery.py"]
    P3["P3 — Witness-Anchored Recency & Dead Write<br/>mission_live_guard.py<br/>stale_running_sweep.py<br/>manager.py :17086-17094"]
    P1 -->|"TIGHT: list_live_delivery_tasks_for_instance<br/>child_has_recent_live_heartbeat<br/>freshest_witness_at<br/>anchor_has_unsettled_commission"| P2
    P1 -->|"TIGHT: freshest_witness_at<br/>child_has_recent_live_heartbeat<br/>classify_instance_liveness<br/>LivenessClass (the vocabulary leaf)"| P3
    P2 -.->|"LOOSE: both consume instance state;<br/>no shared file, no shared symbol"| P3
```

|  | P1 | P2 | P3 |
|---|---|---|---|
| **P1** | — | tight (shared symbols: 4) | tight (shared symbols: 4) |
| **P2** | tight | — | **independent** (disjoint files, no shared symbol) |
| **P3** | tight | independent | — |

**Coupling risks.**

- *Tight P1→P2/P3 (symbol ordering).* P2/P3 must not forward-reference a symbol that P1 creates
  later. Mitigation: §7 finalizes the **exact** names/signatures now; the implementation order is
  P1-1 … P1-6 → then P2 and P3 in parallel. Every P1 symbol referenced by §9 is created **in P1**.
- *Loose P2↔P3 (shared instance state, no shared file).* Both read `instances` / `task` rows and both
  may act on the same instance in the same tick (the watchdog's wedge notice vs the sweep's
  terminalization). Mitigation: the sweep **must not** terminalize a `DELIVERY_CARRIER_ABSENT`
  instance (P3-3's exclusion leg) and the watchdog **must not** emit a wedge for an UNKNOWN (P2's
  UNKNOWN semantics), so the two cannot both act destructively on the same instance in one tick. Pin: `F3-D`.
- *P2 vs F-REVIVE on `child_reports.py`.* F-REVIVE has **landed** in the base tree (`88f30ab86`,
  v0.31.65); this lane is rebased onto `origin/latest` (`3b71dd0c3`). P2's hunk at `:3395-3435` is
  mechanically disjoint from all of F-REVIVE's landed hunks at their NEW line numbers (proof in §13.1).
  Mitigation: re-derive every anchor by symbol name + content, never by fixed offset.

---

## 7. Shared symbol contract (FINAL — P2/P3 consume these; names are frozen here)

### 7.1 `daemon/services/liveness_truth.py` (NEW)

```python
# --- imported from daemon.liveness_vocabulary (the stdlib-only leaf — §7.1a) ---
class LivenessClass(str, Enum):
    ALIVE_EXECUTING              = "alive_executing"
    WAITING_LEGITIMATE           = "waiting_legitimate"
    PAUSED                       = "paused"
    NEVER_DISPATCHED             = "never_dispatched"
    STATUS_CLAIM_REFUTED         = "status_claim_refuted"
    DELIVERY_CARRIER_ABSENT      = "delivery_carrier_absent"
    UNKNOWN                      = "unknown"

# RENAME MAPPING (leader-ratified; Architect P-4 / Q4) — implementer's copy;
#   AUTHORITATIVE: plan-overview §1. (Round 2 W-H.)
#   CLASS_1_RECONCILABLE_LIE        ≡ status_claim_refuted
#   CLASS_2_CARRIER_MINTING_FAILURE ≡ delivery_carrier_absent
# The former names are NEVER emitted. The enum VALUES are the contract.

@dataclass(frozen=True, eq=False)
class LivenessVerdict:
    instance_id: str
    klass: LivenessClass
    flavor: str | None            # None on UNKNOWN
    policy_exempt: bool           # D7.9 structural flag; False on UNKNOWN
    reasons: list[str]            # human-readable, ordered, never empty on UNKNOWN
    witnesses: dict[str, Any]     # the evidence actually read (partial evidence preserved)
    unknown_reason: str | None    # machine token on UNKNOWN; None otherwise

LIVENESS_CLASS_VALUES: tuple[str, ...]   # the frozen 7-value vocabulary

UserFacingRootProbe = Callable[[str], bool | None]
#   arg : instance_id — same shape as every other §7.1 fact-probe.
#   True  : AUTHORITATIVE — this instance IS a user-facing root.
#   False : AUTHORITATIVE — it is NOT.
#   None  : NO STAMP PRESENT ⇒ the classifier applies its STRUCTURAL fallback
#           (parent_id empty AND source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT —
#            the husk's Gate-0 order verbatim, §8.5).
#   RAISE : FAULT ⇒ policy_exempt=False (an exemption can never be PROVEN from a
#           failed read); fault token recorded in `reasons`. The CLASS is
#           unaffected — this probe is in NO candidate's required-input set.
#   Consulted ONLY for klass == status_claim_refuted AND flavor == "completed_latest".
#   Q2 (SOFT dependency): the probe is INJECTED and FROZEN HERE, so the husk's
#   `dispatch_intent` stamp NEVER becomes a hard dependency of this lane — when
#   the stamp is absent the caller simply does not wire it ⇒ None ⇒ the
#   structural fallback. The stamp is NOT needed for the `NEVER_DISPATCHED`
#   class (precedence-2 = I1 + I6 only).

def classify_instance_liveness(
    *,
    instance_id: str,
    instance_repository: Any,
    task_repository: Any,
    mission_obligation_reader: Callable[[str], bool | None] | None = None,
    graph_task_probe: Callable[[str], bool] | None = None,
    live_delivery_probe: Callable[[str], list[Any] | None] | None = None,
    report_obligation_probe: Callable[[str], bool | None] | None = None,
    final_report_probe: Callable[[str, str], bool | None] | None = None,
    bus_pending_probe: Callable[[str], int | None] | None = None,
    user_facing_root_probe: UserFacingRootProbe | None = None,
    now: datetime | None = None,
) -> LivenessVerdict: ...

#   final_report_probe — FINAL-REPORT PRESENCE for the (parent, child) pair;
#     bound to `ReportInjectionRepository.find_delivered_for_pair`
#     (`daemon/repositories/report_injection/repository.py:879`; DELIVERED ONLY
#     = INJECTED + TASK_DELIVERED). Args are `(parent_instance_id,
#     child_instance_id)` — a ONE-LINE DEVIATION from the Reviewer's one-arg
#     sketch (the delivered set is inherently pair-scoped, so the bound repo
#     method fixes the arity). Tri-state: True/False authoritative; None =
#     unreadable/fault — NEVER False (a fault cannot prove absence).
#   bus_pending_probe — PENDING watcher COUNT for the target; bound to
#     `DependencyWatcherRepository.count_pending_for_target`
#     (`daemon/repositories/dependency_bus/repository.py:477`). Tri-state: the
#     int is authoritative (`> 0` ⇒ an open bus obligation); None =
#     unreadable/fault — NEVER 0 (a fault never proves an empty bus).
#   I4(b) terminal witness — READ DIRECTLY via the injected `task_repository`:
#     `task_repository.get_by_instance(instance_id)` (`task/repository.py:708-723`),
#     filtered to status ∈ {completed, failed, cancelled}; `ORDER BY created_at
#     DESC` with deterministic tie-break `id DESC` (§8.2 I4 row; B5). No separate
#     probe parameter — the repository is already injected; the ordering and
#     tie-break are PINNED here so the flavour/TWP-17/drift-sink key are bound.

def classify_fleet_liveness(
    *, instance_ids: Sequence[str], **same_probes_as_above
) -> list[LivenessVerdict]: ...

def read_non_terminal_instance_ids(
    *, instance_repository: Any, statuses: Iterable[str] | None = None
) -> list[str]: ...
```

**Design constraints on the classifier (binding):**

1. **Pure / deterministic** — no wall clock (an explicit `now` is injected), no network, no global
   state, no logging inside the classifier (the caller logs). Every input is an injected callable.
2. **Never raises.** Every probe is wrapped; a raising probe ⇒ the affected candidate is
   *ineligible* and the fault is recorded (see §8.4).
3. **No behaviour change for existing callers** — the module is new and unreferenced by production
   code until a later lane adopts it. This lane's only consumer of the classifier is the **read
   surface** + the truth-surface feed from `reconcile_turn_mirror`.
4. **Pure read-side** — the classifier writes nothing, and no caller of it is allowed to treat a
   non-UNKNOWN class as an authorization to write without an explicit, separately-pinned gate.
5. **Every fact is an injected probe** — no wall clock, no globals, no ambient reads; the instance
   row arrives through the injected `instance_repository.get` (an **ORM row**, not a mapping — the
   P-5 traps in `phase1-plan.md` P1-2) and every other fact through an injected callable. The
   **tri-state root probe** (`user_facing_root_probe`) is part of this rule (**Q2**): it is
   injected and frozen **BEFORE** implementation, so the husk's `dispatch_intent` stamp is a
   **SOFT** dependency — never a hard schema dependency on an unmerged lane (see §8.5,
   `phase1-plan.md` P1-2, pin **LTC-23**).

### 7.1a `daemon/liveness_vocabulary.py` (NEW — the stdlib-only vocabulary leaf)

**File:** `daemon/liveness_vocabulary.py`, flat at the daemon root, sibling of `daemon/constants.py`.
**Imports nothing from `daemon.*`** — stdlib only.

**Owns:** `LivenessClass`, `LIVENESS_CLASS_VALUES`, the frozen flavor-token tuples, the
reason-token constants, and `LivenessVerdict`. `daemon/services/liveness_truth.py` keeps the
classifier, the drift sink and the fleet reader, and **imports** the leaf.

**Import direction (VC-5 — cycle-free by construction):**

    daemon/liveness_vocabulary.py  ← imported BY  daemon/services/liveness_truth.py
                                   ← imported LATER BY  daemon/services/mission_completion_authority.py
                                                      (FUTURE — `wi-d44d10cf`, Emperor-gated)
    daemon/repositories/*           → import NEITHER (the drift sink is wired BY the caller)

**Why the split is forced, not stylistic:** the classifier module **cannot** be stdlib-only — P1-3
mandates a `daemon.constants` import in the same module (`daemon/constants.py:1061-1066`) — while a
vocabulary that a repository-tier or authority-tier consumer may import must be. Two modules, two
import budgets. Precedent: `daemon/constants.py` is the established low-layer leaf and documents
the exact cycle hazard at `:1072-1075`.

**The one wording correction that rides with it (Architect §2(b)):** "stdlib only" is true only of
this **leaf**; the correct statement for the classifier module is **"no `daemon.repositories.*` /
`daemon.services.*` import"** (pin **LTC-01**). See `phase1-plan.md` P1-1.

### 7.2 `daemon/repositories/task/repository.py` (P1)

```python
def list_live_delivery_tasks_for_instance(self, instance_id: str) -> list[Task]
    # RESTORED verbatim in semantics from 93da27b29 (RF §3.1):
    #   status IN ('pending','running'), ANY task_type, ORDER BY created_at DESC.
    #   PAUSED is NOT live. The docstring MUST retain the a370b036 citation.

def child_has_recent_live_heartbeat(self, instance_id: str, threshold_seconds: int) -> bool
    # NEW, ADDITIVE. Same shape as child_has_recent_heartbeat BUT with
    #   Task.status IN ('pending','running') added to the predicate.
    # child_has_recent_heartbeat is LEFT UNTOUCHED.

def freshest_witness_at(self, instance_id: str) -> datetime | None
    # NEW. MAX over the instance's WITNESS rows:
    #   task.created_at, task.started_at, task.last_heartbeat_at,
    #   message_queue.enqueued_at
    # Returns None when the instance has NO witness row at all
    #   (⇒ UNKNOWN, never "stale").
    # Naive-UTC frame (DC-A fix), consistent with the sibling readers.

def freshest_witness_at_batch(self, instance_ids: Sequence[str]) -> dict[str, datetime | None]
    # NEW. Fleet form. A missing key ⇒ None ⇒ UNKNOWN.
```

`reconcile_turn_mirror` — gains one optional keyword-only `drift_sink: Callable[[dict], None] | None = None` (default `None`) — existing parameters and `FOR UPDATE` guards unchanged; the returned dict is a **strict superset** of the base shape (TWP-13). The drift elevation is internal (P1-7); the parameter is **additive and keyword-only**, so every existing caller is unaffected (RF §3's caller list).

### 7.3 `daemon/services/mission_record_reads.py` (P1) — the ONE mission predicate

```python
@dataclass(frozen=True, eq=False)
class MissionObligation:
    instance_id: str
    count: int          # 0 | N>0 | MISSION_READ_UNKNOWN (-1)
    unsettled: bool | None  # "has unsettled commission"; None ⇔ count == MISSION_READ_UNKNOWN
    source: str         # "enforce" | "inactive"

def read_mission_obligation(engine, instance_id) -> MissionObligation
    # THE single read. Mode-aware: if not mission_records_enforce_enabled():
    #     count = 0, unsettled = False, source = "inactive"   (a REAL false — the
    #     ladder is OFF, not unknown — matching manager.count_outstanding_commissions).
    # Else: count = count_outstanding_commissions(engine, instance_id)
    #       (the existing facade at :239-290 → anchor-scoped, advisory_excluded,
    #        cross-epoch, -1 on fault).
    #       unsettled = None if count == MISSION_READ_UNKNOWN else count > 0
    #       source = "enforce"

def anchor_has_unsettled_commission(engine, instance_id) -> bool | None
    # THE predicate. A thin adapter over read_mission_obligation:
    #   unsettled is None  → return None (UNKNOWN)
    #   otherwise          → return unsettled
```

**Why this shape (three decisions, each load-bearing):**

- **Mode-aware** (RF §1.2 AC-4) — the raw facade is mode-agnostic while
  `manager.count_outstanding_commissions` (`daemon/manager.py:14553`) short-circuits on
  `mission_records_enforce_enabled()`. A mode-blind shared predicate would **change the
  root-completion gate's behaviour** in `dry`/`off` mode. The mode gate is already imported by
  `mission_record_reads.py:83` → no manager dependency, no import cycle.
- **Count-shaped primitive + boolean adapter** — the gate needs the **count** (its block reason is
  `f"mission_commissions={mission_commissions}"`, `daemon/services/child_reports.py:3559`) while the
  watchdog needs a **tri-state boolean**. One read, two adapters, **one** authoritative copy of the
  fact. The gate's fail-open polarity is preserved exactly: `count == MISSION_READ_UNKNOWN` ⇒ the
  gate proceeds (POK/FC-5).
- **Identity anchor, documented** — `read_mission_anchor_instance_id` takes a **MISSION id**
  (RF §1.3 AA-1), so there is **no existing instance→anchor resolver**. The shared predicate uses the
  **identity anchor** (`instance_id` IS the anchor) — the shape both existing readers already
  assume (`count_outstanding_commissions_for_anchor(instance_id)`; the gate's
  `count_outstanding_commissions(instance_id)`). The watchdog's tree scan is therefore **narrowed**
  to anchor scope — the coverage delta is pinned by `F2-B` and recorded as Risk **R-4**.

### 7.4 `daemon/services/mission_live_guard.py` (P3) — the witness reader

```python
def _witness_reader_from(instance_repository) -> Callable[[str], datetime | None] | None
    # Derived INTERNALLY from instance_repository.engine (RF §1.3 AA-2: the
    # attribute is `.engine`, not `._engine`) — builds a TaskRepository over the
    # SAME engine and returns a freshest_witness_at bound method.
    # Returns None when instance_repository is None or exposes no engine.
```

`evaluate_mission_live` gains **one optional keyword** — `witness_reader: Callable[[str], datetime | None] | None = None` —
and, when it is `None`, derives the internal reader. **No caller changes** — **all** call sites
(12 per `phase3-plan.md` §10.4) are untouched. The zombie anchor becomes
`max(freshest_witness_at(member_id) for member in non_root_members)`, with the root's own witness as
the **childless-tree fallback** (the fallback CODE is at `mission_live_guard.py:945-949`; `:346-353`
is the docstring describing it).

**P3-2b — the member-alive leg's evidence gains a heartbeat witness (HOLD-strengthening).**
`_member_live_task_attempt_at` (`daemon/services/mission_live_guard.py:538`) adds
`task.last_heartbeat_at` to its evidence **for LIVE tasks only**, so a member whose turn started
>6 h ago but is heartbeating now HOLDS the tree. **"For LIVE tasks only" means "the member's
NON-TERMINAL tasks": the LIVE filter stays the canonical `NON_TERMINAL_TASK_STATUSES`
(`daemon/constants.py:1162-1167` = `{pending, running, paused, processing}`) and is NEVER narrowed
to pending/running** — narrowing it would drop `paused` / `processing` members and break the
"strictly HOLD-strengthening" promise (parity pin `PIN-MLG-W5d` / AC3.2d, `phase3-plan.md` §5.1).
The leg's **polarity is unchanged** (it still HOLDs on a member-probe error) and the **R-C4 60 s
recency threshold stays out of scope** (F-REVIVE's routed follow-up — O8). This is the P3 OQ-1
ruling (§14.1).

---

## 8. Classifier specification

### 8.1 The seven classes (verbatim vocabulary)

**RENAME MAPPING — POINTER: authoritative copy is plan-overview §1 (Round 2, W-H).**

| Former name | **Neutral name (current)** | Value (the contract) |
|---|---|---|
| *(see §1)* | **`STATUS_CLAIM_REFUTED`** | `status_claim_refuted` |
| *(see §1)* | **`DELIVERY_CARRIER_ABSENT`** | `delivery_carrier_absent` |

The former names appear in this plan set **only** as the left-hand side of the mapping above (or
in a clearly-marked former-name reference). The **judgement** the old names carried ("lie",
"reconcilable") is **not** lost — it becomes a **reason token** in `reasons` (the pattern §8.5
already uses for `completed_not_landed_child`) — while the **class name itself** carries no
consumer policy and no judgement (constraint **VC-1**, §8.6). The **flavors** are unchanged by the
rename.

| Class | Value | One-line meaning |
|---|---|---|
| `ALIVE_EXECUTING` | `alive_executing` | Something is running right now: a live graph task, or a live Task row with a fresh worker heartbeat. |
| `WAITING_LEGITIMATE` | `waiting_legitimate` | It is parked on purpose and the park is justified: live non-ghost descendants, an unsettled mission commission, or an open bus/report obligation. |
| `PAUSED` | `paused` | Operator- or cascade-paused. |
| `NEVER_DISPATCHED` | `never_dispatched` | Spawned and never given work — the canonical husk evidence says so. |
| `STATUS_CLAIM_REFUTED` | `status_claim_refuted` | The status claims active work but the durable evidence says the instance is already terminal. |
| `DELIVERY_CARRIER_ABSENT` | `delivery_carrier_absent` | The status is honest (running) but **nothing can deliver to it** — the carrier is missing. |
| `UNKNOWN` | `unknown` | The evidence is not available. A first-class answer, never a silent "fine". |

### 8.2 Inputs and trust rationale (every input, why it is trustworthy, and its fault behaviour)

| # | Input | Source | Trust rationale | Fault behaviour |
|---|---|---|---|---|
| I1 | Instance row (`status`, `parent_id`, `source_type`, `version`) | `instance_repository.get` | The durable row; the *only* source for what the status CLAIMS. | probe fault ⇒ the instance's own status is unknown ⇒ UNKNOWN |
| I2 | Live delivery tasks (ANY `task_type`) | `TaskRepository.list_live_delivery_tasks_for_instance` | Durable rows written by the task queue; PENDING/RUNNING ⇒ something is scheduled that can deliver. | probe fault ⇒ candidate ineligible ⇒ UNKNOWN if nothing else matched |
| I3 | Fresh worker heartbeat on a LIVE task | `TaskRepository.child_has_recent_live_heartbeat` | Durable; `last_heartbeat_at` is written by `update_heartbeat` (`daemon/repositories/task/repository.py:4322`, write `:4350`) and by the claim (`:3683`). **Live-only** — a COMPLETED row's stale heartbeat is not evidence of life. | probe fault ⇒ candidate ineligible |
| I4 | **Witness family — TWO durable reads** | (a) **RECENCY** — `TaskRepository.freshest_witness_at` · (b) **TERMINAL-STATE** — `TaskRepository.get_by_instance(instance_id)` (`daemon/repositories/task/repository.py:708-723`; **BOUND SOURCE — B5 closure**), filtered to status ∈ {completed, failed, cancelled} | Durable: (a) `task.created_at` / `started_at` / `last_heartbeat_at` + `message_queue.enqueued_at` — the POK-mandated anchor, **never** `instances.last_activity_at`; (b) the Task row's own terminal status — the **positive** "the work is done" evidence. **(b) ordering is PINNED — and ENFORCED IN THE SQL, not reader-side (Ratification R2):** P1-6 changed the method's SQL to `ORDER BY col(Task.created_at).desc(), col(Task.id).desc()` — newest-first with the tie-break `id DESC` as the **second ORDER BY column** (`daemon/repositories/task/repository.py` working tree `:731`, inside the method whose base span is `:708-723`; at base `3b71dd0c3` the method ordered by `created_at DESC` alone — base `:721`). Among rows with equal `created_at` the **database** returns the greatest `id` first; there is **no reader-side tie-break** — the classifier, the drift sink and P3's sweep consume the rows in the order the query returns them. This matches the sweep's `(created_at DESC, id DESC)` at `:326` and `PIN-SRS-C1I-TIEBREAK`, so the classifier and sweep cannot disagree on a tie. | (a) feeds the P3 sweep's witness anchor (the 6 h horizon) and §8.4's "witnesses were destroyed" trigger; (b) is precedence 5's **terminal witness** (the refutation's positive evidence) and fixes the flavour (`completed_latest` vs `failed_or_cancelled_latest`), TWP-17, the drift sink's `latest_terminal_state` key (phase1:147) and D3.8's Class-1(i) gate. | either read `None` / unreadable ⇒ the candidate that requires it is **ineligible** ⇒ UNKNOWN (never "stale", never "not terminal") |
| I5 | Mission obligation | `mission_record_reads.anchor_has_unsettled_commission` | Mission records; anchor-scoped, advisory-excluded, cross-epoch, **mode-aware**. | `None` ⇒ candidate ineligible (⇒ UNKNOWN if nothing else matched) |
| I6 | Never-dispatched evidence | `instance_repository.filter_never_dispatched_ids` | The **canonical** husk predicate — called, never re-implemented (F-HUSK). | probe fault ⇒ candidate ineligible |
| I7 | Tree membership | `instance_repository.get_tree_ids_permanent` | Permanent lineage survives revive; the "permanent" mode is the one the watchdog already uses. | probe fault ⇒ candidate ineligible |
| I8 | Live graph task | `manager.has_live_graph_task` | **ASYMMETRIC authority** — it reads the **in-process** `_graph_tasks` map (`daemon/manager.py:7384`, body `:7425-7427`). **Positively** (`True`) it is authoritative: a live graph task IS running work ⇒ it MAY conclude `ALIVE_EXECUTING` and MAY suppress a hang notice. **Negatively** (`False`) it is **NOT** authoritative: under a multi-worker daemon another process's task is invisible ⇒ `False` may be a **lie of omission**, so it MUST NEVER be the sole basis of a negative class (RF §9 U-4). | `False` ⇒ "no evidence of execution", never decisive alone; the probe must not raise |
| I9 | Final-report presence — the **`final_report_probe`** | `ReportInjectionRepository.find_delivered_for_pair` (`daemon/repositories/report_injection/repository.py:879`) — the DELIVERED set (INJECTED + TASK_DELIVERED) for the **(parent, child) pair** | Durable delivery evidence, pair-scoped; the int/bool is authoritative. | probe fault (`None`) ⇒ **precedence 6** (`DELIVERY_CARRIER_ABSENT` — the ONLY candidate that requires I9) is ineligible (it requires "no final report" — an unreadable report set cannot prove absence); pair = `(row.parent_id, instance_id)`; empty/absent `parent_id` ⇒ I9 ineligible ⇒ **precedence 6** is ineligible ⇒ `UNKNOWN` — **precedence 5 does NOT require I9** (§8.3's note below the table), so an I9 fault leaves precedence 5's class unchanged |
| I10 | Unfulfilled obligation (mission / bus / report) | **I5 ∨ (`bus_pending_probe` > 0) ∨ (`report_obligation_probe` is True)** — the bus leg is `DependencyWatcherRepository.count_pending_for_target` (`daemon/repositories/dependency_bus/repository.py:477`, int authoritative; `None` = fault, never 0) | A durable "something is owed" statement. **`report_obligation_probe` is the UNFULFILLED-obligation input; it is NEVER wired as I9** (wiring it both ways would be ¬p ∧ p). **I10 FOLDS I5** — the mission leg is I5 (`anchor_has_unsettled_commission`), so I5 is NOT listed separately in precedence 6's required-input set. | probe fault ⇒ `DELIVERY_CARRIER_ABSENT` ineligible — **including a fault in the I5 (mission) arm**: I10 is UNKNOWN if ANY disjunct is unknown (MOP-06 / MOP-07: the mission reader returns `None`, never `False`) |
| **I11** | **User-facing-root decision** (the tri-state `user_facing_root_probe`, §7.1) | **INJECTED** — the husk's `dispatch_intent` stamp when it exists, otherwise the structural fallback (`parent_id` empty ∧ `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT`, `daemon/tools/instance.py:3480`) | **Tri-state; AUTHORITATIVE when present.** It bears on **no** class: it is consulted **only** for `klass == STATUS_CLAIM_REFUTED` **and** `flavor == "completed_latest"` (the `policy_exempt` derivation, §8.5). **Q2:** the stamp is a **SOFT** dependency — its absence downgrades the derivation to the structural fallback and never blocks a class. | `None` ⇒ structural fallback; `False` ⇒ `policy_exempt=False` even for a structurally-root-shaped row; **raise** ⇒ `policy_exempt=False` (an exemption can never be **proven** from a failed read), the fault token recorded in `reasons`, and the **CLASS unchanged** (this probe is in no candidate's required-input set) |

**Trust rule (binding):** *a NEGATIVE class may only be concluded from durable evidence. The two
non-authoritative inputs (I8 `has_live_graph_task`, and any in-memory probe) may **corroborate**
positively — I8 may conclude `ALIVE_EXECUTING` on `True` — but never **conclude** a negative.*

### 8.3 The classification decision table (precedence + preconditions)

Precedence is **top-down**; the first candidate that is *eligible* (all its required inputs were
readable) **and** *true* wins. A candidate whose required input faulted is **skipped** (and the fault
recorded). If no candidate is eligible-and-true ⇒ `UNKNOWN`.

| Precedence | Class | Required inputs | Precondition (ALL must hold) | `flavor` | `policy_exempt` |
|---|---|---|---|---|---|
| 1 | `PAUSED` | I1 | `status == PAUSED` | `None` | `False` |
| 2 | `NEVER_DISPATCHED` | I1, I6 | the canonical `filter_never_dispatched_ids([instance_id])` contains the id | `None` | `False` |
| 3 | `ALIVE_EXECUTING` | I1, I2, I3, I8 | (I8 `has_live_graph_task` is True) **OR** (I2 returned ≥1 live task **and** I3 reports a fresh heartbeat on a live task) | `graph_task` \| `live_task_fresh_heartbeat` | `False` |
| 4 | `WAITING_LEGITIMATE` | I1, I5, I7, I10 | (`status ∈ PARKING_STATUSES = {waiting_children, queued}` — a WC/active instance) **AND** ( ≥1 live non-ghost descendant **OR** I5 is True **OR** an open bus/report obligation exists ). **`idle` is NOT a parking status — LEADER RULING (Ratification R4):** an `idle` instance holding an outstanding commission lands on `UNKNOWN`, never here; `idle` is the spawn state (its only writer is the spawn INSERT), so an idle instance with a commission is a contradiction, and widening the set would classify never-dispatched instances as "legitimately waiting" — the husk lane's population (D2 / D7.2, §13.2), not this lane's (risk R-16) | `live_descendants` \| `mission_commission` \| `bus_obligation` \| `report_obligation` | `False` |
| 5 | `STATUS_CLAIM_REFUTED` | **I1, I2, I4** — I4 here = **I4(b)**, the **terminal-witness** evidence (the instance's latest terminal Task row ∈ {completed, failed, cancelled}, read via the BOUND source `TaskRepository.get_by_instance` — §8.2 I4 row: `ORDER BY created_at DESC`, tie-break `id DESC`); unreadable ⇒ the candidate is **ineligible** ⇒ UNKNOWN (never "stale") | `status ∈ CLAIMING_ACTIVE` (`running`, `waiting_children`, `queued`) **AND** I2 returned **NO** live delivery task (the durable "no live work" read — §8.5's revive-stalled shape; a faulting I2 ⇒ the candidate is ineligible ⇒ UNKNOWN — LTC-09) **AND** the latest terminal witness for the instance is COMPLETED / FAILED / CANCELLED **AND** the instance is **not** currently executing (precedence 3 did not match — with I2 readable-and-empty the durable arm of #3 cannot hold; **I8 `True` still wins at #3**, positive-only — LTC-17) | `completed_latest` \| `failed_or_cancelled_latest` | `True` **only** for `completed_latest` **and** a user-facing ROOT (D7.9, §8.5); `False` otherwise |
| 6 | `DELIVERY_CARRIER_ABSENT` | **I1, I2, I8, I9, I10** — **I10 folds I5** (I10 = I5 ∨ `bus_pending_probe` > 0 ∨ `report_obligation_probe` is True); a fault in **ANY** I10 disjunct ⇒ I10 is UNKNOWN ⇒ this candidate is **ineligible** ⇒ UNKNOWN (LTC-10 / LTC-11 / LTC-28) | `status == running` **AND** I8 is False **AND** I2 returned **no** live delivery task **AND** I9 says **no final report** **AND** an unfulfilled obligation exists whose Task row is missing | `no_carrier_running` | `False` |
| 7 | `UNKNOWN` | — | no eligible-and-true candidate | `None` | `False` |

**RENAME MAPPING in this table — POINTER: authoritative copy is plan-overview §1 (Round 2, W-H).**
The **values** (`status_claim_refuted`, `delivery_carrier_absent`) are the contract every consumer,
pin and test name uses.

**I9 ∧ I10 are DISTINCT probes (Round 2, C-3):** precedence 6's meaning is **unchanged** — I9 (the
final-report PRESENCE pair-read, `find_delivered_for_pair` :879) and I10 (the UNFULFILLED-obligation
input: I5 ∨ bus-pending > 0 ∨ `report_obligation_probe` is True) are two separate injected probes;
`report_obligation_probe` is **never** wired as I9 (that would be ¬p ∧ p).

**Precedence 5's required-input set — why I9 and I8 are NOT in it (Round 2, B4 — ONE unified set).**
The required-input set for `STATUS_CLAIM_REFUTED` is **I1, I2, I4** — the *same* set in §8.6's
durable-core table and in `phase1-plan.md` P1-2:
- **I1** — the instance row (what the status CLAIMS);
- **I2** — the live-delivery set: it must be **readable** (a faulting I2 ⇒ the candidate is
  ineligible ⇒ UNKNOWN — LTC-09; you cannot refute a running status claim without proving there is
  no live task) **and empty** (the durable "no live work" read — §8.5's revive-stalled shape:
  "status running, **no live work**, no terminal witness" ⇒ **not** `STATUS_CLAIM_REFUTED`);
- **I4(b)** — the terminal-witness evidence (the instance's latest terminal Task row ∈ {completed,
  failed, cancelled}), read via the **bound source** `TaskRepository.get_by_instance` (`task/repository.py:708-723`; `ORDER BY created_at DESC`, tie-break `id DESC` — §8.2 I4 row); unreadable ⇒ ineligible ⇒ UNKNOWN (never "stale").
**I9 is NOT required** — it is precedence 6's pair-scoped "no final report" input, and the pair
`(row.parent_id, instance_id)` is **unavailable for a ROOT** (§8.2's I9 row) ⇒ requiring I9 here
would make the §14.1 **D3** / **O15** / **TWP-17** root-failure observation **unreachable** — a
DEAD pin. A faulting I9 therefore leaves precedence 5's class **unchanged**, exactly as §8.2's I11
row and **LTC-23** already state for a probe outside a candidate's required-input set.
**I8 is NOT a required input either** — it is a **positive-only guard**: `I8 True` ⇒ precedence 3
(`ALIVE_EXECUTING`) wins; `I8 False` is **never** decisive for a negative (§8.2's trust rule,
**LTC-17**). The durable "not currently executing" read is **I2-empty**, not I8.

**Ordering rationale (stated so a reviewer can falsify it):**

- `PAUSED` first: a paused instance is definitionally parked by the operator — no other class may
  shadow it.
- `NEVER_DISPATCHED` second: it is a **factual** statement about the instance's history; it is
  cheaper and more durable than any liveness question.
- `ALIVE_EXECUTING` third: a live carrier **outranks** every lie — a revived instance that really is
  running is alive, even if a stale terminal witness exists.
- `WAITING_LEGITIMATE` fourth: a **justified** park outranks a lie — a WC parent whose children are
  genuinely running is waiting, not lying.
- `STATUS_CLAIM_REFUTED` before `DELIVERY_CARRIER_ABSENT`: the refuted-status claim is a
  **positive** claim (terminal evidence exists); carrier-absence is an **absence** claim (no
  completion evidence). Positive evidence must win, and their discrimination uses the same evidence
  set — if that set is unreadable, both are ineligible ⇒ UNKNOWN.
- `DELIVERY_CARRIER_ABSENT` before `UNKNOWN`: the whole point of the surface is to *name* the
  carrier-absence rather than leave it as a silent unknown.

### 8.4 UNKNOWN — exact behaviour (binding)

`UNKNOWN` is produced when **any** of:

- a **required probe raised** (a DB error, a repo probe raising, an unavailable cross-process state)
  — the candidate that **requires** that probe is **ineligible** and skipped (§8.3's precedence); if
  no other candidate is eligible-and-true the verdict is `UNKNOWN`. A probe that is in **no**
  candidate's required-input set (e.g. I11) leaves the class **unchanged** (**LTC-23**);
- the **witnesses were destroyed** (no witness row at all ⇒ **I4(a)** returns `None`);
- the **live graph state is cross-process/unavailable** *and* it is the only discriminating input;
- **no candidate matched** and no fault was recorded (`unknown_reason = "no-candidate-matched"`) —
  incl. an **`idle`** instance holding an outstanding commission (`idle` ∉ `PARKING_STATUSES` — LEADER
  RULING R4, §8.3 row 4 / risk R-16).

**Exact shape of an UNKNOWN verdict:**

| Field | Value on UNKNOWN |
|---|---|
| `klass` | `LivenessClass.UNKNOWN` |
| `flavor` | `None` |
| `policy_exempt` | `False` — UNKNOWN is **never** exempt (fail-closed BUSY) |
| `reasons` | non-empty; one human-readable line per fault, in probe order |
| `witnesses` | whatever was **successfully** read — partial evidence is **preserved**, never discarded |
| `unknown_reason` | a non-empty **machine token**, kebab-case, e.g. `probe-fault:task_repository.list_live_delivery_tasks_for_instance`, `no-witness-rows`, `no-candidate-matched`, `graph-state-unavailable` |

**Consumer semantics on UNKNOWN (binding, one rule per consumer family):**

| Consumer family | UNKNOWN means | Why |
|---|---|---|
| Recency / hang checks (watchdog W-B, stale sweep, mission-live guard) | **BUSY** — do not declare the instance idle, do not terminalize, do not emit a hang notice. | POK `idle-gate-01-witness-recency-anchor`: **fail CLOSED (BUSY)**. |
| Wedge notices | **No notice.** The episode is left **untouched** (never closed on an unknown). | The W-B doctrine: *"a false wedge notice is the harm."* |
| Mission gate (`_root_completion_gate`) | **Proceed (fail-open)** — `MISSION_READ_UNKNOWN = -1` keeps its existing polarity (FC-5). | F-CORE: the mission leg's polarity is frozen. |
| Re-dispatch / mint | **Never.** UNKNOWN never authorizes a write. | The surface is read-side; a write needs a separately-pinned gate. |

**Visibility (binding):** an UNKNOWN verdict is **never silent** — the read surface returns it, the
caller logs it at **WARNING** with the `unknown_reason` token, and the fleet read surface counts it.
`UNKNOWN` is never collapsed into `False`/idle by any consumer.

### 8.5 The D7.9 `policy_exempt` derivation (structural, no config knob)

**THREE guards, ONE definition (Architect Q2, constraint 2):**

```
policy_exempt = (klass == STATUS_CLAIM_REFUTED)          # guard 1 — the class
                and (flavor == "completed_latest")        # guard 2 — the flavor
                and is_user_facing_root(instance.parent_id, instance.source_type)   # guard 3 — the root
```

- `is_user_facing_root` = the husk's Gate-0 order: the **intent stamp** decides if present; absent ⇒
  `_is_user_facing_root` (`daemon/tools/instance.py:3483`), whose two halves are fail-closed (a
  non-root is never user-facing; an unknown `source_type` is never user-facing). The **intent stamp**
  does not exist yet in the tree (RF §9 U-1) — this lane therefore uses the structural fallback and
  **cites the husk's Gate-0 order in the code comment**; when the husk lands its stamp, the stamp
  wins (Q2).
- **Q2 — the stamp arrives through the FROZEN, INJECTED, TRI-STATE probe `user_facing_root_probe`
  (§7.1, input I11).** The dependency is **SOFT**, never hard:
  - probe `None` (no stamp present) ⇒ the **structural fallback** applies
    (`parent_id` empty **AND** `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT` —
    `daemon/tools/instance.py:3480`);
  - probe `False` ⇒ `policy_exempt = False` **even** for a structurally-root-shaped row;
  - probe **raises** ⇒ `policy_exempt = False` (an exemption can never be **proven** from a failed
    read), the fault token recorded in `reasons`, and the **CLASS unchanged** (this probe is in no
    candidate's required-input set).
  - The probe is consulted **only** for `klass == STATUS_CLAIM_REFUTED` **and**
    `flavor == "completed_latest"`. The `NEVER_DISPATCHED` class (precedence 2) needs **only**
    I1 + I6 ⇒ the stamp is **NOT** needed for it.
  - The husk hand-off is a **one-line caller-side wiring** of an adapter the husk owns (the
    mismatch between "dispatch intent" and "root-ness" is absorbed **in the adapter**, never in the
    vocabulary); when the husk lands a `never_dispatched_state_expr` beside — rather than composed
    into — the canonical `filter_never_dispatched_ids`, the **call site** changes by at most one
    line and the `witnesses` map records **which** predicate was consulted
    (`"never_dispatched_predicate"`, P-11).
- A **completed-latest CHILD** ⇒ `policy_exempt = False` and the reason token
  **`completed_not_landed_child`** (the husk's `COMPLETED_NOT_LANDED_CHILD` classification code,
  surfaced as a reason string — **not** as a flag).
- A **failed-or-cancelled-latest** instance ⇒ `policy_exempt = False` (the husk's Gate 1 owns the
  repair; this lane only **labels** it).
- A **revive-stalled** instance (status running, no live work, no terminal witness) ⇒ not
  `STATUS_CLAIM_REFUTED`; it is `DELIVERY_CARRIER_ABSENT` if an unfulfilled obligation exists, else
  UNKNOWN — `policy_exempt = False` in both.

**RENAME MAPPING — POINTER: authoritative copy is plan-overview §1 (Round 2, W-H).**

---

## 8.6 The vocabulary's adoptability contract (Architect Q4 — six constraints, six pins)

**Why this section exists:** the vocabulary is designed to be **ADOPTED** by the future
`MissionCompletionAuthority` (`wi-d44d10cf`, Emperor-gated), **not replaced** by it. The leaf split
(§7.1a) makes that adoption cycle-free by construction.

**Namespace note (replaced in Round 2 — C-6):** IDs renamed in Round 2 (C-6): `VC-n` were `C-1…C-6` here; `CM-n` were `C-1…C-15` in §9; `P1C-n`/`P2C-n` were the phase files' `C-n`; `SC-n` were `S1…S13` in §2.1.

| # | Constraint | Why |
|---|---|---|
| **VC-1** | The vocabulary encodes **no gate polarity, no block reasons, no consumer policy**. `policy_exempt` is *derived* (§8.5), never a class member. | F-CORE freezes per-leg polarity; the gate's and the watchdog's polarity on the *same* leg is opposite in three places (bus, mission, obligations). The authority's "declared per-leg polarity" is the only place that divergence may live. |
| **VC-2** | Every class has a **durable core**; non-durable inputs are **additive-only toward `alive_executing`** and never establish a negative class. | §8.2 trust rule; makes the authority's durable-only reading a **coarsening, never a contradiction**. |
| **VC-3** | **Total over non-terminal instances**; `unknown` is the only residual, and its scope is stated as *"no liveness-relevant candidate matched"* — **not** "evidence unavailable". | Three measured shapes have no class today (message_queue `pending_count`; armed job watch; live-delivery-with-stale-heartbeat). The adoption contract must say so, or they become the authority's silent UNKNOWN. |
| **VC-4** | A leg's **UNKNOWN maps to our `unknown`, never to a negative class**. | The gate fails open on a fault (proceeds); we must *withhold*, not conclude. |
| **VC-5** | **Import direction:** leaf ← classifier, leaf ← authority; repositories import neither. | Cycle-freedom by construction (§7.1a's diagram). |
| **VC-6** | The **leg → class table is a DOCUMENTED reference, asserted partial — R-14**: `PIN-6` asserts only what is mechanically checkable (every "Our class" cell ∈ `LIVENESS_CLASS_VALUES`; every flavor cell ∈ the frozen flavor tokens; the L5 obligations row carries the **R-14** residual marker). The prior "reproduced EXACTLY by the classifier's own mapping" claim is **DROPPED** — the classifier has no leg→class mapping artifact, and parity with a non-existent artifact is unimplementable. | D2-12 already omitted one leg and mis-mapped one *in prose*; prose is not evidence — but a table cannot be pinned to a mapping artifact that does not exist either. |

**Per-class durable core (VC-2):**

| Class (neutral name) | DURABLE CORE (must hold) | NON-DURABLE GUARD (may only add) |
|---|---|---|
| `paused` | I1 `status == paused` | — |
| `never_dispatched` | I6 — `filter_never_dispatched_ids` (`instance/repository.py:1007-1107`): `idle ∧ version=1 ∧ ¬∃msg ∧ ¬∃task` | — |
| `alive_executing` | I2 ∧ I3 (live task row ∧ fresh **live** heartbeat) | I8 `has_live_graph_task` True — **positive-only** |
| `waiting_legitimate` | I1 `status ∈ PARKING_STATUSES = {waiting_children, queued}` (`idle` **excluded** — LEADER RULING R4: an idle instance holding a commission is a contradiction ⇒ `unknown`, never this class) ∧ (I5 ∨ I10 (bus/report) ∨ (I7 ≥ 1 live non-ghost descendant)) | — |
| `status_claim_refuted` | I1 `status ∈ {running, waiting_children, queued}` ∧ **I2 (NO live delivery task — the durable "no live work" read)** ∧ **I4(b) (the latest terminal witness ∈ {completed, failed, cancelled})** | **I8 `True` ⇒ precedence 3 wins** (positive-only; `I8 False` is never decisive on its own — LTC-17); the durable "not currently executing" read is **I2-empty** — **R2 / ARCH-1: THE PLAN WINS.** `architecture-recommendation.md:195` omits I2 from this durable core; this row governs: **I2 IS in the durable core**, and an I2 fault ⇒ the candidate is **ineligible** ⇒ UNKNOWN, **never** a false refutation. The arch doc is READ-ONLY and is not edited by this lane. |
| `delivery_carrier_absent` | I1 `status == running` ∧ I2 empty ∧ I9 (no final report) ∧ I10 (an obligation whose Task row is missing; **I10 folds I5**) | I8 False (redundant for durability; never load-bearing alone — LTC-17) |
| `unknown` | residual — no eligible-and-true candidate | — |

**The frozen 6-gate-leg + 5-wake-leg → class table (VC-6 — this IS the subject of `PIN-6`):**

| Gate leg (`child_reports.py`) | Polarity | Our class | Our fault behaviour |
|---|---|---|---|
| L1 bus `:3499` | fail-OPEN | `waiting_legitimate` / `bus_obligation` | disjunct ineligible ⇒ `unknown` if nothing else |
| L2 mission `:3555` | fail-OPEN (`-1` ⇒ proceed) | `waiting_legitimate` / `mission_commission` | I5 `None` ⇒ ineligible ⇒ `unknown` |
| L3 tree-liveness `:3606` | guard exception fail-OPEN; member-probe-error ⇒ **HOLD** | `waiting_legitimate` / `live_descendants` | `verdict.error` ⇒ `unknown`, never negative |
| L4 pending_count `:3632` | raises ⇒ caller-wrap fail-OPEN | **no class** (message_queue rows are not task rows) — VC-3 gap | — |
| L5 obligations (the obligations leg — `LEG 6` in the gate's own numbering) `:3646-3712` (return block `:3707-3712`) | **fail-CLOSED** (HOLD) | `waiting_legitimate` / `report_obligation` | I9 ineligible ⇒ `delivery_carrier_absent` ineligible ⇒ `unknown` — *opposite* of the gate's HOLD on the same leg |
| L6 freshness `:3714-3720` | best-effort empty | none (I4(a) is the *witness* anchor) | — |

| Wake leg (`watchdog:1203-1207`) | Our class | UNKNOWN routing |
|---|---|---|
| `live_delivery_task` | `alive_executing` **only** with a fresh live heartbeat; live row + stale heartbeat ⇒ no class (VC-3 gap) | P2-1 makes a missing probe `None` ⇒ `unknown` |
| `armed_job_watch` | **no class** (not in I2/I5/I7/I10) — VC-3 gap | raise ⇒ `unknown` |
| `open_report_obligation` | `waiting_legitimate` / `report_obligation` | raise ⇒ `unknown` |
| `resumable_descendant` | `waiting_legitimate` / `live_descendants` | `verdict.error` ⇒ `unknown` |
| `unsettled_mission_commission` | `waiting_legitimate` / `mission_commission` | raise / `None` ⇒ `unknown` (P2-2) |

**NOTE — the gate-leg column above is the CORRECTED six-leg set (P-1).** The prior map covered only
**five** legs and mis-mapped one ("freshness → Leg 3" — WRONG: Leg 3 is the **parent-only** open
report obligation, so freshness has **no** wake counterpart and its wake is the *remedy*). The
obligations leg has **no** watchdog counterpart either ⇒ that gap is the named residual **R-14**.
The authoritative prose-level map with polarities and residuals lives in `phase2-plan.md` **D2-12**
(**six** rows) and is pinned per row by **F2-C**.

---

## 9. Consumer map (which phase consumes which P1 symbol)

| # | Consumer | Phase | P1 symbol consumed | Change | Polarity preserved |
|---|---|---|---|---|---|
| CM-1 | watchdog Leg 1 `_leg_live_delivery_task` (`:1357-1381`) | P2 | `TaskRepository.list_live_delivery_tasks_for_instance` | absent ⇒ **UNKNOWN** (was `False`); raising probe ⇒ UNKNOWN | notices become **more** conservative (fewer false notices) |
| CM-2 | watchdog Leg 5 `_leg_unsettled_mission_commission` (`:1588-1620`) | P2 | `mission_record_reads.anchor_has_unsettled_commission` | replaces `find_outstanding_commission_for_worker` | UNKNOWN on fault ⇒ **no notice** |
| CM-3 | watchdog W-B `_has_recent_heartbeat` (`:1624-1775`, getattr `:1745`) | P2 | `TaskRepository.child_has_recent_live_heartbeat` + `manager.has_live_graph_task` (POSITIVE-ONLY witness) | live-tasks-only; `True` ⇒ suppress the hang notice; `False` ⇒ no evidence, never decisive for a negative; a raising probe ⇒ UNKNOWN ⇒ suppressed + counted | a COMPLETED child's stale heartbeat no longer suppresses the hang notice; `True` still suppresses it; `False` never concludes a negative |
| CM-4 | watchdog carrier `_has_live_carrier_task` (`:1089-1170`) | P2 | `TaskRepository.list_live_delivery_tasks_for_instance` (widened) + `constants.TERMINAL_INSTANCE_STATUSES` | the three inconsistent fallbacks normalize to UNKNOWN (the **TRUE** base triple is `True`/`True`/`None` — no repo ⇒ `True` at `:1130-1135`; missing method ⇒ `True` at `:1143-1148`; raise ⇒ `None` at `:1153-1161`; RF §1.2 AC-2) | UNKNOWN ⇒ no notice |
| CM-5 | watchdog wedge ratchet `_wedge_code_still_holds` NO_LIVE_CARRIER (`:1035-1039`) | P2 | CM-1's probe + `TERMINAL_INSTANCE_STATUSES` + the wake-source verdict | ratchet **clears** when terminal **OR** a legitimate wake source exists **OR** any live delivery task exists | the episode can now end — the A3 fix |
| CM-6 | watchdog tick observability (`:2180`, `:2739`, `:2913`) | P2 | — (self-contained) | wedge notice count + deduped-suppression count reach the loop log | additive |
| CM-7 | `child_reports._root_completion_gate` mission leg — the delegation block inside `_count_outstanding_mission_commissions` (`:3395-3435`); the call site `:3555-3559` stays byte-identical | P2 | `mission_record_reads.read_mission_obligation` | the count now comes from the shared, mode-aware primitive, replacing the second fail-open duck-type of the A1 class | **fail-open preserved**: `-1` ⇒ proceed (FC-5) |
| CM-8 | `report_delivery_recovery` lane 7 retirement (`:3582-3670`, `:3672`) | P2 | `mission_record_reads.anchor_has_unsettled_commission` | one-shot, idempotent, guarded re-evaluation of the mission's **anchor** instance. **Anchor resolution (Round 2, C-5):** the anchor = `read_mission_anchor_instance_id(engine, commission.mission_id)` (`daemon/services/mission_record_reads.py:142`; fail-open `None`) and the engine = `self._manager._engine` — RDR holds **no** `_engine` of its own (`__init__` `:749` stores `self._manager`; `InstanceManager` sets `self._engine` at `daemon/manager.py:853`/`:859`); anchor `None` ⇒ **NO re-evaluation** + counted (`mission_settled_reevaluation_skips` +1, reason `anchor_unresolved`). **The commissioner fallback is REMOVED** (commissioner ≠ anchor ⇒ the ANCHOR is woken; pins `PIN-F2G-08` / `PIN-F2G-09`). **Also amends the module's LANE-6 EXCEPTION header (`:115-134`) to name the SECOND sanctioned direct `enqueue_message` caller (`_re_evaluate_mission_anchor`)** — the seam-(a) prohibition is unchanged for every other caller; pin `PIN-F2G-10`. | no loop (P2-7 + pin `F2-G`) |
| CM-9 | `mission_live_guard` zombie anchor (`:884-885`, `:932`) | P3 | `TaskRepository.freshest_witness_at` (via the internally derived reader) | `instances.last_activity_at` ⇒ witness rows | member-probe-error ⇒ **HOLD** stays (FC-5) |
| CM-9b | `mission_live_guard` member-alive leg — `_member_live_task_attempt_at` (`:538`) | P3 (P3-2b) | `TaskRepository.child_has_recent_live_heartbeat`'s live-task heartbeat evidence | the leg's evidence gains `task.last_heartbeat_at` for the member's **non-terminal** tasks — the canonical `NON_TERMINAL_TASK_STATUSES` filter is **preserved, never narrowed** (`PIN-MLG-W5d`) | a strictly **stronger HOLD**; the polarity is unchanged and R-C4's 60 s threshold stays out of scope |
| CM-10 | `stale_running_sweep` (`:539`, `:656-673`, `:322-332`) | P3 | `TaskRepository.child_has_recent_live_heartbeat` + `freshest_witness_at` + the **classifier's precedence-6 inputs** — the exclusion leg wires the two NEW probes (`final_report_probe` = `find_delivered_for_pair` :879, `bus_pending_probe` = `count_pending_for_target` :477) so the `DELIVERY_CARRIER_ABSENT` verdict it consumes is fully evidence-backed | witness-anchored recency + a **`DELIVERY_CARRIER_ABSENT` exclusion** leg | the sweep must not terminalize a `DELIVERY_CARRIER_ABSENT` instance |
| CM-11 | `daemon/manager.py:17086-17094` | P3 | `instance_repository.transition_status_if` (the **CAS** form — `allowed_from=RESUME_FAILURE_ALLOWED_FROM` where **`RESUME_FAILURE_ALLOWED_FROM = ("running",)`**; WC excluded: the resume path flips PAUSED→RUNNING before dispatch, so a WC row receiving ERROR would be the exact mini-terminal-writer shape the CAS prevents — `phase3-plan.md` D3.12 governs; pin `PIN-MGR-CAS-ALLOWED-FROM` pins the exact tuple) | the dead `update_instance` call + the `except: pass` | the status now actually becomes `ERROR` **and only from a resume-eligible status**; the failure is logged, never swallowed |
| CM-12 | `reconcile_turn_mirror` drift (`:3386-3389`, `:3402-3407`) | P1 | the truth-surface feed | DEBUG ⇒ structured WARNING + feed; the reconciler gains **one optional keyword-only** `drift_sink: Callable[[dict], None] | None = None` (default `None`) — **additive** (§7.2) | the `turn_transitions` contract and the `FOR UPDATE` snapshot guards are **unchanged**; the existing parameters and the returned dict's base shape are unchanged (the returned dict is a strict superset — **TWP-13**) |
| CM-13 | the read surface (new) | P1 | `classify_instance_liveness` / `classify_fleet_liveness` / `read_non_terminal_instance_ids` (the type surface lives in the leaf `daemon.liveness_vocabulary`); the frozen §7.1 signature now carries the two NEW probes — **`final_report_probe`** (pair-scoped final-report PRESENCE, `find_delivered_for_pair` :879) and **`bus_pending_probe`** (`count_pending_for_target` :477) — both wired tri-state with `None` = fault | — | **no existing caller changes behaviour** |
| **CM-14** | the **user-facing-root** decision (`policy_exempt` only) | P1 | the **frozen, injected, tri-state** `user_facing_root_probe` (§7.1, input I11) | the probe is **injected**, never read from a schema column ⇒ the husk's `dispatch_intent` stamp is a **SOFT** dependency (**Q2**) | the stamp's absence downgrades the derivation to the **structural fallback** (`parent_id` empty ∧ `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT`, `daemon/tools/instance.py:3480`); a raise ⇒ `policy_exempt=False` and the **class unchanged**; pin **LTC-23** |
| **CM-15** | the **vocabulary leaf** (the future authority's adoption surface) | P1 | `daemon.liveness_vocabulary` (`LivenessClass`, `LIVENESS_CLASS_VALUES`, the flavor tokens, the reason tokens, `LivenessVerdict`) | the leaf imports **nothing** from `daemon.*`; the classifier imports it; repositories import **neither** | cycle-free **by construction** (constraint **VC-5**, §8.6); pins **PIN-1…PIN-6** |

---

## 10. Verification plan (pin families)

**Binding discipline** (POK `mutproof-01-head-throwaway-targeted-mutation` /
`verify-01-red-receipt-overlay` / `review-01-remeasure-base-red-claims`):

- **head-GREEN leg** — the pin is GREEN at the lane head.
- **base-RED leg** — measured under the **Base-leg import-provenance step** below (**AUTHORITATIVE
  — Round 2, C-1; the phase files CITE this step, they never restate it**). The base sha is
  `3b71dd0c3` (`origin/latest`; the plan's original base was `5cc5912f7`).
- **mutation leg** — in a **throwaway** copy **AT HEAD**, mutate **only** the discriminating
  behaviour and show the pin goes RED (proving the pin is not vacuous).
- **re-measure at review** — both base-RED and head-GREEN are re-measured at review time.
- **determinism** — time is controlled by **backdating rows**, never by sleeping. The **pattern**
  exemplar is `tests/unit/services/test_parent_completion_guard_pins.py` — **a PATTERN reference
  only: that file does NOT exist at the original base `5cc5912f7`** (it is ADDED by `14332ff30`; it **does now exist at HEAD `3b71dd0c3`** because F-REVIVE landed via `88f30ab86` — still cited only as a PATTERN, never copied by the base leg)
  the F-REVIVE head `c3eded04a`). The **real HEAD exemplars** to copy the harness shape from are
  `tests/unit/services/test_stale_running_sweep_pins.py` (SQLite `:memory:` + `StaticPool`, real
  repos, raw-SQL seed helpers, backdated stamps) and `tests/job_queue/test_mission_live_guard.py`.
- **lockstep** — the parity exemplar is `tests/unit/test_pause_never_dispatched_ghosts.py`; the
  dialect-parity exemplar is `TestHungChildrenSqlDialectParity`
  (`tests/unit/services/test_waiting_children_watchdog.py:1395`).

**Base-leg import-provenance step (AUTHORITATIVE — Round 2, C-1; the phase files CITE this step,
they never restate it):** the repo venv's editable `.pth` points at the **MAIN checkout**, so with
pytest's default **prepend** import mode and a wrong CWD a base leg can import HEAD/main `daemon.*`
and **fake GREEN or RED** (POK `verify-baseleg-01-pin-pythonpath` /
`verify-baseleg-02-safepath-and-rootdir-pin`). Every base leg (P1/P2/P3) runs:

1. a **REAL `git worktree add`** at the base sha `3b71dd0c3` (`origin/latest`; rebased from the original base `5cc5912f7`); copy **ONLY the HEAD test file(s)**
   into it;
2. run pytest with **`PYTHONPATH=<base-worktree-root>`** — **NEVER `python -P`**, **NEVER
   `PYTHONSAFEPATH=1`** (both drop CWD and let the `.pth` resolve `daemon` to the TIP tree);
   pytest **default prepend** import mode;
3. **EVERY pin file carries a collection-time provenance assertion that runs BEFORE importing the
   module under test**: import a module that exists at BOTH base and HEAD (e.g.
   `daemon.services.child_reports`) and assert its `__file__` resolves under the repo root derived
   from the test file's own path (`Path(__file__).resolve().parents[...]`) — the SAME file passes
   at HEAD and base while a wrong-tree import fails collection (distinct from the genuine base
   import-failure RED);
4. the **receipt records the resolved `__file__` of every module under test + the exact command
   line**; a base-RED receipt **without the provenance line is INVALID**.

**Honest framing of the base-RED for a NEW surface:** for the brand-new classifier module the base
leg is an **import failure** — a weak RED. The **load-bearing** bidirectional evidence therefore
lives on the **consumers** (P2/P3), where the base-RED is *behavioural* (the wrong notice fires, the
wrong status is not written, the wrong guard verdict is returned). This is stated here so a reviewer
does not credit a trivial RED as proof. **A wrong-tree import can also fake the weak-RED itself**
(Round 2, C-1): if the base leg imports the HEAD/main `daemon.*` module through the `.pth`, the
symbol is present and the "import failure" RED never fires — a spurious PASS masquerading as the
weak RED. The provenance assertion above is what makes the weak RED trustworthy.

| Family | Phase | Pins | Base-RED (behavioural) | Head-GREEN |
|---|---|---|---|---|
| **F1-A** truth table | P1 | one pin per class + one per precedence inversion + **LTC-24** (the **neutral** class values — the rename applied at the value level), **LTC-25** (the instance row is read as an **ORM object**, `row.status`), **LTC-26** (the root derivation reads `source_type` from the instance's **metadata** and fails closed on a non-`str`) | import failure (weak — stated) | each class reached on its fixture; the former values are absent |
| **F1-B** bidirectional classification | P1 | for each class: a **false-positive** pin (looks alive, is refuted ⇒ classified as `STATUS_CLAIM_REFUTED`) and a **false-negative** pin (looks dead, is alive ⇒ classified alive); **+ LTC-29 NON-VACUITY: the classifier CAN reach `DELIVERY_CARRIER_ABSENT` on the all-conditions fixture** (a classifier that never reaches the class makes the sweep's **F3-D** gate dead code) | import failure (weak) | the classification flips with the fixture |
| **F1-C** UNKNOWN-on-probe-fault | P1 | one pin per probe (I1-I11) incl. **LTC-27** (`final_report_probe` raising ⇒ `DELIVERY_CARRIER_ABSENT` ineligible ⇒ UNKNOWN) and **LTC-28** (`bus_pending_probe` raising ⇒ same): a raising probe ⇒ the candidate that **requires** it is **ineligible** and skipped ⇒ `UNKNOWN` with the right `unknown_reason` when no other candidate is eligible-and-true; **never** `False`, **never** a class — the ONE carve-out is **LTC-23** (I11 is in **no** candidate's required-input set ⇒ the class is unchanged) | import failure (weak) | `klass == UNKNOWN`, `unknown_reason` matches, `policy_exempt is False` |
| **F1-D** policy-exemption | P1 | completed-latest **root** ⇒ `policy_exempt True`; completed-latest **child** ⇒ `False` + reason `completed_not_landed_child`; failed/cancelled-latest ⇒ `False`; revive-stalled ⇒ `False`; **+ LTC-23 (the tri-state root probe): probe `None` ⇒ structural fallback; probe `False` ⇒ `policy_exempt=False` even for a structurally-root-shaped row; probe raise ⇒ `policy_exempt=False`, the class unchanged** | import failure (weak) | each flag correct |
| **F1-E** no-knob | P1 | `SESSION_IDLE_BY_DESIGN` must not appear as a symbol / env key / settings key (grep pin) | GREEN at base (a **control** row — the pin asserts the lane's absence) | GREEN |
| **F1-F** restored-probe | P1 | `list_live_delivery_tasks_for_instance` returns pending+running of ANY type; excludes completed/failed/cancelled/paused | RED at base (the method does not exist) | GREEN |
| **F1-G** live-heartbeat | P1 | `child_has_recent_live_heartbeat` ignores a COMPLETED row's fresh heartbeat; `child_has_recent_heartbeat` still counts it (untouched) | RED at base | GREEN |
| **F1-H** witness primitive | P1 | `freshest_witness_at` = MAX over the four witness columns; `None` when there is no witness row; never reads `last_activity_at` | RED at base | GREEN |
| **F1-I** vocabulary adoptability | P1 | **PIN-1…PIN-6** (Architect Q4 §5.3): **PIN-1** the leaf imports **nothing** from `daemon.*` (AST over the package — complements **LTC-01**); **PIN-2** partition totality (every fixture yields exactly one class ∈ `LIVENESS_CLASS_VALUES`, `unknown` the only residual, no two candidates eligible-and-true — generalises LTC-04/05); **PIN-3** durable core (no class concluded from a non-durable probe alone — generalises LTC-17); **PIN-4** no policy (the enum/flavor surface carries **no** consumer-policy token; `policy_exempt` is not derivable from any class member alone); **PIN-5** taxonomy parity (the classifier's chat-source mirror ≡ `CHAT_SOURCE_TYPES` ≡ `USER_ORIGIN_CHAT_SOURCE_TYPES` — extends `tests/test_instance_source_filter.py:201`; three equal copies exist today — `repositories/instance/repository.py:1355`, `tools/upgrade_journal.py:5426`, `tools/instance.py:3480` — | RED at base (the leaf does not exist) | GREEN |
| **F1-J** drift elevation + root-failure observation (Req 4 detect+count / Req 5 read-side) | P1 | **TWP-13** `reconcile_turn_mirror` still returns the base dict shape **plus** `turn_mirror_drift` and the integer `turn_mirror_drift_count` (a strict superset); **TWP-14** the reconciler's drift is emitted at **WARNING** (caplog level assertion); **TWP-15** the reconciler's `drift_sink` receives the drift record with the instance id, status and work id; **TWP-16** the reconciler's **`FOR UPDATE` snapshot guards** and the `turn_transitions` contract are unchanged (a behavioural assertion over the same fixture the base uses); **TWP-17** (**Decision 3 / Req 5**) **Root-failure observation:** a fed verdict `STATUS_CLAIM_REFUTED` / flavor `failed_or_cancelled_latest` on a **ROOT** (`parent_id` empty) emits exactly ONE rate-limited WARNING `root_failure_unlanded` (text-free) and increments the `root_failure_unlanded` counter in the drift record; a **child** emits neither. **No status write, no reconciliation, no new service** (overview S-21/O15); **TWP-18** the truth-surface feed **reuses** the shared classification vocabulary — the sink returns a `LivenessVerdict` whose `klass` is a member of `LIVENESS_CLASS_VALUES` (it does **not** re-derive a parallel classification); **TWP-19** the counter `turn_mirror_drift_count` **increments** on each detected drift (the returned dict's counter grows by one per drift event) — and it is **CUMULATIVE per repository instance** (LEADER RULING, Ratification R5: the counter lives on the `TaskRepository` object — `self._turn_mirror_drift_count`, initialized to `0` in `__init__` — and is **never reset**; a call that detects no drift returns the running total unchanged, so a sequence of calls measures drift VOLUME / backlog growth (P1-R2), which a per-call counter — resetting every call — could not). | RED at base for **TWP-13/TWP-14/TWP-15/TWP-17/TWP-19** (the two new keys and the sink are absent; the drift is DEBUG-only; no root-failure observation exists) and a **weak** RED for **TWP-18** (the `liveness_truth` module does not exist at base ⇒ import failure — declared as such); **TWP-16 is GREEN at base** (a control row) | GREEN |
| **F2-A** Leg-1 restoration | P2 | with the method absent, Leg 1 returns `False` ⇒ the wedge notice **fires** on a parent that has a live `process_message` task; **+ `PIN-F2A-04` (C-7): OPTIONAL legs 2/3 unwired ⇒ `False` (the exemption) + ONE rate-limited WARNING per leg per process + `legs_no_evidence_tick`** | RED at base | the notice does **not** fire |
| **F2-B** gate↔watchdog lockstep | P2 | the family is **SEVEN pins** (`PIN-F2B-01`…`PIN-F2B-07`; the authoritative rows live in `phase2-plan.md` §8): `PIN-F2B-01` an **advisory-free** outstanding commission; `PIN-F2B-02` an **advisory-only** commission; `PIN-F2B-03` **none** outstanding (the control row); `PIN-F2B-04` a **read fault**; `PIN-F2B-05` the **tree→anchor coverage delta** (a commission outstanding on a **tree member**, not the anchor); `PIN-F2B-06` the **mode axis** (non-enforce `dry`/`off` ⇒ the notice fires); `PIN-F2B-07` the **Leg 5 dispatch site** (a `None` leg ⇒ UNKNOWN ⇒ the gate returns `(None, None)` ⇒ no notice) | RED at base (they disagree: advisory-inclusive tree scan vs anchor-scoped count) | GREEN (both read the same rows — all **seven** pins) |
| **F2-C** gate-driven park | P2 | **one pin per gate leg — SIX rows** (the **corrected** D2-12 map: bus / mission / tree-liveness / pending_count / **obligations (LEG 6 — NO watchdog counterpart ⇒ the named residual R-14)** / freshness): for each parity row, if the gate blocks on that leg the watchdog's corresponding leg holds ⇒ **no** wedge notice, and the park is **not** re-classified; the **obligations** row is a **visible-residual** pin (the notice MAY fire — the wake is benign). **Home: `test_mission_obligation_parity_pins.py` (P2-9c) ONLY** (Round 2, W-E) | RED at base (no park-reason awareness; the prior map covered **5 of 6** legs and mis-mapped one) | GREEN (4 parity rows GREEN + the **R-14** row **visible** + the freshness no-counterpart row **visible**) |
| **F2-D** ratchet clearing | P2 | the `NO_LIVE_CARRIER` ratchet clears on: terminal instance **OR** a legitimate wake source **OR** any live delivery task ⇒ the next episode re-arms | RED at base (the ratchet never clears) | GREEN |
| **F2-E** tick observability | P2 | the tick stats surface the wedge notice count **and** the deduped-suppression count; the loop log carries both | RED at base (`:2739` unsurfaced, dedup invisible) | GREEN |
| **F2-F** carrier tri-state | P2 | no repo / missing method / raising probe ⇒ UNKNOWN ⇒ **no notice** | RED at base (**the TRUE base triple is `True`/`True`/`None`** — RF §1.2 AC-2: the no-repo arm returns `True`, so the wedge backstop is **SUPPRESSED** ⇒ a **false negative**, the notice does **NOT** fire; the stale docstring `:1120-1124` claiming `False` is the trap) | GREEN |
| **F2-G** re-evaluation hook | P2 | retiring the last outstanding commission for a parked WC root re-evaluates it **exactly once**; a second retirement does not loop; **+ the loop-safety pins: `PIN-F2G-06` (LS-3 — ENFORCE-ONLY, so a `dry` ladder fires no wake) and `PIN-F2G-07` (LS-2 — the in-memory guard is PER-ANCHOR, so a retirement for anchor A never suppresses one for anchor B); `PIN-F2G-08` (C-5 — commissioner ≠ anchor ⇒ the ANCHOR is woken; the commissioner fallback is REMOVED); `PIN-F2G-09` (C-5 — anchor unresolvable ⇒ `None` ⇒ NO re-evaluation + `mission_settled_reevaluation_skips` +1, reason `anchor_unresolved`); `PIN-F2G-10` (W-G — the LANE-6 EXCEPTION header `:115-134` names BOTH sanctioned direct `enqueue_message` callers)** — **LS-1…LS-6 authoritative copy: `phase2-plan.md` D2-9b** (cited, not restated) | RED at base (no hook) | GREEN |
| **F2-H** gate polarity | P2 | `MISSION_READ_UNKNOWN = -1` still ⇒ **proceed**; the bus leg still fails open; the member-probe-error leg still HOLDS | GREEN at base (a no-op guard) | GREEN (regression guard for FC-5) |
| **F3-A** dead write | P3 | the resume-failure path sets the instance to `ERROR` **via the guarded conditional update** (the CAS: `transition_status_if` with `allowed_from=RESUME_FAILURE_ALLOWED_FROM` where **`RESUME_FAILURE_ALLOWED_FROM = ("running",)`**; **WC excluded** — the resume path flips PAUSED→RUNNING before dispatch, so a WC row receiving ERROR would be the exact mini-terminal-writer shape the CAS prevents; `phase3-plan.md` D3.12 governs; pin `PIN-MGR-CAS-ALLOWED-FROM` pins the exact tuple), and the failure is logged, not swallowed | RED at base (`update_instance` ⇒ `AttributeError` swallowed ⇒ the status stays RUNNING) | GREEN (and the CAS guard is **bounded** — a row that has already moved on is not clobbered) |
| **F3-B** mission-live anchor | P3 | a tree whose only member has a **frozen** `last_activity_at` but a **live** task row ⇒ the guard **HOLDS** | RED at base (the guard fires the zombie backstop) | GREEN |
| **F3-C** stale-sweep catch | P3 | a **completed-latest stalled child** is **caught** by the sweep | RED at base (it is missed) | GREEN |
| **F3-D** `DELIVERY_CARRIER_ABSENT` exclusion | P3 | the sweep does **not** terminalize a `DELIVERY_CARRIER_ABSENT` instance (the neutral name — mapping authoritative in §1) | RED at base (it would terminalize it) | GREEN |
| **F2-I** W-B live heartbeat (+ `has_live_graph_task` positive-only) | P2 | a COMPLETED child's stale heartbeat does **not** suppress the hang notice; a `True` graph task **does** suppress it; a `False` graph task is never decisive | RED at base (`child_has_recent_heartbeat` has no status filter ⇒ suppressed; the graph probe is absent) | GREEN |
| **F3-F** P11 marker | P3 | the lane's **both** `manager.py` hunks (the resume-failure block `:17086-17094` AND the module-level constants band `:294-439`) carry the sanctioned token; the token is in `SANCTIONED_LANE_MARKERS`; the tree-level upstream-baseline RED is **still exactly 1** | RED at base (the token is absent) | GREEN (43 passed / 1 upstream-baseline failed) |

**Coverage guard:** every P1 symbol in §7 must be covered by **at least one** F1 pin; every consumer
in §9 by **at least one** F2/F3 pin. A symbol with no pin is not done. The **new** P1 symbols carry
their own rows: `daemon.liveness_vocabulary` → **F1-I / PIN-1…PIN-6**; the tri-state
`user_facing_root_probe` → **F1-D / LTC-23**; the corrected six-row D2-12 map → **F2-C** (six
pins, one per gate leg, incl. the **R-14** residual row).

---

## 11. Risks

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| R-1 | **Leg-1 UNKNOWN flip breaks existing watchdog fixtures.** Test doubles without the method now yield UNKNOWN ⇒ a notice that used to fire no longer fires. | **High** | High | AM-1 names the amendment tasks (**P2-8** fixtures; **P2-8a** — ruling OQ-3 — re-points the W-B seam in `test_vgap_b3_dberror_failclosed.py` / `test_w_b_watchdog_liveness_gate.py`, with `test_vgap_episode_hygiene.py` already in AM-1); the five original affected files are enumerated in RF §8; each amendment is fixture-level and **no assertion is weakened**; the pack re-run is the gate. |
| R-2 | **The mode-blind shared predicate changes the gate's behaviour in `dry`/`off`.** | **High** | Low (the predicate is specified mode-aware) | The predicate consults `mission_records_enforce_enabled()` **first** (RF §1.2 AC-4) and returns a REAL `False` (`source="inactive"`) when the ladder is off — matching `manager.count_outstanding_commissions` exactly. Pin `F2-H`. |
| R-3 | **Advisory exclusion narrows the watchdog leg** ⇒ a legitimately-unsettled mission stops suppressing a wedge notice ⇒ **more** notices. | Medium | Medium | The exclusion is the **specified** semantic (advisory rows are not routing authority — RF §4); the behaviour change is **recorded**, pinned by `F2-B`, and reported in the PR body. A new notice is a *visible* defect, not a silent one. |
| R-4 | **Tree → anchor narrowing loses coverage**: an outstanding commission whose worker is in the tree but whose mission anchor differs is no longer seen by Leg 5. | **High** | Medium | The coverage delta is pinned by **`PIN-F2B-05`** (a fixture with an outstanding commission on a tree member) and by the anchor-resolution rule in §7.3; the reviewer adjudicates. If the delta is judged material, the resolution is a **named follow-up** in `wi-d44d10cf` (Q4) — not an unannounced widening here. |
| R-5 | **`has_live_graph_task` is per-process** ⇒ `DELIVERY_CARRIER_ABSENT` could be concluded for an instance running in another worker process. | High | Low (the conclusion rests on durable evidence) | The trust rule (§8.2) forbids concluding on I8 alone; the carrier-absence class additionally requires **no live delivery task row**, **no final report**, and an **unfulfilled obligation**. Pin `F1-B` (false-positive direction) + `F1-C`. |
| R-6 | **The re-evaluation hook loops** — retiring a commission re-evaluates an instance, which retires another commission, which re-evaluates … | High | Medium | The hook is **one-shot per retirement event**, and the **durable** exactly-once key is the commission row's **guarded transition** (`rowcount == 1`) — a retired commission is never re-admitted by `find_outstanding_commissions`. The per-`commission_id` in-memory set is **belt-and-braces** (it dies with the process) and must be **PER-ANCHOR**, never global; the hook must be **ENFORCE-ONLY** (`:3607` / `:3689`); the **real race is BEFORE the enqueue** — the **watchdog's wedge notice** is the named backstop (no status write may substitute, F-CORE). The cycle is reachable only through distinct, individually guarded retirements. Pin `F2-G` proves "exactly once" and "no loop" (incl. the two loop-safety pins `PIN-F2G-06` / `PIN-F2G-07`); the six pinned constraints are **LS-1…LS-6** — the ONE authoritative copy lives in `phase2-plan.md` D2-9b (cited here, not restated). |
| R-7 | **The drift elevation to WARNING floods the log.** The DEBUG downgrade was a deliberate 2026-08-02 decision (pause→resume transient window). | Medium | **High** | The elevation is **structured but rate-shaped**: the WARNING carries the existing drift context; the classification is **reused** for the truth-surface feed rather than re-derived. The transient-window rationale is preserved in the comment; a **cumulative** counter is added (per repository instance — R5) so the volume is visible. The reviewer may pin a threshold — but the pin must not silently restore DEBUG (that would re-hide the drift). |
| R-8 | **Merge with F-REVIVE — RESOLVED by landing** — F-REVIVE's `child_reports.py` diff (+748/−70) is now IN the base tree (`88f30ab86`, v0.31.65); this lane is rebased onto `origin/latest` (`3b71dd0c3`). | Medium | High | Our reader block `:3395-3435` is mechanically disjoint from every landed F-REVIVE hunk (§13.1); all anchors re-derived by content. FC-6 pins the landed ranges untouched and `:3555-3559` byte-identical. No pending rebase. |
| R-9 | **Merging with the husk lane** — the husk is at **ZERO commits** with an uncommitted plan set; it owns `never_dispatched_state_expr` (a NEW symbol this lane *calls*). | Medium | Medium | This lane calls the **canonical bulk API** `filter_never_dispatched_ids` — so the new state expression is inherited automatically when the husk lands, with **no re-point** here. FC-7 pins that this lane's diff against `daemon/repositories/instance/repository.py` is **empty**. |
| R-10 | **`reconcile_turn_mirror` drift elevation breaks a contract.** The reconciler is exercised by e2e/integration/job_queue suites (RF §8). | Medium | Medium | The reconciler gains **one optional keyword-only** `drift_sink: Callable[[dict], None] | None = None` (default `None`) — an **additive** change: the **existing parameters, the `FOR UPDATE` snapshot guards, and the returned dict's base shape are unchanged** (the returned dict is a strict **superset** of the base shape); only the log level and a truth-surface feed are added. The `turn_transitions` contract is untouched. The reconciler's callers are enumerated in RF §3 for the reviewer. |
| R-11 | **The 60 s / other-system-wakes work (F-REVIVE R-C4/R-C5) leaks into this lane** through the recency change. | Medium | Medium | The lane changes the **anchor**, never the threshold; no 60 s constant is introduced; no other-system wake is counted. Named as O8 and re-checked at review. |
| R-12 | **The lane is treated as closing single-terminal-authority.** A reader could mistake the classifier for an authority. | High | Medium | O1/O2/O3 state the boundary; F-CORE is quoted verbatim in §4; the classifier is explicitly read-side ("a class may only be concluded from durable evidence; the surface never authorizes a write without a separately-pinned gate"). |
| R-13 | **The Emperor's central-core directive is read as blocking this lane** (or, worse, is silently ignored). | Medium | Medium | §2.3 states the reading explicitly and escalates it as **Q1**; the lane is written so the later migration is a **re-point, not a rewrite** (each fix sits at a single named call site). **Ruling Q1(a) (Architect, 2026-11-28): LAND NOW** — the core is dormant by design (`daemon/config.py:3431-3445`) and has **no** instance-liveness concept; both edits are single-call-site swaps. The migration seam table (§2.3) + the upward-report list discharge the "report the root cause" clause. |
| **R-14** | **LEG 6 parity gap (the obligations leg).** The gate's `outstanding_report_obligations` leg (`child_reports.py:3646-3712`, subtree-scoped, **fail-CLOSED**) has **NO** watchdog counterpart (the watchdog's Leg 3 is **parent-only**, `watchdog:1568-1584`) ⇒ a wedge notice can fire on a legitimately-parked root. | Low (benign: the wake is harmless; the cost is episode churn / hourly re-notice) | Medium | **ACCEPTED as a NAMED RESIDUAL in v1 (leader ruling).** **Visible, reported upward — NOT silently widened.** It is recorded in the corrected D2-12 map (`phase2-plan.md` D2-12), in the **F2-C** pin family (the residual row), in §7.3 of the Architect recommendation, and in the §2.3 upward-report list. **Not closable by a park-reason marker** (Q3 — a marker used as a suppressor converts a recoverable park into a permanent strand). A 6th watchdog wake leg is a **candidate P2 follow-up**, **not v1** — it needs the subtree-scoped counter (`manager.py:15035-15060`) and a **fail-closed polarity decision reserved to F-CORE**. |
| **R-15** | **The mode-axis of watchdog Leg 5 (Round 2, C-8 / DECISION 1).** Today's Leg 5 (`waiting_children_watchdog.py:1588-1620`) is **mode-blind** — it reads `find_outstanding_commission_for_worker` straight off the repo with **no** `mission_records_enforce_enabled()` check. After the convergence swap, in **non-enforce** mode the shared predicate returns a REAL `False` (`source="inactive"`) ⇒ Leg 5 does **NOT** hold ⇒ the wedge notice is **not** suppressed by Leg 5 ⇒ **MORE wedge notices in `dry` — the shipped default** (`mission_record_service.py:174` "ship default dry"; `:198` `DRY = "dry"`; `:230-232` env-unset ⇒ `MissionRecordMode.DRY`). | Medium | **High** (dry is the shipped default) | **ACCEPTED, recorded — not re-forked (leader ruling D1: BOTH consumers mode-aware off ONE predicate).** Mitigation: `PIN-F2B-06` (mode-axis); the **first** `source=="inactive"` read emits **ONE rate-limited WARNING (once per process)**; every such read increments `legs_mode_inactive_tick`. See §2.3 upward-report item 6. |
| **R-16** | **An `idle` instance holding an outstanding commission classifies `UNKNOWN`, not `WAITING_LEGITIMATE`** — `PARKING_STATUSES = {waiting_children, queued}` (`daemon/services/liveness_truth.py`) excludes `idle`, and §8.3 row 4 / §8.6 had been silent on the set's membership. | Low (UNKNOWN is first-class and visible — S-2; it fails CLOSED to BUSY) | Low (the population is a contradiction by construction) | **ACCEPTED — LEADER RULING (Ratification R4): CORRECT and INTENTIONAL.** `idle` is the spawn state (its only writer is the spawn INSERT), so an idle instance holding a commission is a contradiction; widening `PARKING_STATUSES` to include `idle` would classify never-dispatched instances as "legitimately waiting" — that is the **husk lane's** population to define (D2 / D7.2, §13.2), not this lane's. Not closable here; carried as a named residual for the husk lane. |

---

## 12. Success criteria

| # | Criterion | How to measure | Threshold |
|---|---|---|---|
| S-1 | The classifier exists, is pure/deterministic, and covers the seven classes. | `tests/unit/services/test_liveness_truth_classifier_pins.py` (F1-A) | 100% of the truth-table pins GREEN; `classify_instance_liveness` never raises across the fault matrix |
| S-2 | `UNKNOWN` is a first-class, visible answer. | F1-C pins + a grep that no consumer maps `UNKNOWN` to "idle" | every probe-fault case returns `UNKNOWN` with a non-empty `unknown_reason`; zero consumers treat it as idle |
| S-3 | The shared mission predicate is **one** implementation used by **both** consumers. | a diff/count check: exactly one definition of the obligation fact; `child_reports.py:3395-3435` (the helper's delegation block) and the watchdog Leg 5 both call it | 1 definition, 2 call sites, 0 forks |
| S-4 | The gate↔watchdog lockstep holds. | F2-B pins (`PIN-F2B-01`…`PIN-F2B-07` — **seven** pins) | all **seven** F2-B pins agree |
| S-5 | The Leg-1 dead-probe defect is gone. | F2-A: a parent with a live `process_message` task receives **no** wedge notice | 0 notices; the base leg shows ≥1 notice |
| S-6 | The wedge ratchet clears. | F2-D | the episode re-arms after each of the three clearing conditions |
| S-7 | Wedge ticks are visible. | F2-E | the loop log carries the wedge notice count **and** the deduped-suppression count on every tick |
| S-8 | Witness-anchored recency replaces the frozen stamp. | a grep over the three consumers: zero reads of `instances.last_activity_at`; F3-B/F3-C/**F2-I** | 0 reads of `last_activity_at` in `mission_live_guard.py` / `stale_running_sweep.py` / the watchdog's W-B |
| S-9 | The dead error write is fixed. | F3-A | the instance's status is `ERROR` after a resume failure **— via the CAS form only, and only from a resume-eligible prior status**; the log carries the failure |
| S-10 | The fence holds. | FC-1 … FC-7 | 7/7 GREEN |
| S-11 | The lane's own P11 pin set is GREEN. | F3-F | the gate file is **43 passed / 1 upstream-baseline failed** (the 1 RED is base-attributed — RF §1.3 AA-6) |
| S-12 | Bidirectional mutation-proof. | the base-RED + mutation + head-GREEN legs for every predicate change | 100% of the predicate changes carry all three legs; 0 vacuous pins (a mutation that does not flip the pin is a **fail**) |
| S-13 | No forward references. | a symbol-creation check | every P1 symbol in §7 is created in P1; P2/P3 consume with **zero** edits to P1 files |
| S-14 | Single ownership. | the ownership table (§5.2) vs the actual diff | 1 owner per file; 0 duplicate owners; 3 disclosed amendments (AM-1…AM-3) and nothing else |
| S-15 | The new pin files are registered. | the tester hand-off | each new pin file appears in a **NEW named registration block** with a mechanical `--collect-only` census at a frozen sha |
| S-16 | The zero-edit rule holds for downstream phases. | the P2/P3 exit criteria | P2 and P3 report **"zero edits to P1 files"** explicitly |
| S-17 | **The vocabulary is ADOPTABLE by the future authority.** | F1-I (**PIN-1…PIN-6**) | the leaf imports nothing from `daemon.*`; the partition is total with `unknown` the only residual; no class is concluded from a non-durable probe alone; the class surface carries no consumer policy; the chat-source mirrors agree; the leg→class table is asserted **partial (R-14)** with only the mechanically-checkable cells pinned (PIN-6) |
| S-18 | **The root decision is soft, not hard.** | F1-D (**LTC-23**) | the husk's stamp is never a hard dependency: `None` ⇒ structural fallback; `False` ⇒ not exempt; raise ⇒ not exempt and the class unchanged |
| S-19 | **R-14 is visible, not widened.** | the F2-C residual row + `phase2-plan.md` D2-12 | the LEG 6 parity gap appears in the map, in the pin family and in the upward-report list; **no** 6th watchdog leg is added in v1 |
| S-20 | **Req 4 — task/instance drift: detect + count only (DECISION 2).** v1 detects and counts task/instance drift; it does NOT auto-reconcile and writes NO audit row. The reconciliation act is husk-owned (D7.2 Gate 1); the audit-row home is a `wi-d44d10cf` / F-CORE dependency. The drift counter (`turn_mirror_drift_count`) is **cumulative per repository instance** — LEADER RULING R5 (**TWP-19**). | F1-J (**TWP-13, TWP-14, TWP-15, TWP-19** — and **TWP-18** for the feed's vocabulary reuse): the P1-7 WARNING fires (TWP-14) + the sink receives the record (TWP-15) + the truth-surface feed reuses the shared classification (TWP-18) + `turn_mirror_drift_count` is present (TWP-13) and increments (TWP-19) | 1 structured WARNING per drift event (rate-shaped); `turn_mirror_drift_count` present; **zero** reconciliation writes; **zero** audit rows |
| S-21 | **Req 5 (root failures) — EXPLICIT DEFERRAL (D3).** The destination is husk-owned Seam E (`daemon/services/error_reporting.py:505-508`); this lane adds ONLY a read-side WARNING + counter (`root_failure_unlanded`, P1-7's drift-sink adapter, pin **TWP-17**); the root status flip is NOT done here; reported upward (§2.3 item 5, §13.2 ask 6). | F1-J (**TWP-17**; **TWP-16** is the contract-preservation control) + the P11-gate grep that `error_reporting.py` is untouched (FC-1) | ONE rate-limited WARNING `root_failure_unlanded` per qualifying root read; the `root_failure_unlanded` counter increments; **zero** status writes from this lane; the flip ships with the husk's Seam E fix (§13.2 ask 6) |

---

## 13. Reconciliation notes

### 13.1 `fix/revive-wedge-terminalization` (F-REVIVE) — LANDED; this lane rebased onto it

- **State (verified read-only):** F-REVIVE is **already landed** on `origin/latest` via merge
  `88f30ab86` (2026-11-28T11:08:37Z, v0.31.65); branch tip `b5c80cf95` (2026-11-28T10:26:46Z).
  Its `child_reports.py` delta is +748/−70 across six commits (`e2eaf3386`, `14332ff30`,
  `fed66f78d`, `e66d25062`, `6ccd0e59b`, `5cf570965`) and `tools/system_log_tools.py` +86/−7.
  The old pin `c3eded04a` (2026-11-26) is an ancestor of `b5c80cf95` but **predates** `5cc5912f7`;
  `git merge-base --is-ancestor 5cc5912f7 c3eded04a` → rc=1 (real merge-base `d7c15d45f`) — so the
  former '`5cc5912f7` is its ancestor' claim was **impossible and is withdrawn**.
- **Sequencing (corrected):** there is no 'this lane lands first / F-REVIVE rebases onto this lane'.
  This lane is **rebased onto `origin/latest` (`3b71dd0c3`)** and re-derives every `child_reports.py`
  anchor by content. `git rev-parse HEAD origin/latest` → both `3b71dd0c3` (fast-forward from
  `5cc5912f7`, 41 commits / 88 files).
- **Interaction:** F-REVIVE's R-C1 (`plan.md:785`) **hands this lane** the W-B liveness gate, the
  `mission_live_guard` anchor, and the frozen `last_activity_at` — i.e. exactly this lane's D4.
- **Mechanical disjointness proof (re-run against the landed tree):** `git diff --unified=0
  5cc5912f7 3b71dd0c3 -- daemon/services/child_reports.py | grep '^@@'` yields NEW-side hunk ranges
  `[6], [8-10], [15], [23-26], [86-509], [636-642], [1728-1741], [1803-1811], [1813-1819],
  [1821-1825], [1848-1850], [1858-1859], [4038-4044], [4063-4079], [4083-4091], [4102-4137],
  [4141], [4483-4492], [4815-4827], [4831-4832], [5110-5121], [5198-5199], [5202-5220],
  [5222-5240], [5246-5249], [5251-5253], [5260-5286], [5291-5296], [5358-5362], [5371-5378],
  [5469-5477], [5557-5602], [6428-6440]`. Our reader block is `[3395, 3435]`; **no hunk intersects
  it** (nearest below `[1858-1859]`, nearest above `[4038-4044]`). Byte-identity:
  `git show 5cc5912f7:…child_reports.py | sed -n '2953,2993p'` == `sed -n '3395,3435p'` on the
  current tree (41 lines, `diff` rc=0). Landed symbols our edits do NOT touch:
  `_mint_guard_suppress_predicate` def `:120` (call sites `:1849`, `:5252`),
  `_OBLIGATION_TRIPLE_COLUMNS` `:553`, `_count_actionable_pending_tasks` def `:4038` (now
  `*, apply_recency: bool | None = None`, callers wrapped in `with _recency_call_site(True/False):`
  at `:4489` / `:5474`), CAS COMPLETED write `:5520-5536` (`if rowcount == 0` `:5537`).
- **Routed, not taken:** F-REVIVE's R-C4/R-C5 stay routed (O8); P3-2b's heartbeat evidence is a
  different strengthening (member-alive leg, not R-C4's 60 s threshold).
- **FC-6** pins our `child_reports.py` diff to `:3395-3435` only (`:3555-3559` byte-identical); the
  landed ranges are untouched. **Re-derivation rule:** match by symbol name + statement text in the
  current tree, never by a fixed offset (drift is non-uniform).

### 13.2 `fix/never-dispatched-husk-recovery` (F-HUSK) — coordination

- **State:** worktree `/home/nea/ensemble-src-wt-husk-recovery`, **ZERO commits**, plan set
  uncommitted; policy knob is the env var `ENSEMBLE_HUSK_RECOVERY_MODE` (default `observe`).
- **Interaction:** this lane **calls** `filter_never_dispatched_ids` (never forks it) ⇒ the husk's
  forthcoming `never_dispatched_state_expr` is inherited **automatically** — the classifier's
  `NEVER_DISPATCHED` class needs **no re-point** when the husk lands.
- **Coordination asks:**
  1. The husk's Gate-0 **intent stamp** (RF §9 U-1) becomes authoritative for `policy_exempt` once it
     exists — this lane's structural fallback must then yield to it (Q2).
  2. The husk's `SESSION_IDLE_BY_DESIGN` **classification code** must keep the same two-way meaning
     this lane encodes: `completed_latest` + root ⇒ exempt; `completed_latest` + child ⇒
     `completed_not_landed_child`; `failed_or_cancelled_latest` ⇒ not exempt.
  3. This lane's `STATUS_CLAIM_REFUTED` / `DELIVERY_CARRIER_ABSENT` labels must be **readable** by
     the husk's repair gates — the flavor vocabulary in §8.3 is the shared contract. **Rename
     mapping (leader-ratified) — authoritative copy: plan-overview §1** (Round 2, W-H; cited,
     not restated).
  4. **Sequencing:** the husk's Gate 1 (FAILED/CANCELLED-latest repair, `task/repository.py:1646+`)
     and this lane's `STATUS_CLAIM_REFUTED.failed_or_cancelled_latest` label describe the **same
     population** from two directions. The husk repairs; this lane labels. No repair logic is added
     here.
  5. **(Round 2, W-D) The witness-less (husk-shaped) tree backstop gap.** P3-2 disarms the 6 h
     zombie backstop for witness-less (husk-shaped) trees — a never-dispatched member has ZERO
     task/message_queue rows ⇒ `freshest_witness_at` = `None` for **every** member ⇒ the guard
     HOLDS (UNKNOWN) **indefinitely** instead of timing out at 6 h; the husk lane's
     never-dispatched recovery becomes the **ONLY** exit for that population. **Ask:** the husk
     lane owns that exit explicitly and consumes the classifier's `NEVER_DISPATCHED` label;
     `phase3-plan.md` D3.4 / R3.12 name the delta.
  6. **(Round 2, DECISION 3 / Req 5) The husk's Seam E fix must land.** After this lane the
     root-failure population is **VISIBLE** (the `root_failure_unlanded` WARNING + counter, S-21)
     but still **UN-FLIPPED** — the root status flip belongs to the husk's Seam E
     (`daemon/services/error_reporting.py:505-508`) and must land there.

### 13.3 `wi-d44d10cf` (F-CORE) — boundary

- This lane changes **no** gate-leg polarity, adds **no** terminal writer, and adds **no**
  `instances` column or migration (FC-4, FC-5).
- The classifier's `STATUS_CLAIM_REFUTED` / `DELIVERY_CARRIER_ABSENT` classes are
  **display-vs-gate divergence made visible** — the very thing `wi-d44d10cf` is chartered to close.
  This lane deliberately leaves the authority in place and **surfaces** the divergence (Q4). **The
  vocabulary is now ADOPTABLE, not replaceable (Architect Q4):** the enum, the flavor tokens, the
  reason tokens and `LivenessVerdict` live in the **stdlib-only leaf** `daemon/liveness_vocabulary.py`
  (§7.1a), which the future `MissionCompletionAuthority` may import **without** importing a service
  — the import direction is cycle-free by construction (constraint **VC-5**, §8.6). The authority's
  contract may therefore **adopt** this vocabulary; it need not re-derive it. **Offered, not
  pre-empted.**
- The `MissionObligation` primitive is offered to `wi-d44d10cf` as a candidate input for its
  `MissionCompletionAuthority` — **offered, not pre-empted**.

### 13.4 PACKS hand-off (tester-owned)

The tester owns the PACKS rows; this lane hands off:

| New pin file | Expected family | Suggested registration name |
|---|---|---|
| `tests/unit/services/test_liveness_truth_classifier_pins.py` | F1-A … F1-E **+ F1-I** | `liveness_truth_classifier_unit_test` |
| `tests/unit/repositories/test_task_witness_primitives_pins.py` | F1-F … F1-H **+ F1-J** | `task_witness_primitives_unit_test` |
| `tests/unit/services/test_mission_obligation_predicate_pins.py` | the shared predicate | `mission_obligation_predicate_unit_test` |
| `tests/unit/services/test_watchdog_truth_convergence_pins.py` | F2-A, F2-F, F2-I | `watchdog_truth_convergence_unit_test` |
| `tests/unit/services/test_watchdog_wedge_ratchet_pins.py` | F2-D, F2-E | `watchdog_wedge_ratchet_unit_test` |
| `tests/unit/services/test_mission_obligation_parity_pins.py` | F2-B, F2-C, F2-G, F2-H — **the ONE home of F2-C** (Round 2, W-E) | `mission_obligation_parity_unit_test` |
| `tests/unit/services/test_witness_anchored_recency_pins.py` | F3-B … F3-D | `witness_anchored_recency_unit_test` |
| `tests/unit/services/test_resume_error_status_write_pins.py` | F3-A | `resume_error_status_write_unit_test` |

**Hand-off rules:** each file gets a **NEW named registration block** with a mechanical
`--collect-only` census at a frozen sha; **no** existing PACKS row is renumbered or re-annotated
(rows `:327-330` are load-bearing — RF §8); the `test_source_gc_repository.py` row needs **no** new
row (an extended registered file — RF §1.3 AA-5). The lane **does not** write any PACKS row.

**Hand-off rule 7 (Round 2, C-1) — the base-leg import-provenance rule the tester re-measures under:**
the tester re-measures every base leg with **`PYTHONPATH=<base-worktree-root>`** — **never**
`python -P`, **never** `PYTHONSAFEPATH=1` — and **rejects any receipt that lacks the provenance
line** (see the authoritative "Base-leg import-provenance step" in §10).

**Hand-off rule 8 (Round 2, anomaly 816bb773) — artifact relay:** never relay a manifest / receipt
block through `shared_meta_kv` or the `send_message` `context` dict — `shared_meta_kv` rejects
over-large result strings, and the `context` dict is capped at `_TASK_CONTEXT_MAX_CHARS = 4000`
(`daemon/tools/instance.py:130`). **Stage the artifact to a file and pass the PATH.**

### 13.5 Process anomalies captured (Round 2)

**(a) Anomaly 58638f7e (anonymized: "a two-councilor review lane") — authoritative note lives HERE.**
Both councilors finished their work, wrote their Round-1 reports, and stayed `running` for ~75
minutes with the reports **never delivered**; the headlines were recovered via a subtree read and
the instances were force-terminated. This is a **LIVE SPECIMEN of the population this plan
targets** — work done, instance non-terminal, report not delivered (an **RDRS-shaped** shape).
**Named base-RED repro candidate for the reconciled `STATUS_CLAIM_REFUTED` / `completed_latest`
class** (ONE authoritative copy — the same reconciliation is recorded in §14.3's Anomaly-58638f7e
row; B2 closure): under §8.3's precedence table the work was **DONE** ⇒ a terminal Task witness
exists ⇒ **precedence 5 wins before precedence 6**, so the specimen is `STATUS_CLAIM_REFUTED` /
`completed_latest`, NOT `DELIVERY_CARRIER_ABSENT` (that class requires NO terminal witness). The
**F1-B** and **F3-D** fixtures model "latest task COMPLETED, no delivered `report_injections` row
for (parent, child), status still running" **from this shape** (anonymized). Pointers:
`phase1-plan.md` F1-B · `phase3-plan.md` §5.2 · `research-findings.md` §10.9 (they CITE this note;
they do not restate it).

**(b) Anomaly 816bb773.** `shared_meta_kv` rejected a manifest hand-off (result strings too
large); the `send_message` `context` dict is **also** capped (`_TASK_CONTEXT_MAX_CHARS = 4000`,
`daemon/tools/instance.py:130`). **Hand-off rule:** never relay a manifest / receipt block through
`shared_meta_kv` or the `context` dict — stage to a file and pass the PATH. Carried as **§13.4
hand-off rule 8**.

---

## 14. Architect enrichment questions (5 — the maximum)

**All five are ANSWERED by the Architect recommendation of 2026-11-28**
(`architecture-recommendation.md`, read-only). The question text is retained for the record; each
answer below is the **binding ruling** as applied in this plan set. The per-correction ledger
(P-1…P-11) is §14.2.

**Q1 — The Emperor's central polling/event core directive.** This lane updates three existing
periodic services (watchdog, stale sweep, RDRS lane 7). Read literally, "updating an old service =
migrate it" makes the lane conditional on the central core. **ANSWERED — Q1(a) LAND NOW, Q1(b)
LIBRARY.** (a) **P3-2b and the P2 W-B reconfigure land NOW, as surgical patches** — they are not
deferred to the migration: the core is **dormant by design** (`daemon/config.py:3431-3445` —
*"registered, observing, executing nothing"*) and has **no instance-liveness concept**; both edits
are verified **single-call-site swaps**, so the migration is a **re-point**, not a rewrite. (b)
`liveness_truth.py` + the vocabulary leaf are pure **libraries**, not services — the carve-out is
documented in **two places**: §2.3 and `phase1-plan.md` §1 (`P1C-8`), both using the Architect's
supplied text **verbatim**. The migration seam table is in §2.3.

**Q2 — The husk's Gate-0 intent stamp.** D7.9's `policy_exempt` derivation is "intent stamp if
present, else `_is_user_facing_root`". No intent stamp exists in the tree today (RF §9 U-1), so this
lane uses the structural fallback. **ANSWERED — (b) SOFT dependency.** ONE frozen, injected,
tri-state `user_facing_root_probe` is specified in §7.1 **now** (before implementation) — the
signature is **frozen** with the probe in place, so the husk hand-off is a **one-line caller-side
wiring** and never a classifier-body rewrite. The stamp is **NOT needed** for the `NEVER_DISPATCHED`
class (precedence-2 = I1 + I6 only) — it bears **only** on `policy_exempt`'s root test. Read if
present; absent ⇒ the structural fallback (an **evidence-only classification**, never a hard
dependency on an unmerged lane's schema). A raise ⇒ `policy_exempt=False`, class unchanged. Pins:
**LTC-23** (F1-D).

**Q3 — Park-reason vocabulary.** The watchdog cannot distinguish a gate-driven park from a
watchdog-driven park (RF §1.1 C5). F-CORE forbids an `instances` column. **ANSWERED — wake-source
convergence is SUFFICIENT; a park-reason vocabulary is NOT required in v1 and MUST NOT be minted.**
The exact text the plan carries (Architect §4.4):

> *"v1 records the wedge-notice suppression mechanism as WAKE-SOURCE CONVERGENCE, not a park-reason field: a gate-driven park is suppressed exactly while its blocking leg has a parity leg in the watchdog, and the notice fires again the moment the block releases — that re-notice IS the recovery wake, so a park-reason marker would convert a recoverable park into a permanent strand. A park-reason vocabulary is therefore NOT required in v1 and is NOT to be minted on any surface (`instances.metadata`, `message_queue.metadata`, `report_injections.deferred_reason`, log-only). The one residual the convergence does not close is the gate's `outstanding_report_obligations` leg (LEG 6), which has no watchdog counterpart; it is recorded as R-14 — a named follow-up, not a schema request. If a future change needs to distinguish park reasons, it must carry a liveness qualifier — a stale park reason must never suppress a notice."*

**Q4 — The classifier's relationship to `wi-d44d10cf`.** The classifier named `CLASS_1` /
`CLASS_2` (**former** names — now `STATUS_CLAIM_REFUTED` / `DELIVERY_CARRIER_ABSENT`) but does not
close single-terminal-authority (O1). **ANSWERED — forward-compatible, via a
SPLIT + RENAME.** The vocabulary is designed to be **adopted**, not replaced: the enum, the flavor
tokens, the reason tokens and `LivenessVerdict` move into the **stdlib-only leaf**
`daemon/liveness_vocabulary.py` (§7.1a), which the future `MissionCompletionAuthority` may import
without importing a service — **cycle-free by construction** (constraint **VC-5**, §8.6). The two
classes are renamed to **neutral** names (the two neutral names — mapping authoritative in §1;
§8.1/§8.3/§8.5 carry pointers only — Round 2, W-H); the **flavors** are unchanged. The six
adoptability constraints (**VC-1…VC-6**), the six pins
(**PIN-1…PIN-6**) and the **frozen 6-gate-leg + 5-wake-leg → class table** are in §8.6 and
`phase1-plan.md` P1-9a.

**Q5 — The re-evaluation hook's ownership.** D2's mission→instance re-evaluation on commission
retirement touches `report_delivery_recovery` — a service that is itself on the Emperor's
central-core migration path. **ANSWERED — owner = THIS lane (P2-7) AND an inherent RDRS
responsibility the migration must inherit; NOT owed to `wi-d44d10cf`.** The hook is a *wake*, not a
status write (F-CORE forbids a terminal writer), and the dormant core has no commission concept to
host it. Loop-safety is pinned by **LS-1…LS-6** — the ONE authoritative copy lives in
`phase2-plan.md` D2-9b (cited here, not restated).

---

## 14.1 Rulings (recorded in the 2026-11-28 reconciliation pass)

These are **design rulings**, not file:line facts — the citation ledger (`research-findings.md`) does
not restate them. Each ruling is binding on the phase that owns it, and each is cited by the phase
file that implements it.

| # | Open question | Ruling | Owner | Where it lands |
|---|---|---|---|---|
| **OQ-1** | May the W-B gate consult `has_live_graph_task`? | **RESOLVED — INCLUDE, as POSITIVE-ONLY corroboration.** `True` ⇒ the child is live ⇒ suppress the hang notice. `False` ⇒ **no evidence**, never decisive for any negative. The per-process blind spot (RF §9 U-4) harms only the `False` direction; `True` is a strict improvement. | P2 (P2-3) | overview §5.3 P2-3, §8.2 I8, §9 CM-3; pin **F2-I** |
| **OQ-2** | Tree → anchor narrowing of Leg 5 — keep the tree scope or converge on the anchor? | **RESOLVED — KEEP ANCHOR SCOPE.** Convergence is the deliverable (one predicate, two consumers). The coverage delta is **pinned** by `F2-B(b)`, not silently widened. | P1 (P1-8) + P2 (P2-2) | overview §7.3, §11 R-4; **Architect Q4 stands** — if the delta is judged material it is a `wi-d44d10cf` follow-up, not an unannounced widening here |
| **OQ-3** | AM-1's fixture-amendment scope | **RESOLVED — EXTEND.** AM-1 adds `tests/unit/services/test_vgap_b3_dberror_failclosed.py` and `tests/unit/services/test_w_b_watchdog_liveness_gate.py` as **P2-8a** (the W-B seam re-point; fixture-level only; no assertion weakened). `test_vgap_episode_hygiene.py` was already in AM-1. | P2 (P2-8, P2-8a) | overview §5.2 AM-1, §11 R-1 |
| **KILL-SWITCH** | Should the wedge-notice kill switch become a config knob? | **RESOLVED — NO config knob in v1.** P2 ships the **RDR constructor lever** (`wake_mission_settled_root`, per `phase2-plan.md` P2-7); the operator switch is a **hand-off / Architect** item. | P2 | `phase2-plan.md` P2-7 (constructor lever); the operator switch is Architect-owned |
| **P3-OQ-1** | The member-alive leg's `started_at`-not-heartbeat blindness | **RESOLVED — INCLUDE as P3-2b.** `_member_live_task_attempt_at` (`mission_live_guard.py:538`) gains `task.last_heartbeat_at` for the member's **non-terminal** tasks — a strictly **stronger HOLD**, polarity unchanged; the canonical `NON_TERMINAL_TASK_STATUSES` filter is preserved, never narrowed (`PIN-MLG-W5d`). R-C4's 60 s recency threshold change stays **out of scope**. | P3 (P3-2b) | overview §5.4 P3-2b, §7.4, §9 CM-9b |
| **P3-OQ-2** | The dead write: `update_status` or the CAS `transition_status_if`? | **RESOLVED — the CAS (`transition_status_if`), OVERRIDDEN in favour of the Architect** (leader ruling, 2026-11-28). The prior "binding wording" reading (`update_status`) is **overridden**: an unconditional `ERROR` write from the resume path is a **mini terminal writer racing a natural completion** — the exact disease this commission cures — and the CAS bounds it to the expected prior state at the cost of one line. | P3 (P3-4) | overview §5.4 P3-4, §9 CM-11, §12 S-9; `phase3-plan.md` D3.12 |
| **P3-OQ-3** | The sweep's Class-2 gate: consume P1's classifier, or a sweep-local predicate? | **RESOLVED — consume the CLASSIFIER** (`classify_instance_liveness`). A sweep-local predicate would be a second spelling of the I10 obligation fact. | P3 (P3-3) | overview §5.4 P3-3, §9 CM-10 |
| **D1 (Round 2, leader)** | Is watchdog Leg 5 mode-aware after the convergence swap? | **BOTH consumers mode-aware — ONE predicate.** The shared predicate consults `mission_records_enforce_enabled()` and returns a REAL `False` (`source="inactive"`) off-ladder ⇒ Leg 5 does NOT hold ⇒ the wedge notice is NOT suppressed by Leg 5 ⇒ **MORE wedge notices in `dry` — the shipped default**. **R-15 recorded, not re-forked.** | P2 (P2-2) | overview §11 **R-15**, §10 **F2-B** (`PIN-F2B-06`), §2.3 item 6 |
| **D2 (Round 2, leader — Req 4)** | Who reconciles task/instance drift, and where does the audit row live? | **Detect + count ONLY in v1; NO auto-reconcile, NO audit row.** The reconciliation act is husk-owned (D7.2 Gate 1); the audit-row home is a `wi-d44d10cf` / F-CORE dependency. Drift counter: `turn_mirror_drift_count`. | P1 (P1-7) | overview §12 **S-20**, §2.2 **O14**, §10 **F1-J** (`TWP-13`, `TWP-14`, `TWP-15`, `TWP-18`, `TWP-19`) |
| **D3 (Round 2, leader — Req 5)** | Who flips a root instance's status on failure? | **EXPLICIT DEFERRAL to husk-owned Seam E** (`daemon/services/error_reporting.py:505-508`). This lane adds ONLY a read-side WARNING + counter (`root_failure_unlanded`, P1-7's drift-sink adapter, pin **TWP-17**); no status write, no reconciliation. | P1 (P1-7) | overview §12 **S-21**, §2.2 **O15**, §2.3 item 5, §13.2 ask 6, §10 **F1-J** (**TWP-17**; `TWP-16` is the contract-preservation control) |

**Coupling note:** the P3-OQ-1 ruling adds a **P3-owned** edit to `mission_live_guard.py`
(`:538`). It does **not** touch the W-B leg (`waiting_children_watchdog.py`) — the two share no line,
so P2's **F2-I** and P3's **P3-2b** remain independent.

---

## 14.2 Architect corrections applied (2026-11-28) — the P-1…P-11 ledger

Source: `architecture-recommendation.md` §8 (read-only; **not edited** by this lane). Each row names
where the correction is now carried in this plan set, so a reviewer can verify each one in place
without re-reading the recommendation.

| # | Correction (one line) | Where it lands in this plan set |
|---|---|---|
| **P-1** | **BLOCKER** — the D2-12 parity map covers **5 of 6** gate legs and mis-maps one ("freshness → Leg 3" is WRONG); the LEG 6 obligations leg has **no** watchdog counterpart ⇒ residual **R-14** | `phase2-plan.md` **D2-12** (the corrected **six-row** map + the R-14 row) · `phase2-plan.md` §8 (**F2-C** = six pins) · `phase2-plan.md` P2-9c · `phase2-plan.md` §10 (F2-C ×5 → ×6) · plan-overview **§10 F2-C**, **§8.6** (note), **§11 R-14**, **§12 S-19**, **§2.3** (upward report) |
| **P-2** | Add the injected tri-state `user_facing_root_probe` in §7.1 **before implementation**; LTC-01 means "no `daemon.repositories`/`daemon.services` import", **not** "stdlib only" | plan-overview **§7.1** (`UserFacingRootProbe` + constraint 5) · **§8.2** (input **I11**) · **§8.5** (the three guards) · **§9** (CM-14) · **§10** (F1-D + **LTC-23**) · `phase1-plan.md` **P1-1** (LTC-01 wording) + **P1-2** (the probe) + **P1-9a** (LTC-23) · `phase1-plan.md` §1 (**P1C-8**) |
| **P-3** | Add `daemon/liveness_vocabulary.py` (NEW, **P1-owned**) to the frozen ownership table; move enum/flavor/reason tokens/`LivenessVerdict` into it | plan-overview **§5.2** (the new ownership row) · **§7.1a** (the leaf's contract) · **§8.6** · `phase1-plan.md` **P1-1a** + §1 (**P1C-8**) |
| **P-4** | **RENAME** `CLASS_1_RECONCILABLE_LIE → status_claim_refuted`, `CLASS_2_CARRIER_MINTING_FAILURE → delivery_carrier_absent`; judgement → reason token; flavors unchanged | plan-overview **§1** (mapping), **§8.1** (mapping table), **§8.3** (mapping note), **§8.5** (mapping), **§8.6** (class table), **§5.4**, **§6**, **§9**, **§10**, **§11**, **§13.2**, **§13.3**, **§14 Q4** · `phase1-plan.md` **P1-1**, **P1-2**, **P1-9a** · `phase3-plan.md` **D3.6/D3.7/D3.8**, **P3-3**, **§5.2**, **§8** |
| **P-5** | `instance_repository.get` returns an **ORM row** (`row.status`, NOT `row["status"]`); `source_type` is `instance_metadata["source_type"]` (JSON `metadata` column), not a column; the fail-closed `isinstance(source_type, str)` check | `phase1-plan.md` **P1-2** (the candidate table + the root derivation) · `phase1-plan.md` §6 (exit criterion) |
| **P-6** | `CHAT_SOURCE_TYPES_FOR_ROOT` is `daemon/tools/instance.py:3480`, **not** `repositories/instance/repository.py:1355` | `phase1-plan.md` **P1-2** · `research-findings.md` §5 (the ledger row) · plan-overview **§8.2** (I11) + **§10** (PIN-5) |
| **P-7** | The Q1(b) library carve-out text — **two places** | plan-overview **§2.3** (verbatim blockquote) · `phase1-plan.md` **§1 P1C-8** (verbatim) |
| **P-8** | The wake-source-convergence text (§4.4 verbatim) + R-14 | plan-overview **§14 Q3** (verbatim blockquote) · **§2.2 O13** · **§11 R-14** · `phase2-plan.md` **D2-12** |
| **P-9** | LS-1…LS-6 — the ONE authoritative copy lives in `phase2-plan.md` **D2-9b** (not restated here) | `phase2-plan.md` **D2-9b** · plan-overview **§11 R-6**, **§5.3 P2-7**, **§10 F2-G** (one-line cites) · `phase2-plan.md` §7 (R-6 row) |
| **P-10** | Add pins **LTC-23** (root-probe tri-state) and **PIN-1…PIN-6** | plan-overview **§9** (CM-14, CM-15) · **§10** (F1-D + **F1-I**) · `phase1-plan.md` **P1-9a** (LTC-23 + PIN-1…PIN-6) · `phase1-plan.md` §6 (exit criteria) |
| **P-11** | Record `witnesses["never_dispatched_predicate"]` so the two-population divergence is visible | `phase1-plan.md` **P1-2** (the `witnesses` table) · plan-overview **§8.5** (the husk hand-off note) · `phase1-plan.md` **P1-9a** (a pin row) |

**Leader rulings applied on top of the Architect's recommendations (they win where they conflict):**

| Ruling | Effect |
|---|---|
| **RENAME: APPROVED — apply P-4 now** | Applied at every current-use site across **all five** files; the mapping (`CLASS_1 ≡ status_claim_refuted`, `CLASS_2 ≡ delivery_carrier_absent`) is kept **visible in each file that uses the classes**. |
| **R-14: ACCEPT as a NAMED RESIDUAL in v1** | Visible + reported upward; **not** silently widened; a 6th watchdog leg is a **candidate P2 follow-up** requiring a fail-closed polarity decision **reserved to F-CORE**. |
| **P3-OQ-2 (DEAD WRITE): OVERRIDDEN in favour of the Architect** | The **CAS** form (`transition_status_if` / guarded conditional update) replaces the unconditional `update_status` — see §14.1. |

**Pin-gap repairs made under commission §5 (every predicate change ⇒ a bidirectional,
mutation-proven pin).** Five gaps were found in the pin tables while applying the corrections and
were closed in the plan text: **LTC-24** (the rename is applied at the **value** level —
`status_claim_refuted` / `delivery_carrier_absent`, never the former value strings),
**LTC-25** (the instance row is read as an **ORM object**, `row.status` — a mapping read raises ⇒ the
candidate is ineligible ⇒ `UNKNOWN`), **LTC-26** (the root derivation reads `source_type` from the
instance's **metadata** and fails closed on a non-`str`), **PIN-F2G-06** (**LS-3** — the hook is
ENFORCE-ONLY, so a `dry` ladder fires no wake) and **PIN-F2G-07** (**LS-2** — the in-memory guard is
PER-ANCHOR, so a retirement for anchor A never suppresses one for anchor B). The two LS-pins whose
base leg is a **control** (GREEN at base) are declared as such and are proven by their **mutation**
leg (`phase2-plan.md` §10 item 2).

---

## 14.3 Round 2 (2026-11-28) — Reviewer findings applied

Reviewer verdict on Round 1: **REJECTED — 8 CRITICAL, 12 WARNINGS, 1 scope strike.** Three leader
decisions (**D1–D3**) resolved the open questions. Worker A owns THIS file (plan-overview.md);
**worker B owns `phase1-plan.md` + `phase2-plan.md`**; **worker C owns `phase3-plan.md` +
`research-findings.md`** (disjoint files; no worker edits another's).

**Sister targets from the Round-2 dispatch brief — worker B (`phase1-plan.md` / `phase2-plan.md`):**
phase1 §1, P1-2, P1-7, P1-9a, P1-9b, PIN-6; phase2 D2-3, P2-1, P2-2, P2-7, §4.1, §8, §12 ·
**worker C (`phase3-plan.md` / `research-findings.md`):** phase3 D3.4, D3.12, D3.13, §5.2, §5.3,
§11; RF §10. The phase-side cells below name the VERIFIED landing spots (Round-2 residue pass);
the rest ride the sister briefs.

| Finding | Prescribed fix (one line) | Where it landed | Status |
|---|---|---|---|
| **C-1** | The base-RED bullet must carry an authoritative import-provenance step (POK `verify-baseleg-01-pin-pythonpath` / `verify-baseleg-02-safepath-and-rootdir-pin`): the repo venv's editable `.pth` points at the MAIN checkout; `python -P` / `PYTHONSAFEPATH=1` + a wrong CWD make a base leg import HEAD `daemon.*` and fake GREEN or RED | **HERE** §10 (the numbered "Base-leg import-provenance step" — authoritative; phase files CITE it) + the §10 honest-framing extension + §13.4 hand-off rule 7 · **(worker B)** phase1 §1, P1-9a, P1-9b, phase2 §12 | APPLIED (overview) |
| **C-2** | Corrected cites: obligations leg = `child_reports.py:3646-3712` (return block `:3707-3712`, `if _obligation_count > 0:` at `:3707`); freshness leg = `:3714-3720`; the STALE obligations/freshness spans formerly carried in §8.6/§11 are BANNED in all five editable files (values not repeated here so the grep stays clean). **Ledger note: the error was inherited from `architecture-recommendation.md:133` (also :132, :207-208, :274 — read-only; corrections recorded AGAINST it, not in it).** Pin numbering STAYS: `PIN-F2C-05` = obligations (the gate's LEG 6), `PIN-F2C-06` = freshness | **HERE** §8.6 L5/L6 rows, §11 R-14 · **(worker B)** phase2 D2-12, §4.1 rows 5-6, §7 · **(worker C)** RF :272/:446, RF §10.1 | APPLIED (overview) |
| **C-3** | §7.1 frozen signature gains `final_report_probe: Callable[[str, str], bool \| None]` (bound `find_delivered_for_pair` :879; a one-line deviation from the Reviewer's one-arg sketch) and `bus_pending_probe: Callable[[str], int \| None]` (bound `count_pending_for_target` :477); tri-state — True/False/count authoritative, `None` = fault (never False); `report_obligation_probe` is the UNFULFILLED input and is NEVER wired as I9 (¬p ∧ p); NON-VACUITY pin | **HERE** §7.1, §8.2 (I9/I10 re-key), §8.3 (I9 ∧ I10 distinct), §9 CM-10/CM-13, §10 F1-B (**LTC-29**) + F1-C (**LTC-27**/`LTC-28`) · **(worker B)** phase1 P1-2 (signature + candidate table), P1-9a (LTC-27/28/29), §6.3 · **(worker C)** RF §10.2 | APPLIED (overview) |
| **C-4** | The CAS `allowed_from` placeholder resolves to `RESUME_FAILURE_ALLOWED_FROM = ("running",)` — WC excluded (the resume path flips PAUSED→RUNNING before dispatch; a WC row receiving ERROR would be the exact mini-terminal-writer shape the CAS prevents); pin `PIN-MGR-CAS-ALLOWED-FROM` | **HERE** §2.1 SC-11, §5.4 P3-4, §9 CM-11, §10 F3-A, §14.1 P3-OQ-2 · **(worker C)** phase3 D3.12, P3-4, §5.3 PIN-MGR-CAS-ALLOWED-FROM (exact tuple, two mutation legs), AC3.13/14, §10-13, §11 OQ-2 + RF §10.3 — worker C's code reading CONFIRMS `("running",)` (no override): the `silent=False` resume route CAN reach the handler with a WC row, so the WC exclusion is the safety property | APPLIED (overview) |
| **C-5** | Anchor resolution in the re-evaluation hook: anchor = `read_mission_anchor_instance_id(engine, commission.mission_id)` (`mission_record_reads.py:142`, fail-open `None`); engine = `self._manager._engine` (RDR holds no `_engine`; `manager.py:853`/`:859`); anchor `None` ⇒ NO re-evaluation + counted (`mission_settled_reevaluation_skips` +1, reason `anchor_unresolved`); the commissioner fallback is REMOVED (commissioner ≠ anchor ⇒ the ANCHOR is woken) | **HERE** §5.3 P2-7, §9 CM-8, §10 F2-G (pins `PIN-F2G-08` / `PIN-F2G-09`) · **(worker B)** phase2 D2-10, P2-7 step 3, PIN-F2G-08/09, AC-P2-7.6 · **(worker C)** RF §10.5 | APPLIED (overview) |
| **C-6** | The `C-n` ID collision across four namespaces resolved: §8.6 `C-1…C-6` → **VC-1…VC-6**; §9 `C-1…C-15` + the 9-b-suffixed row → **CM-1…CM-15** / `CM-9b`; phase1 §1 `C-1…C-9` → **P1C-1…P1C-9**; phase2 §0.1 `C-1…C-10` → **P2C-1…P2C-10**; §2.1 `S1…S13` → **SC-1…SC-13** (§12 `S-1…S-21` keep their IDs); every cross-ref follows | **HERE** §2.1, §5.x, §7.1a, §8.1, §8.6 (+ the one-line renamed pointer note), §9, §10, §13.3, §14 Q1/Q4, §14.1, §14.2 · **(worker B)** phase1 §1 (P1C-n), phase2 §0.1 (P2C-n, numbers/order kept) | APPLIED (overview) |
| **C-7** | OPTIONAL legs 2/3 stay unwired-optional ⇒ `False` (the exemption) + ONE rate-limited WARNING per leg per process + `legs_no_evidence_tick` | **HERE** §5.3 P2-1 clause, §10 F2-A (`PIN-F2A-04`) · **(worker B)** phase2 D2-3, P2-1, PIN-F2A-04, AC-P2-1.4 · **(worker C)** RF §10.4 | APPLIED (overview) |
| **C-8 / D1** | The mode-axis of watchdog Leg 5: today's Leg 5 (`:1588-1620`) is mode-blind; after the swap the shared predicate returns a REAL `False` (`source="inactive"`) off-ladder ⇒ Leg 5 does NOT hold ⇒ the wedge notice is NOT suppressed by Leg 5 ⇒ **MORE notices in `dry` = the shipped default** (`mission_record_service.py:174` / `:198` / `:230-232`); first `source=="inactive"` read emits ONE rate-limited WARNING (once per process); every such read increments `legs_mode_inactive_tick`; **R-15 recorded, not re-forked** | **HERE** §11 **R-15**, §10 F2-B (`PIN-F2B-06`), §2.3 upward-report items 5-6, §14.1 D1 row · **(worker B)** phase2 D2-1, P2-2, PIN-F2B-06, §7 R-2 · **(worker C)** RF §10.6 | APPLIED (overview) |
| **W-D** | P3-2 disarms the 6 h zombie backstop for witness-less (husk-shaped) trees: a never-dispatched member has zero task/message_queue rows ⇒ `freshest_witness_at` = `None` for every member ⇒ the guard HOLDS (UNKNOWN) indefinitely instead of timing out at 6 h; the husk lane's never-dispatched recovery becomes the ONLY exit | **HERE** §13.2 coordination ask 5 · **(worker C)** phase3 D3.4, R3.12, §5.2 | APPLIED (overview) |
| **W-E** | F2-C has **ONE** home: `test_mission_obligation_parity_pins.py` (P2-9c); `test_watchdog_truth_convergence_pins.py` = F2-A, F2-F, F2-I (F2-C removed) | **HERE** §13.4 table, §10 F2-C ("home: P2-9c only") · **(worker B)** phase2 §12 | APPLIED (overview) |
| **W-F** | PIN-6 asserted **partial — R-14**: only the mechanically-checkable cells (every "Our class" cell ∈ `LIVENESS_CLASS_VALUES`; every flavor cell ∈ the frozen flavor tokens; the L5 obligations row carries the R-14 residual marker); the "reproduced EXACTLY by the classifier's own mapping" claim is DROPPED (the classifier has no leg→class mapping artifact — parity with a non-existent artifact is unimplementable) | **HERE** §8.6 VC-6, §10 F1-I (PIN-6 text), §12 S-17 · **(worker B)** phase1 PIN-6 | APPLIED (overview) |
| **W-G** | The RDR module's LANE-6 EXCEPTION header (`:115-134`) is amended to name the SECOND sanctioned direct `enqueue_message` caller (`_re_evaluate_mission_anchor`); the seam-(a) prohibition is unchanged for every other caller | **HERE** §9 CM-8 change cell (`PIN-F2G-10`) · **(worker B)** phase2 §4.1 (`PIN-F2G-10`), P2-7 | APPLIED (overview) |
| **W-H** | ONE authoritative copy each: **LS-1…LS-6 → `phase2-plan.md` D2-9b**; **R-14 → overview §11**; **the rename mapping → overview §1** | **HERE** §1 (marked THE authoritative copy), §7.1 comment ("authoritative: §1"), §5.3 P2-7 + §10 F2-G + §11 R-6 + §14 Q5 + §14.2 P-9 (LS cites), §8.1/§8.3/§8.5/§13.2/§14 Q4 (mapping pointers), §12 S-19 + §14.2 leader table + §2.2 O13 + §2.3 + §8.6 note (R-14 one-line cites) · **(worker B)** phase2 D2-9b (the authoritative LS copy) | APPLIED (overview) |
| **W-B** | Req 4 deferral — detect + count only; NO auto-reconcile; NO audit row | **HERE** §12 **S-20**, §2.2 **O14**, §14.1 **D2**, §10 **F1-J** (TWP-13, TWP-14, TWP-15, TWP-18, TWP-19), §2.3 item (5) | APPLIED |
| **W-C** | Req 5 deferral — read-side WARNING + counter only; the root status flip stays husk-owned Seam E | **HERE** §12 **S-21**, §2.2 **O15**, §14.1 **D3**, the §3 RC-1 note, §13.2 ask 6 | APPLIED |
| **W-I** | R-C4 / R-C5 stay routed (not taken); the OQ-1 parenthetical is struck | **(worker C)** phase3 D3.5, P3-2, P3-2b, §11 OQ-1 — parenthetical struck → "routed to F-REVIVE — overview O8 / R-11" | APPLIED (worker C) |
| **W-J** | Import style inside the gate helper | **(worker B)** phase2 OQ-5 + the P2-6 bullet — RESOLVED: function-level import inside the helper | APPLIED (worker B) |
| **W-K** | The sweep's Class-2 exclusion leg needs a NON-VACUOUS proof | **(worker C)** phase3 §5.2 PIN-SRS-C2-EXCLUDED, §6.3, AC3.9, verification adjunct (3), AC3.16 — mutation leg MANDATORY; **B4 closure:** fixture REBUILT (completed message_queue row only) so its base leg is a GENUINE base-RED (no longer VACUOUS-BY-SELECTION); HEAD-side "the sweep REACHES the gate" assertion retained | APPLIED (worker C) + B4 rebuild |
| **W-L** | Non-list artifact handling | **(worker B)** phase2 P2C-7 — non-list artifact ⇒ False = the benign direction | APPLIED (worker B) |
| **W-A** | — | not itemized in the Round-2 dispatch (the leader's list ran W-B…W-L); the mode-axis open decision is recorded as **D1** / **R-15** | DISCLOSED, no action |
| **X1** | The scope strike | **(worker C)** phase3 D3.13 struck marker (:60), P3-4 (set_metadata clause removed), §5.3 (PIN-MGR-METADATA-KEY-DISJOINT + PIN-MGR-METADATA-BEST-EFFORT removed), AC3.14 | APPLIED (worker C) |
| **D1** | BOTH consumers mode-aware — ONE predicate; R-15 recorded, not re-forked | **HERE** §14.1 D1 row, §11 R-15, §10 F2-B · **(worker B)** phase2 §4.1, §12 | APPLIED (overview) |
| **D2** | Req 4 = detect + count ONLY; NO auto-reconcile, NO audit row; the reconciliation act is husk-owned (D7.2 Gate 1); the audit-row home is a `wi-d44d10cf` / F-CORE dependency; counter `turn_mirror_drift_count` | **HERE** §12 **S-20** (verbatim text), §2.2 **O14**, §2.3 item 5, §10 **F1-J** (TWP-13, TWP-14, TWP-15, TWP-18, TWP-19), §14.1 D2 row · **(worker B)** phase1 P1-7 | APPLIED (overview) |
| **D3** | Req 5 = EXPLICIT DEFERRAL: the destination is husk-owned Seam E (`error_reporting.py:505-508`); this lane adds ONLY a read-side WARNING + counter (`root_failure_unlanded`, P1-7's drift-sink adapter, pin `TWP-17`) when the fed verdict is `STATUS_CLAIM_REFUTED` / `failed_or_cancelled_latest` on a ROOT (`parent_id` empty); no status write, no reconciliation | **HERE** §12 **S-21**, §2.2 **O15**, §3 RC-1 note, §2.3 item 5, §13.2 ask 6, §10 **F1-J** (**TWP-17**; `TWP-16` is the contract-preservation control), §14.1 D3 row · **(worker B)** phase1 P1-7 | APPLIED (overview) |
| **Anomaly 58638f7e** | The two-councilor live specimen (work finished, Round-1 reports written, instances stayed `running` ~75 min, reports NEVER delivered; recovered via subtree read + force-terminate) is a LIVE specimen of the targeted population and the **named base-RED repro candidate for the `STATUS_CLAIM_REFUTED` / `completed_latest` class** (the reconciled precedence: the work was DONE ⇒ the terminal witness exists ⇒ precedence 5 wins before precedence 6; F1-B + F3-D fixtures model it, anonymized) | **HERE** §13.5 (a) (authoritative note) · **(worker B)** phase1 F1-B pointer · **(worker C)** phase3 §5.2 pointer | APPLIED (overview) |
| **ARCH-1 (R2)** | **The architecture-recommendation.md divergences are resolved in favour of THE PLAN.** `architecture-recommendation.md:195` omits **I2** from the `status_claim_refuted` durable core; the PLAN's §8.6 row includes it. **THE PLAN WINS: I2 belongs in the durable core for `status_claim_refuted`, and a fault in I2 ⇒ the candidate is ineligible ⇒ UNKNOWN, never a false refutation.** The arch doc is READ-ONLY — this lane edits only the plan set. | **HERE** §8.6 per-class durable core, the `status_claim_refuted` row (the ONE authoritative copy) · §8.3 precedence 5 · §8.2 I2's fault behaviour | APPLIED (overview) |
| **Anomaly 816bb773** | `shared_meta_kv` rejected a manifest hand-off (result strings too large); the `send_message` `context` dict is ALSO capped (`_TASK_CONTEXT_MAX_CHARS = 4000`, `daemon/tools/instance.py:130`) ⇒ never relay a manifest/receipt through either channel — stage to a file, pass the PATH | **HERE** §13.4 hand-off rule 8 + §13.5 (b) | APPLIED (overview) |

---

*End of plan-overview. The citation ledger is `research-findings.md`; the phase files are
`phase1-plan.md` (P1), `phase2-plan.md` (P2) and `phase3-plan.md` (P3).*
