# Phase 1: Truth Surface & Read-Side Authority

**Phase objective:** create the read-side liveness authority — a pure/deterministic classifier, the
fleet read surface, the durable witness primitives, the restored carrier probe, and the ONE shared
mission-obligation predicate — **without changing the behaviour of any existing caller**.

**Citation ledger:** [`research-findings.md`](./research-findings.md) (RF §n). Every file:line below
is cited from the ledger; the ledger is the authoritative copy and is never restated inline here for
a fact it already carries.

Round 2 (2026-11-28): Reviewer findings applied in place — ledger: `plan-overview.md` §14.3 (C-1…C-8, W-B…W-L, X1, D1–D3).

**Constraints on this phase:**

| # | Constraint | Source |
|---|---|---|
| P1C-1 | **Pure read-side.** No production behaviour changes. The classifier is new and unreferenced by production code; the only production consumers this phase touches are the **additive** repository methods and the reconciler's log level. | plan-overview §7.1 |
| P1C-2 | **Zero schema change.** No `daemon/migrations/versions/*.sql`, no `instances` column. | F-CORE; FC-4 |
| P1C-3 | **Zero terminal writer.** Nothing here writes `instances.status` as an always-fires writer. | F-CORE; O2 |
| P1C-4 | **Zero gate-leg polarity change.** `MISSION_READ_UNKNOWN` stays `-1`; the bus leg stays fail-open; the member-probe-error leg stays HOLD. | F-CORE; FC-5 |
| P1C-5 | **Never fork the husk's never-dispatched machinery** — call `filter_never_dispatched_ids`. | F-HUSK; FC-7 |
| P1C-6 | **No `instances.last_activity_at`** in anything this phase writes. | POK `idle-gate-01-witness-recency-anchor` |
| P1C-7 | **P11:** this phase commits **no** `daemon/manager.py` hunk (the P11 marker is P3's). | plan-overview §5.2 |
| P1C-8 | *"Library, not service: the module registers no job, starts no loop, owns no timer, and is never listed in `CONTINUITY_JOBS`. Its consumers are."* — **the Q1(b) central-core carve-out, carried VERBATIM from the Architect's supplied text** (placement **2 of 2**; placement **1** is `plan-overview.md` §2.3). | Architect ruling Q1(b); plan-overview §2.3 |
| P1C-9 | **The vocabulary leaf is P1-owned and stdlib-only.** `daemon/liveness_vocabulary.py` imports **nothing** from `daemon.*`; the classifier imports it; repositories import **neither** — cycle-free **by construction** (the vocabulary-adoptability constraint **VC-5**, `plan-overview.md` §8.6). IDs renamed in Round 2 (C-6): `VC-n` were `C-1…C-6` (overview §8.6); `CM-n` were `C-1…C-15` (overview §9); `P1C-n`/`P2C-n` were this file's `C-n`; `SC-n` were `S1…S13` (overview §2.1). | Architect P-3 / Q4; plan-overview §7.1a, §5.2 |

**Q1(b) — the carve-out in full (binding on this phase):** this phase creates **no** periodic
service. `daemon/services/liveness_truth.py` and `daemon/liveness_vocabulary.py` are pure read-side
**libraries** — no loop, no interval, no thread, no `start()`, every probe injected, nothing written
— so the central-core directive ("new services go under the central core") **does not apply** to
them. Their **consumers** (the watchdog, the stale-running sweep, RDRS lane 7) are services and
remain on the migration path.

---

## 1. Tasks

| # | Task | Depends On | Acceptance |
|---|---|---|---|
| **P1-1** | Create `daemon/services/liveness_truth.py` — the classifier, the fleet read surface, the turn-mirror **drift-sink adapter** — **plus the stdlib-only vocabulary leaf `daemon/liveness_vocabulary.py` (P1-1a)**, which owns the `LivenessClass` enum, `LIVENESS_CLASS_VALUES`, the frozen flavor tokens, the reason tokens and `LivenessVerdict`. | none | The **leaf** imports with **zero** `daemon.*` imports (stdlib only); the **classifier** module has **no `daemon.repositories.*` / `daemon.services.*` import** (LTC-01 — *not* "stdlib only": P1-3 mandates a `daemon.constants` import in the same module); the enum has exactly the 7 frozen values; `LivenessVerdict` has exactly the 7 frozen fields |
| **P1-2** | Implement `classify_instance_liveness` — the pure, deterministic classifier (candidate model of plan-overview §8.3), **with the tri-state `user_facing_root_probe` already in the frozen signature** (Q2 — the probe is frozen BEFORE implementation, so the husk's stamp stays a SOFT dependency). | P1-1 | A truth-table pin reaches every one of the 7 classes; no probe can make it raise; a raising probe yields `UNKNOWN` + a non-empty `unknown_reason`; the root probe's three states are pinned (**LTC-23**) |
| **P1-3** | Implement `classify_fleet_liveness` + `read_non_terminal_instance_ids` — the fleet read surface. | P1-2 | The fleet surface returns one verdict per requested id (ordered as requested); a missing id yields an `UNKNOWN` verdict, never a drop; the non-terminal reader uses `TERMINAL_INSTANCE_STATUSES` |
| **P1-4** | **Restore** `TaskRepository.list_live_delivery_tasks_for_instance` with the exact `93da27b29` semantics. | none | pending+running of ANY `task_type` are returned; completed/failed/cancelled/paused are excluded; the docstring keeps the `a370b036` citation |
| **P1-5** | Add `TaskRepository.child_has_recent_live_heartbeat` — additive, live-tasks-only. | none | A COMPLETED row's fresh heartbeat does **not** satisfy it; the existing `child_has_recent_heartbeat` is **byte-identical** to base |
| **P1-6** | Add `TaskRepository.freshest_witness_at` (+ `freshest_witness_at_batch`) — the witness primitive. | none | MAX over `task.created_at` / `started_at` / `last_heartbeat_at` + `message_queue.enqueued_at`; `None` when there is no witness row; the implementation contains **no** `last_activity_at` reference |
| **P1-7** | Elevate `reconcile_turn_mirror`'s `instance_running_without_inflight_task` drift: DEBUG ⇒ **structured WARNING**, plus a truth-surface **feed channel**. | P1-1 | The log is WARNING-level and carries a stable structured payload; the optional `drift_sink` channel delivers the record; the returned dict keeps its existing shape (**a strict superset** — the base keys **plus** `turn_mirror_drift` / `turn_mirror_drift_count`, **TWP-13**; the counter is **cumulative per repository instance** — LEADER RULING R5 / **TWP-19**); the `FOR UPDATE` snapshot guards and the `turn_transitions` contract are unchanged |
| **P1-8** | Add the **ONE shared mission-obligation primitive** to `daemon/services/mission_record_reads.py`: `MissionObligation`, `read_mission_obligation`, `anchor_has_unsettled_commission`. | none | Exactly **one** definition of the obligation fact; mode-aware (inactive ⇒ a REAL `False`, not UNKNOWN); advisory-excluded; cross-epoch; `-1` ⇒ `unsettled is None` |
| **P1-9** | Write the three new pin files: `test_liveness_truth_classifier_pins.py` (P1-9a), `test_task_witness_primitives_pins.py` (P1-9b), `test_mission_obligation_predicate_pins.py` (P1-9c). | P1-2, P1-3, P1-4, P1-5, P1-6, P1-7, P1-8 | Every §4 pin below is implemented, deterministic (backdated rows, **never** sleeping), and hermetic (in-memory SQLite `StaticPool`; harness shape per the **`test_parent_completion_guard_pins.py` PATTERN** — that file is **not at HEAD**, see §4) |
| **P1-10** | Assemble the **P1 exit evidence bundle**: the base-RED / mutation / head-GREEN legs for every P1 predicate change, the FC-1…FC-7 fence sweep, and the POK "no `instances.last_activity_at` in new code" grep pin. | P1-9 | 100% of the P1 predicate changes carry all three legs; 0 vacuous pins; the FC sweep is 7/7 GREEN |

---

## 2. Task detail (function-level specs)

### P1-1 — `daemon/services/liveness_truth.py` (NEW): the type surface

**Files:** `daemon/liveness_vocabulary.py` (new — the **leaf**) and `daemon/services/liveness_truth.py`
(new — the classifier module).

**Imports — the CORRECTED statement (Architect P-2 / §2(b)):**
- the **leaf** `daemon/liveness_vocabulary.py` is **stdlib only** (`enum`, `dataclasses`, `typing`)
  and imports **nothing** from `daemon.*`;
- the **classifier** module `daemon/services/liveness_truth.py` has **NO `daemon.repositories.*` /
  `daemon.services.*` import** — that is exactly what **LTC-01** asserts. It is **NOT** "stdlib
  only": P1-3's `read_non_terminal_instance_ids` **must** import
  `daemon.constants.TERMINAL_INSTANCE_STATUSES` (`daemon/constants.py:1061-1066`) and lives in the
  same module. "Stdlib only" is true only of the **leaf** (Q4). The classifier receives every probe
  as an injected callable, so the module cannot create an import cycle and cannot reach the DB on
  its own.

**Symbols (the enum + the verdict now live in the LEAF — see P1-1a):**

```python
# === daemon/liveness_vocabulary.py  (the LEAF — stdlib only) ===
class LivenessClass(str, Enum):
    """The frozen 7-value liveness vocabulary."""
    ALIVE_EXECUTING                 = "alive_executing"
    WAITING_LEGITIMATE              = "waiting_legitimate"
    PAUSED                          = "paused"
    NEVER_DISPATCHED                = "never_dispatched"
    STATUS_CLAIM_REFUTED            = "status_claim_refuted"
    DELIVERY_CARRIER_ABSENT         = "delivery_carrier_absent"
    UNKNOWN                         = "unknown"

LIVENESS_CLASS_VALUES: tuple[str, ...] = tuple(c.value for c in LivenessClass)
# => ("alive_executing", "waiting_legitimate", "paused", "never_dispatched",
#     "status_claim_refuted", "delivery_carrier_absent", "unknown")

# RENAME MAPPING — authoritative: plan-overview §1 (the ONE phase1 copy is in P1-1a below).
# The former names are NEVER emitted. The enum VALUES are the contract; the flavors
# (completed_latest / failed_or_cancelled_latest / no_carrier_running) are UNCHANGED.
```

```python
@dataclass(frozen=True, eq=False)
class LivenessVerdict:
    instance_id: str
    klass: LivenessClass
    flavor: str | None
    policy_exempt: bool
    reasons: list[str]
    witnesses: dict[str, Any]
    unknown_reason: str | None
```

*Field contract (binding — plan-overview §7.1):* `flavor is None` on `UNKNOWN`; `policy_exempt` is
`False` on `UNKNOWN`; `reasons` is non-empty on `UNKNOWN`; `unknown_reason` is a non-empty
**machine token** (kebab-case, `probe-fault:<dotted.path>` / `no-witness-rows` /
`no-candidate-matched` / `graph-state-unavailable`) on `UNKNOWN` and `None` otherwise.
`frozen=True, eq=False` gives immutability without a `__hash__` that would choke on the mutable
`list`/`dict` fields.

**Probe-error taxonomy (the module's private vocabulary):**

```python
UNKNOWN_REASON_NO_WITNESS_ROWS   = "no-witness-rows"
UNKNOWN_REASON_NO_CANDIDATE      = "no-candidate-matched"
UNKNOWN_REASON_GRAPH_UNAVAILABLE = "graph-state-unavailable"
# probe faults: f"probe-fault:{probe_name}"  e.g.
#   "probe-fault:task_repository.list_live_delivery_tasks_for_instance"
```

**The drift-sink adapter (the truth-surface feed for P1-7):**

```python
class LivenessDriftSink:
    """Adapts a turn-mirror drift record into a LivenessVerdict.

    The reconciler NEVER imports this module (a repository must not depend on
    a service); the adapter is wired BY the caller that owns the sink.
    """
    def __init__(
        self,
        *,
        on_verdict: Callable[[LivenessVerdict], None] | None = None,
        task_repository: Any | None = None,
        instance_repository: Any | None = None,
        logger: Any | None = None,
    ) -> None: ...
    def __call__(self, drift: Mapping[str, Any]) -> LivenessVerdict: ...
```

`__call__` maps a reconciler drift record (`{"instance_id", "status", "work_id", "detected_at"}`)
onto a verdict. **The signature above is the IMPLEMENTED form (Ratification R3 — `daemon/services/liveness_truth.py`):** every parameter is keyword-only with a `None` default; `task_repository` supplies the I4(b) terminal witness (the BOUND source below — TWP-17's bound-source derivation), `instance_repository` supplies the root/`parent_id` proof for the TWP-17 observation (a `parent_id` carried IN the record is caller-supplied proof and wins; no source ⇒ root-ness unproven ⇒ NO observation fires), and `logger` receives the TWP-17 WARNING; a `None` source is the explicit "cannot decide" state — never an implicit default repository:
- the instance is `RUNNING` **and** carries no in-flight task ⇒ `STATUS_CLAIM_REFUTED`,
  `flavor = "completed_latest"` **only if** the record carries terminal-witness evidence
  (`latest_terminal_state` ∈ {`completed`, `failed`, `cancelled`}, derived from the BOUND source
  `TaskRepository.get_by_instance` — overview §8.2 I4 row: `ORDER BY created_at DESC`, tie-break
  `id DESC`; B5); otherwise
  `flavor = "failed_or_cancelled_latest"` for the failed/cancelled case and
  `flavor = None` + `klass = UNKNOWN` with `unknown_reason = "no-candidate-matched"` when the
  record proves nothing;
- `policy_exempt` is `False` **always** in the sink (the sink has no root/source_type evidence —
  deriving the exemption requires the full classifier, which does have it);
- the reason line is `turn-mirror drift: instance <id> is <status> without an in-flight task`.
- **Root-failure observation (Decision 3 / Req 5, read-side only):** on a fed verdict of
  `STATUS_CLAIM_REFUTED` / flavor `failed_or_cancelled_latest` **on a ROOT** (`parent_id` empty), the
  sink emits **ONE rate-limited WARNING** `root_failure_unlanded` (text-free: `instance_id[:8]` + a
  reason token) and records the `root_failure_unlanded` counter in the drift record. **No status
  write, no reconciliation, no new service** (authoritative: overview **S-21 / O15**; pinned by
  **TWP-17**). The drift counter itself is `turn_mirror_drift_count` (Decision 2, overview S-20/O14).

**Acceptance:** importing the module must not pull in `daemon.repositories.*` or
`daemon.services.*` (asserted by a static import-graph pin in P1-9a, **LTC-01**); the **leaf** must
not pull in **anything** from `daemon.*` (**PIN-1**).

---

### P1-1a — `daemon/liveness_vocabulary.py` (NEW — the stdlib-only vocabulary leaf)

**File:** `daemon/liveness_vocabulary.py` — flat at the daemon root, sibling of
`daemon/constants.py`. **Imports nothing from `daemon.*`** — stdlib only (`enum`, `dataclasses`,
`typing`).

**Owns:** `LivenessClass`, `LIVENESS_CLASS_VALUES`, the frozen flavor-token tuples
(`completed_latest`, `failed_or_cancelled_latest`, `no_carrier_running`, …), the reason-token
constants (e.g. `completed_not_landed_child`), and `LivenessVerdict`. `daemon/services/liveness_truth.py`
keeps the classifier, the drift sink and the fleet reader, and **imports** the leaf.

**RENAME MAPPING — the ONE copy in this phase (leader-ratified; Architect P-4 / Q4 — applied BEFORE
implementation); authoritative statement: `plan-overview.md` §1:**
`CLASS_1_RECONCILABLE_LIE ≡ status_claim_refuted`; `CLASS_2_CARRIER_MINTING_FAILURE ≡
delivery_carrier_absent`. The former names are NEVER emitted; the enum VALUES are the contract; the
flavors are UNCHANGED. Everywhere else in this file the mapping is cited, not restated (W-H, Round 2).

**Import direction (the vocabulary-adoptability constraint **VC-5**, `plan-overview.md` §8.6 — cycle-free
by construction):**

    daemon/liveness_vocabulary.py  ← imported BY  daemon/services/liveness_truth.py
                                   ← imported LATER BY  daemon/services/mission_completion_authority.py
                                                      (FUTURE — `wi-d44d10cf`, Emperor-gated)
    daemon/repositories/*           → import NEITHER (the drift sink is wired BY the caller)

**Why the split is forced, not stylistic (Architect Q4 §5.1):** the classifier module **cannot** be
stdlib-only — P1-3 mandates a `daemon.constants` import in the same module — while a vocabulary that
a repository-tier or authority-tier consumer may import must be. Two modules, two import budgets.
Precedent: `daemon/constants.py` is the established low-layer leaf and documents the exact cycle
hazard at `:1072-1075`.

**The vocabulary encodes no consumer policy (constraint **VC-1**):** the enum and the flavor tokens
carry **no** gate polarity, **no** block reason and **no** policy field; `policy_exempt` is
**derived** (`plan-overview.md` §8.5), never a class member.

**Acceptance:** the leaf imports nothing from `daemon.*` (**PIN-1**); the six adoptability
constraints **VC-1…VC-6** and the frozen leg→class table live in `plan-overview.md` §8.6 and are
pinned by **PIN-1…PIN-6** (P1-9a).

---

### P1-2 — `classify_instance_liveness` (the pure classifier)

**Signature** (frozen in plan-overview §7.1):

```python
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
```

**Two further injected probes (C-3, Round 2 — frozen in `plan-overview.md` §7.1):**
- `final_report_probe: Callable[[str, str], bool | None] | None` — `(parent_id, child_id)`; bound to
  `ReportInjectionRepository.find_delivered_for_pair` (`daemon/repositories/report_injection/repository.py:879`,
  DELIVERED = `INJECTED` + `TASK_DELIVERED`); a **non-empty** DELIVERED list ⇒ **True**. This is the
  **I9 = final-report PRESENCE** evidence. `None` / a raise ⇒ the candidate is **ineligible**; pair = `(row.parent_id, instance_id)`; empty/absent `parent_id` ⇒ I9 ineligible ⇒ the class is ineligible ⇒ `UNKNOWN`
- `bus_pending_probe: Callable[[str], int | None] | None` — bound to
  `DependencyWatcherRepository.count_pending_for_target` (`daemon/repositories/dependency_bus/repository.py:477`);
  `None` = fault (candidate ineligible), otherwise the pending-watcher count.
- The obligation evidence is **I10 = I5 ∨ bus>0 ∨ `report_obligation_probe(id) is True`**.
  **`report_obligation_probe` is NEVER wired as I9** — that would be `¬p ∧ p` (a self-contradictory
  carrier-absence test). LTC-11 (a raising report-obligation probe ⇒ UNKNOWN) **stays**; the two new
  fault paths are **LTC-27** and **LTC-28**.

**The tri-state root probe (Q2 — FROZEN HERE, BEFORE implementation).** `user_facing_root_probe` is
**injected**, never read from a schema column, so the husk's `dispatch_intent` stamp is a **SOFT**
dependency and never a hard dependency on an unmerged lane's schema:

- `True` ⇒ AUTHORITATIVE — this instance **is** a user-facing root;
- `False` ⇒ AUTHORITATIVE — it is **not**;
- `None` ⇒ **no stamp present** ⇒ the classifier applies its **structural fallback** (the husk's
  Gate-0 order verbatim: `parent_id` empty **AND** `source_type ∈ CHAT_SOURCE_TYPES_FOR_ROOT`);
- **raise** ⇒ **fault** ⇒ `policy_exempt=False` (an exemption can never be **proven** from a failed
  read), the fault token recorded in `reasons`, and the **CLASS unchanged** (this probe is in **no**
  candidate's required-input set).

It is consulted **only** for `klass == STATUS_CLAIM_REFUTED` **and** `flavor == "completed_latest"`.
The `NEVER_DISPATCHED` class (precedence 2) needs **only** I1 + I6 ⇒ the stamp is **not** needed for
it. The husk hand-off is a **one-line caller-side wiring** of an adapter the husk owns; the
"intent vs root-ness" mismatch is absorbed **in the adapter**, never in the vocabulary.

**Evaluation model (the deterministic core).** The classifier builds a **probe ledger** — every
probe is read exactly once, through a wrapper that converts a raised exception into a recorded
fault:

```python
def _read(probe, default, *args):
    """(value, fault) — fault is None on success."""
    try:
        return probe(*args), None
    except Exception as exc:
        return default, f"probe-fault:{_probe_name(probe)}:{type(exc).__name__}"
```

Then each **candidate** is evaluated in precedence order. A candidate declares its required probes;
if any of them faulted, the candidate is **ineligible** (skipped) and the fault is retained. The
first **eligible-and-true** candidate wins. If none wins ⇒ `UNKNOWN` with `unknown_reason` = the
first recorded fault token, else `UNKNOWN_REASON_NO_CANDIDATE`.

**Candidate implementations (one per row of plan-overview §8.3):**

| Precedence | Candidate | Probe set | True-condition |
|---|---|---|---|
| 1 | `PAUSED` | `instance_repository.get` | `row.status == "paused"` — **the ORM row**, not a mapping (**P-5**: `instance_repository.get` returns an `Instance` ORM object, `daemon/repositories/instance/repository.py:650` ⇒ `row.status`, **NOT** `row["status"]`) |
| 2 | `NEVER_DISPATCHED` | + `instance_repository.filter_never_dispatched_ids([instance_id])` | the id ∈ the returned set (**the canonical husk predicate — called, never re-implemented**, F-HUSK) |
| 3 | `ALIVE_EXECUTING` | + `live_delivery_probe` (or `task_repository.list_live_delivery_tasks_for_instance`) + `task_repository.child_has_recent_live_heartbeat` + `graph_task_probe` | `graph_task_probe(id) is True` **OR** (≥1 live delivery row **AND** a fresh live heartbeat) |
| 4 | `WAITING_LEGITIMATE` | + `mission_obligation_reader` + `instance_repository.get_tree_ids_permanent` + `report_obligation_probe` | (the instance's status ∈ `PARKING_STATUSES = {waiting_children, queued}` — **`idle` is NOT a parking status**: an `idle` instance holding a commission lands on `UNKNOWN`, never here — LEADER RULING R4, overview §8.3 row 4 / risk R-16) **AND** ( ≥1 live **non-ghost** descendant **OR** `mission_obligation_reader(id) is True` **OR** `report_obligation_probe(id) is True` ) |
| 5 | `STATUS_CLAIM_REFUTED` | + the live-delivery probe (**I2**) + the terminal-witness evidence (**I4(b)** — bound source `TaskRepository.get_by_instance`, `task/repository.py:708-723`, `ORDER BY created_at DESC`, tie-break `id DESC`; see overview §8.2 I4 row) | `status ∈ {"running","waiting_children","queued"}` **AND** the live-delivery set is **EMPTY** (I2 — the durable "no live work" read; a faulting I2 ⇒ the candidate is **ineligible** ⇒ UNKNOWN, never a false negative — LTC-09) **AND** the latest terminal witness is `completed`/`failed`/`cancelled` (I4) |
| 6 | `DELIVERY_CARRIER_ABSENT` | + `final_report_probe` (**I9**, final-report PRESENCE — `find_delivered_for_pair` :879) + `bus_pending_probe` (`count_pending_for_target`, `dependency_bus/repository.py:477`) + `mission_obligation_reader` (**I5 — the mission arm of I10**) + `report_obligation_probe` (**I10 only — NEVER wired as I9**) | `status == "running"` **AND** `graph_task_probe(id) is False` **AND** the live-delivery set is empty **AND** **I9 is False** (no delivered final report) **AND** **I10** (`I5 ∨ bus>0 ∨ report_obligation_probe(id) is True`) — an unfulfilled obligation exists whose Task row is missing; pair = `(row.parent_id, instance_id)`; empty/absent `parent_id` ⇒ I9 ineligible ⇒ the class is ineligible ⇒ `UNKNOWN` |
| 7 | `UNKNOWN` | — | fallback |

**RENAME MAPPING — cited, not restated (authoritative: `plan-overview.md` §1; the ONE phase1 copy is in P1-1a):** `status_claim_refuted` is precedence **5** and `delivery_carrier_absent` is precedence **6**; the former names are historical labels only.

**Precedence 5's required-input set — ONE unified set (Round 2, B4; authoritative:
`plan-overview.md` §8.3 row 5 + the note under that table).** The required-input set for
`STATUS_CLAIM_REFUTED` is **I1, I2, I4** — the same set in the overview's §8.3 decision table, in
§8.6's per-class durable-core table, and here: **I1** the instance row; **I2** the live-delivery
set (readable **and** empty — the durable "no live work" read; a faulting I2 ⇒ the candidate is
**ineligible** ⇒ UNKNOWN, LTC-09); **I4(b)** the terminal-witness evidence (the instance's latest
terminal Task row ∈ {completed, failed, cancelled}; unreadable ⇒ ineligible ⇒ UNKNOWN, never
"stale") — **bound source (B5):** `TaskRepository.get_by_instance` (`task/repository.py:708-723`),
`ORDER BY created_at DESC` with deterministic tie-break `id DESC` (authoritative: overview §8.2 I4
row); this is the single source for the flavour, **TWP-17**, the drift sink's `latest_terminal_state`
key (:147) and phase3 D3.8's Class-1(i) gate. **I9 is NOT required** — it is precedence 6's pair-scoped "no final report" input and the
pair `(row.parent_id, instance_id)` is **unavailable for a ROOT** ⇒ requiring it here would make the
**TWP-17** root-failure observation **unreachable** (a DEAD pin); a faulting I9 leaves the class
**unchanged**, exactly as **LTC-23** states for a probe outside a candidate's required-input set.
**I8 is NOT a required input either** — it is a **positive-only guard** (`I8 True` ⇒ precedence 3
wins; `I8 False` is never decisive — LTC-17).

**The three implementation traps that this table must not carry (Architect P-5 / P-6):**

1. **The instance row is an ORM object, not a mapping.** `instance_repository.get(instance_id)`
   returns an `Instance` (`daemon/repositories/instance/repository.py:650`) ⇒ **`row.status`**, never
   `row["status"]`.
2. **`source_type` is NOT a column.** It lives in the **JSON `metadata` column** as
   `instance_metadata` (`daemon/repositories/instance/models.py:64-67`), read as
   `(row.instance_metadata or {})` ⇒ `source_type = (row.instance_metadata or {}).get("source_type")`.
   The **`isinstance(source_type, str)` fail-closed check** (`daemon/tools/instance.py:3513-3514`) is
   part of the derivation.
3. **`CHAT_SOURCE_TYPES_FOR_ROOT` lives at `daemon/tools/instance.py:3480`** — **not** at
   `daemon/repositories/instance/repository.py:1355` (that line is `CHAT_SOURCE_TYPES`).

**Three implementation rules that are load-bearing (each one exists to kill a specific defect):**

1. **Rule A — a faulted probe makes the candidate ineligible, never false.**
   A missing/raising probe is *not* evidence of absence. This is the direct antidote to A1 (a
   deleted method read as "no evidence" ⇒ `False`). (RF §2, Leg 1 duck-type at `:1370-1374`.)
2. **Rule B — the graph probe never concludes.**
   `graph_task_probe` is **per-process** (`daemon/manager.py:7384`, in-memory `_graph_tasks`,
   RF §5). It may **corroborate** `ALIVE_EXECUTING` (positive) but may **never** be the sole basis
   of a negative class: `DELIVERY_CARRIER_ABSENT` additionally requires the durable "no live delivery row", the
   durable "no final report", and a durable unfulfilled obligation. (Plan-overview §8.2 trust rule.)
3. **Rule C — `UNKNOWN` is never collapsed.**
   The classifier returns `UNKNOWN`; it does **not** return `False`, `None`, an empty verdict, or
   raise. `policy_exempt` is `False` on `UNKNOWN`. (Plan-overview §8.4.)

**The `policy_exempt` derivation (structural, D7.9):**

```python
policy_exempt = (
    klass is LivenessClass.STATUS_CLAIM_REFUTED
    and flavor == "completed_latest"
    and _is_user_facing_root(row, root_probe)   # see the tri-state rules below
)
```

**The tri-state root decision (Q2) — one definition, three guards:**

```python
def _is_user_facing_root(row, root_probe) -> bool:
    """root_probe: the injected tri-state user_facing_root_probe (§7.1)."""
    if root_probe is None:
        # NO STAMP PRESENT ⇒ the STRUCTURAL fallback (the husk's Gate-0 order verbatim)
        return _structural_user_facing_root(row)
    try:
        verdict = root_probe(row.instance_id)
    except Exception:
        # FAULT ⇒ an exemption can never be PROVEN from a failed read.
        return False          # + the fault token recorded in `reasons`; the CLASS unchanged
    if verdict is None:
        return _structural_user_facing_root(row)   # no stamp present ⇒ structural fallback
    return bool(verdict)       # True / False are AUTHORITATIVE
```

`_structural_user_facing_root(row)` mirrors `daemon/tools/instance.py:3483` **structurally** —
`parent_id` empty **and** `source_type` in `CHAT_SOURCE_TYPES_FOR_ROOT`
(**`daemon/tools/instance.py:3480`** — **not** `daemon/repositories/instance/repository.py:1355`,
which is `CHAT_SOURCE_TYPES`) — and it reads `source_type` from the **metadata JSON column**, not
from a column: `(row.instance_metadata or {}).get("source_type")`, with the `isinstance(source_type,
str)` fail-closed check (`daemon/tools/instance.py:3513-3514`) — **P-5/P-6**. The code comment MUST
cite the husk's Gate-0 order ("intent stamp decides if present; absent ⇒ `_is_user_facing_root`"),
because the intent stamp does not exist yet (RF §9 U-1). A completed-latest **child** ⇒
`policy_exempt False` and the reason token **`completed_not_landed_child`** is appended to `reasons`.
(F-HUSK D7.9; O6.)

**RENAME MAPPING — cited, not restated (authoritative: `plan-overview.md` §1; the ONE phase1 copy is in P1-1a):** the guard-1 class is `status_claim_refuted`; `delivery_carrier_absent` is the carrier class.

**`witnesses` (the partial-evidence map).** The classifier records what it actually read, so a
UNKNOWN verdict still carries evidence:

| Key | Value |
|---|---|
| `instance_status` | the raw status string read (or absent) |
| `live_delivery_count` | the number of live delivery rows (or absent) |
| `live_heartbeat` | `True` / `False` (or absent) |
| `graph_task` | `True` / `False` (or absent) |
| `mission_obligation` | `True` / `False` / `None` (or absent) |
| `freshest_witness_at` | an ISO timestamp string (or absent) |
| `final_report_present` | `True` / `False` (or absent) |
| `tree_size` | the number of permanent descendants (or absent) |
| `never_dispatched_predicate` | **the name of the predicate actually consulted** for the `never_dispatched` decision — today `"filter_never_dispatched_ids"`; when the husk lands its `never_dispatched_state_expr` **beside** (rather than composed into) that method, the value changes and the **two-population divergence becomes visible instead of inferred** (Architect **P-11**; the classifier **yields to the predicate by call-site re-point**, never by re-implementation) |
| `user_facing_root_probe` | the tri-state root decision actually read — `"true"` / `"false"` / `"none"` (structural fallback) / `"fault:<token>"` (Architect Q2; the probe is in **no** candidate's required-input set, so a fault never changes the CLASS) |

**`now`** is injected (never `datetime.now()` inside) so the classifier is deterministic; it is used
only to compute age comparisons and is echoed into `witnesses["observed_at"]` when supplied.

---

### P1-3 — the fleet read surface

```python
def classify_fleet_liveness(*, instance_ids: Sequence[str], **probes) -> list[LivenessVerdict]:
    """One verdict per requested id, in the requested order.

    An id that cannot even be READ (the instance row is missing) yields an
    UNKNOWN verdict with unknown_reason "no-candidate-matched" — it is
    NEVER dropped from the result list.
    """

def read_non_terminal_instance_ids(*, instance_repository, statuses=None) -> list[str]:
    """The non-terminal fleet. The terminal set is the CANONICAL
    daemon.constants.TERMINAL_INSTANCE_STATUSES — not a private copy."""
```

*Acceptance:* the terminal set is imported from `daemon.constants`
(`daemon/constants.py:1061-1066`) — **no private copy** (six already exist, RF §5; adding a
seventh is a defect).

---

### P1-4 — restore `TaskRepository.list_live_delivery_tasks_for_instance`

**Target:** `daemon/repositories/task/repository.py`, immediately **before**
`list_live_process_report_carriers_for_instance` (currently at `:2779`) so the two live-probe
helpers sit together.

**Body:** the `93da27b29` implementation **verbatim in semantics** (RF §3.1):

```python
def list_live_delivery_tasks_for_instance(self, instance_id: str) -> list[Task]:
    """Return every live Task row for ``instance_id`` — ANY kind.

    Wedge-fix backstop helper (waiting_children_watchdog): the GENERIC
    "can anything still deliver to this instance?" probe. …

    "Live" = ``status IN ('pending', 'running')`` — the SAME vocabulary as
    the carrier helper (PAUSED is NOT live: a paused task row cannot
    deliver on its own).

    RESTORED 2026-11-28 from 93da27b29 (removed by 5f28bd29b — "surface-first
    doctrine (retire proven-dead by default)"): the watchdog's Leg 1
    duck-types this method, so its absence was indistinguishable from "no
    live delivery task" (anomaly a370b036's class).
    """
    with SQLModelSession(self.engine) as db_session:
        stmt = (
            select(Task)
            .where(Task.instance_id == instance_id)
            .where(Task.status.in_([TaskStatus.PENDING.value, TaskStatus.RUNNING.value]))
            .order_by(col(Task.created_at).desc())
        )
        return list(db_session.exec(stmt))
```

**Acceptance:** pending+running of ANY `task_type` returned; completed/failed/cancelled/paused
excluded; ordered `created_at` DESC; the `a370b036` citation survives in the docstring.

---

### P1-5 — add `TaskRepository.child_has_recent_live_heartbeat`

**Target:** `daemon/repositories/task/repository.py`, immediately after
`child_has_recent_heartbeat` (`:2884-2980`).

```python
def child_has_recent_live_heartbeat(self, instance_id: str, threshold_seconds: int) -> bool:
    """Like child_has_recent_heartbeat, but only LIVE task rows count.

    ADDITIVE 2026-11-28 (liveness-instrument-truth): the sibling helper has
    NO status filter, so a COMPLETED/FAILED row's stale last_heartbeat_at
    satisfies it — a dead child reads as "recently alive" and suppresses the
    watchdog's hang notice. This helper adds Task.status IN
    ('pending','running') to the predicate.
    """
```

**Acceptance:** `child_has_recent_heartbeat` is **byte-identical** to base (a different population
of callers depends on its current semantics); the new helper adds the status filter and nothing
else; the threshold arithmetic reuses the same naive-UTC frame
(`now_utc_naive() - timedelta(seconds=threshold_seconds)`, bound as a parameter — SQL-dialect
portable, matching the sibling's rationale at `:2967-2970`).

---

### P1-6 — add the witness primitive

**Target:** `daemon/repositories/task/repository.py`.

```python
def freshest_witness_at(self, instance_id: str) -> datetime | None:
    """The freshest WITNESS row for ``instance_id`` — or None.

    Witness rows (POK idle-gate-01-witness-recency-anchor):
      task.created_at, task.started_at, task.last_heartbeat_at,
      message_queue.enqueued_at
    NEVER instances.last_activity_at — that column is stamped only at
    enqueue and at turn end, so it freezes while an instance works.

    None means "there is NO witness row at all" ⇒ UNKNOWN, never "stale".
    """

def freshest_witness_at_batch(self, instance_ids: Sequence[str]) -> dict[str, datetime | None]:
    """The fleet form. A missing key ⇒ None ⇒ UNKNOWN."""
```

**Implementation notes:**
- `MessageQueue` is **already imported** in this module (`daemon/repositories/task/repository.py:56`)
  ⇒ the cross-table read is possible with **no new import**.
- The result is the MAX over the four columns across the instance's task rows and its
  `message_queue` rows; a row with a NULL column contributes nothing.
- Naive-UTC frame (DC-A fix), consistent with the sibling readers (`now_utc_naive()`), and the
  comparison is done **in Python** over the fetched values (portable across SQLite and PostgreSQL).
- **The implementation must contain no `last_activity_at` reference** — grep-pinned (P1-10).

**Acceptance:** MAX over the four witness columns; `None` when the instance has no witness row;
`freshest_witness_at_batch` returns a key for every requested id; zero `last_activity_at` reads.

---

### P1-7 — elevate `reconcile_turn_mirror`'s drift

**Target:** `daemon/repositories/task/repository.py`, the drift block at `:3386-3389` + the DEBUG log
at `:3402-3407`.

**Three changes, no more:**

1. **Log level:** `logger.debug(...)` ⇒ `logger.warning(...)` with a **structured payload** —
   `extra={"liveness_drift": {...}}` and the existing human message retained. The 2026-08-02
   rationale comment (pause→resume transient window) is **kept above** the new call, with a
   one-line amendment stating why the level is raised now (the drift was invisible; the reconciler
   never writes `instances.status` — RF §3).
2. **Truth-surface feed:** `reconcile_turn_mirror` gains an **optional keyword-only** parameter
   `drift_sink: Callable[[dict], None] | None = None`. When a drift is detected **and** a
   sink is supplied, the reconciler calls `drift_sink({"instance_id", "status", "work_id",
   "detected_at"})`. **Default `None` ⇒ every existing caller is unaffected** (RF §3's caller list).
   The repository does **not** import `liveness_truth` (a repository must not depend on a service);
   the adapter is wired by the caller that owns the sink (P1-1's `LivenessDriftSink`, constructed
   with the injected `task_repository` / `instance_repository` / `logger` — all keyword-only, all
   `None`-defaulted; Ratification R3).
   **Root-failure observation (Decision 3 / Req 5, read-side only):** see P1-1's authoritative
   copy (the ONE authoritative copy; the reconciler builds ONE drift record; the sink owns the
   WARNING + counter — N3 (N2 phases)). On a fed verdict `STATUS_CLAIM_REFUTED` /
   flavor `failed_or_cancelled_latest` on a ROOT (`parent_id` empty): ONE rate-limited WARNING
   `root_failure_unlanded` + counter in the drift record; NO status write. **TWP-17**.
3. **A drift counter** in the returned dict under a **new, stable key** `turn_mirror_drift`
   (a dict), leaving the existing `drift_flags` key and its shape **unchanged** (additive only),
   **plus the integer counter `turn_mirror_drift_count`** (Decision 2 / Req 4 = detect **and COUNT**;
   this lane does **NOT** reconcile and writes **NO** audit row — authoritative: overview
   **S-20 / O14**). **The counter is CUMULATIVE per `TaskRepository` instance — LEADER RULING (Ratification R5):** incremented on every detected drift, initialized to `0` in `__init__`, and **never reset**; a call that detects no drift returns the running total unchanged, so successive calls measure drift VOLUME / backlog growth (P1-R2), which a per-call counter could not — **TWP-19** pins two consecutive drifts ⇒ `1`, then `2`.

**Untouched (binding):** the method signature's existing parameters; the `FOR UPDATE` snapshot
guards (`:3015-3016`); the in-flight set (PENDING/RUNNING/PAUSED, `:2998-3002`); the
`turn_transitions` contract; the fact that the reconciler **never** writes `instances.status`.

**Acceptance:** the drift is WARNING-visible and structured; the sink receives the record; the
existing callers still pass; the returned dict is a strict superset of the base shape.

---

### P1-8 — the ONE shared mission-obligation primitive

**Target:** `daemon/services/mission_record_reads.py` (the module already imports
`mission_records_enforce_enabled` at `:83` — no new import, no cycle).

```python
@dataclass(frozen=True, eq=False)
class MissionObligation:
    instance_id: str
    count: int            # 0 | N>0 | MISSION_READ_UNKNOWN (-1)
    unsettled: bool | None  # "has unsettled commission"; None ⇔ count == MISSION_READ_UNKNOWN
    source: str           # "enforce" | "inactive"

def read_mission_obligation(engine, instance_id) -> MissionObligation:
    """THE single read of "does this instance owe unsettled mission commissions?".

    Mode-aware: when the ladder is not in 'enforce' the answer is a REAL
    False (source="inactive", unsettled=False) — the feature is OFF, not
    unknown — matching manager.count_outstanding_commissions exactly
    (daemon/manager.py:14553).

    Otherwise the count comes from count_outstanding_commissions(engine,
    instance_id) — anchor-scoped, advisory_backfill IS FALSE, cross-epoch,
    -1 on a read fault. unsettled = None if count == MISSION_READ_UNKNOWN
    else count > 0.
    """

def anchor_has_unsettled_commission(engine, instance_id) -> bool | None:
    """THE predicate. None ⇔ UNKNOWN (the read faulted).

    A thin adapter over read_mission_obligation: it returns the
    `unsettled` field verbatim (False = settled, True = unsettled,
    None = UNKNOWN).
    """
```

**Acceptance:**
- exactly **one** implementation of the obligation fact in the repo (grep-pinned);
- the mode ladder is consulted **first**, and `inactive` yields `unsettled=False` (a REAL false — the ladder is OFF, not unknown);
- `count == MISSION_READ_UNKNOWN` ⇒ `unsettled is None` ⇒ `anchor_has_unsettled_commission` returns
  `None` (**UNKNOWN**, not `False`);
- the advisory exclusion is inherited from
  `count_outstanding_commissions_for_anchor` (`daemon/repositories/mission_record/repository.py:401-452`)
  — **not** re-implemented;
- the cross-epoch semantics are inherited — **not** re-implemented;
- `daemon/repositories/mission_record/repository.py` is **not edited** (AM-3 — a second reader on
  the same predicate would be a fork).

---

## 3. Coupling

- **Tight with:** P2 (consumes `list_live_delivery_tasks_for_instance`,
  `child_has_recent_live_heartbeat`, `anchor_has_unsettled_commission`,
  `read_mission_obligation`) and P3 (consumes `freshest_witness_at`,
  `child_has_recent_live_heartbeat`, and the **vocabulary leaf's** `LivenessClass` /
  `classify_instance_liveness` — the Class-2 exclusion leg).
- **Loose with:** none.
- **Independent of:** nothing — P1 is the base of the DAG.
- **Symbol-creation ordering:** every symbol in §2 is **created in P1**. P2/P3 reference them with
  **zero edits to P1 files** (plan-overview §5.2, §9).
- **Cross-phase risk:** if P2/P3 need a symbol not listed in plan-overview §7, the **plan** must be
  amended and re-reviewed — a worker MUST NOT widen a P1 file to satisfy a downstream need.

---

## 4. Named pins (bidirectional, with base-RED / mutation / head-GREEN legs)

**Discipline (binding):** every predicate change carries **three** legs —
1. **head-GREEN** — GREEN at the lane head;
2. **base-RED** — copy **ONLY the HEAD test file** onto base `5cc5912f7` in a **REAL git worktree**
   and show the pin is **RED** there. **Import-provenance step (C-1, Round 2 — pointer to plan-overview
   §10):** pin `PYTHONPATH=<base>` and **never** `-P`/`PYTHONSAFEPATH` (POK
   `verify-baseleg-01-pin-pythonpath`, `verify-baseleg-02-safepath-and-rootdir-pin`); assert the
   imported module's collection-time `__file__` resolves inside the base tree, and record that path
   in the receipt.
3. **mutation** — in a **throwaway** copy **AT HEAD**, mutate **only** the discriminating behaviour
   and show the pin goes **RED** (a mutation that does NOT flip the pin is a **FAIL** — the pin is
   vacuous).
Both base-RED and head-GREEN are **re-measured at review** (POK `review-01-remeasure-base-red-claims`).

**Determinism (binding):** time is controlled by **backdating rows**, never by sleeping; the
fixtures are hermetic in-memory SQLite `StaticPool`. The **pattern** exemplar is
`tests/unit/services/test_parent_completion_guard_pins.py` — **a PATTERN reference only: the file
does NOT exist at HEAD `5cc5912f7`** (it is ADDED by `14332ff30`, an ancestor of the F-REVIVE head
`c3eded04a`). The **real HEAD exemplars** to copy the harness shape from are
`tests/unit/services/test_stale_running_sweep_pins.py` (SQLite `:memory:` + `StaticPool`, real
repos, raw-SQL seed helpers, backdated stamps) and `tests/job_queue/test_mission_live_guard.py`.
No test in this phase may touch the network, the real clock, or the live DB.

**Honest framing (repeated from plan-overview §10):** for the **brand-new** classifier module the
base-RED leg is an **import failure** — a weak RED that must not be credited as proof. The
load-bearing bidirectional evidence is on the **consumers** (P2/P3), where the base-RED is
behavioural.

### P1-9a — `tests/unit/services/test_liveness_truth_classifier_pins.py`

| Pin ID | Predicate | Base-RED leg | Head-GREEN leg | Mutation leg |
|---|---|---|---|---|
| **LTC-01** | the **classifier module**'s import graph is cycle-free (**no `daemon.repositories.*` / `daemon.services.*` import**) — *this is NOT "stdlib only": the module imports `daemon.constants` for `TERMINAL_INSTANCE_STATUSES`; "stdlib only" is true only of the **leaf*** | RED (the module does not exist) | GREEN | add a service import ⇒ RED |
| **LTC-02** | `LIVENESS_CLASS_VALUES` is exactly the frozen 7-tuple | RED | GREEN | reorder / drop a value ⇒ RED |
| **LTC-03** | `LivenessVerdict` has exactly the 7 frozen fields | RED | GREEN | add a field ⇒ RED |
| **LTC-04** | the truth table reaches **every** class (7 fixtures, one per class) | RED | GREEN | invert one class's precondition ⇒ RED |
| **LTC-05** | **precedence**: a fixture that satisfies two candidates resolves to the higher one (e.g. paused+alive ⇒ `PAUSED`; alive+live-descendant ⇒ `ALIVE_EXECUTING`; legit-park+refuted-status ⇒ `WAITING_LEGITIMATE`) | RED | GREEN | swap two precedences ⇒ RED |
| **LTC-06** | **false-positive direction**: a **RUNNING-status** instance whose **LATEST** task is **COMPLETED** and whose completed row carries a **FRESH `last_heartbeat_at`** ("looks alive" via the *unfiltered* heartbeat) is classified `STATUS_CLAIM_REFUTED` / flavor `completed_latest` at head. **Fixture (unambiguous):** the instance's **only** task row is that COMPLETED one ⇒ **I2 empty** (the durable "no live work" read). **I4(b) source (B5):** the LATEST task is resolved by the bound `TaskRepository.get_by_instance` (`ORDER BY created_at DESC`, tie-break `id DESC` — overview §8.2 I4 row), not an unstated read. **Base leg:** the unfiltered `child_has_recent_heartbeat` reads that completed row as live. **No conflict with §8.3 precedence:** `ALIVE_EXECUTING` (#3) requires a heartbeat on a **LIVE** task — a COMPLETED row is not live, so #3 does not match and #5 is reached. | RED | GREEN | weaken the terminal-witness precondition ⇒ RED |
| **LTC-07** | **false-negative direction**: an instance with NO terminal witness but a live task with a fresh heartbeat is `ALIVE_EXECUTING` — the "looks dead" reading must lose | RED | GREEN | require a terminal witness for `ALIVE_EXECUTING` ⇒ RED |
| **LTC-08** | a raising instance-row probe ⇒ `UNKNOWN` with a `probe-fault:` token; **never** a class | RED | GREEN | catch-and-ignore the exception ⇒ RED |
| **LTC-09** | a raising live-delivery probe ⇒ `UNKNOWN` (the candidate is **ineligible**, not false). **Fixture:** the completed-latest fixture of **LTC-06** — I2 is a required input of precedence 3, 5 and 6, so a faulted I2 leaves every candidate ineligible ⇒ `UNKNOWN` (never a false negative). | RED | GREEN | treat the fault as "no live delivery" ⇒ RED |
| **LTC-10** | a raising mission-obligation probe ⇒ `UNKNOWN` (I5 is **inside** I10, so the fault makes precedence 6's I10 UNKNOWN ⇒ that candidate is ineligible). **Fixture:** a WC instance with an outstanding commission, **no live delivery task** and **no terminal witness** ⇒ precedence 5 is ineligible and the faulted I5/I10 leaves no eligible-and-true candidate ⇒ `UNKNOWN`. | RED | GREEN | treat `None` as `False` ⇒ RED |
| **LTC-11** | a raising report-obligation probe ⇒ `UNKNOWN` (`DELIVERY_CARRIER_ABSENT` is **ineligible** — an unreadable report set cannot prove absence). **Fixture:** the row-6 all-conditions fixture (LTC-29) — **no terminal witness** ⇒ precedence 5 is ineligible ⇒ the faulted I10 arm leaves no eligible-and-true candidate ⇒ `UNKNOWN`. | RED | GREEN | treat the fault as "no final report" ⇒ RED |
| **LTC-12** | `UNKNOWN` ⇒ `flavor is None`, `policy_exempt is False`, `unknown_reason` non-empty, `reasons` non-empty, `witnesses` preserves the partial evidence | RED | GREEN | drop the partial evidence ⇒ RED |
| **LTC-13** | `policy_exempt`: completed-latest **root** ⇒ `True` | RED | GREEN | drop the root condition ⇒ RED |
| **LTC-14** | `policy_exempt`: completed-latest **child** ⇒ `False` **and** the reason token `completed_not_landed_child` is present | RED | GREEN | reuse the root derivation ⇒ RED |
| **LTC-15** | `policy_exempt`: failed-or-cancelled-latest ⇒ `False` | RED | GREEN | exempt every `STATUS_CLAIM_REFUTED` ⇒ RED |
| **LTC-16** | `policy_exempt`: a revive-stalled instance ⇒ `False` | RED | GREEN | exempt on the running status ⇒ RED |
| **LTC-17** | **Rule B**: `graph_task_probe` returning `False` **alone** never concludes a negative class (`DELIVERY_CARRIER_ABSENT` additionally needs the durable no-delivery / no-report / obligation evidence) | RED | GREEN | drop the durable preconditions ⇒ RED |
| **LTC-18** | `NEVER_DISPATCHED` is decided by the **canonical** `filter_never_dispatched_ids` (the classifier must not re-implement the predicate — the pin asserts the call is made) **and** the verdict records `witnesses["never_dispatched_predicate"] == "filter_never_dispatched_ids"` (**P-11** — the two-population divergence must be **visible**, not inferred) | RED | GREEN | inline a local predicate ⇒ RED |
| **LTC-19** | `freshest_witness_at` returning `None` ⇒ `UNKNOWN` (never "stale") | RED | GREEN | map `None` ⇒ idle ⇒ RED |
| **LTC-20** | the classifier is **deterministic**: the same fixture + the same injected `now` ⇒ the same verdict, twice | RED | GREEN | read the wall clock ⇒ RED |
| **LTC-21** | the classifier **never raises** — a matrix over **every** probe, each raised in turn, ⇒ a **verdict** (never an exception); the verdict is `UNKNOWN` **iff** the raised probe is a **required input of the candidate that would otherwise have matched** (a probe in **no** candidate's required-input set — e.g. I11 — leaves the class **unchanged**, per **LTC-23**) | RED | GREEN | let one exception escape ⇒ RED |
| **LTC-22** | **no knob**: `SESSION_IDLE_BY_DESIGN` appears **nowhere** in the lane's diff (symbol / env key / settings key) | GREEN at base | GREEN | add a flag ⇒ RED |
| **LTC-23** | **the tri-state root probe (Q2)**: probe `None` ⇒ the **structural fallback** decides (a structurally-root-shaped row ⇒ exempt); probe `False` ⇒ `policy_exempt is False` **even** for a structurally-root-shaped row; probe **raises** ⇒ `policy_exempt is False`, the fault token present in `reasons`, and the **CLASS unchanged** (`STATUS_CLAIM_REFUTED` is still reached) | RED | GREEN | treat `None` as `False` ⇒ RED / let the raise escape ⇒ RED |
| **PIN-1** | the **leaf** `daemon/liveness_vocabulary.py` imports **nothing** from `daemon.*` (AST over the package — complements LTC-01, which pins the **classifier** module) | RED (the leaf does not exist) | GREEN | import `daemon.constants` into the leaf ⇒ RED |
| **PIN-2** | **partition totality**: every fixture yields exactly one class ∈ `LIVENESS_CLASS_VALUES`; `unknown` is the **only** residual; no two candidates are eligible-and-true (generalises LTC-04/05) | RED | GREEN | let two candidates both match ⇒ RED |
| **PIN-3** | **durable core**: no class is concluded from a **non-durable** probe alone (generalises LTC-17) — the per-class durable cores are frozen in `plan-overview.md` §8.6 | RED | GREEN | drop a durable precondition ⇒ RED |
| **PIN-4** | **no policy**: the enum/flavor surface carries **no** consumer-policy token; `policy_exempt` is **not** derivable from any class member alone (constraint **VC-1**) | RED | GREEN | add a policy field to the enum ⇒ RED |
| **PIN-5** | **taxonomy parity**: the classifier's chat-source mirror ≡ `CHAT_SOURCE_TYPES` ≡ `USER_ORIGIN_CHAT_SOURCE_TYPES` (extends `tests/test_instance_source_filter.py:201`; the three equal copies today are `repositories/instance/repository.py:1355`, `tools/upgrade_journal.py:5426`, `tools/instance.py:3480` — the classifier's structural mirror would be the **fourth**) | RED | GREEN | fork the mirror ⇒ RED |
| **PIN-6** (**partial — R-14**, W-F Round 2) | the **frozen 6-gate-leg + 5-wake-leg → class table** (`plan-overview.md` §8.6) is a **DOCUMENTED reference**, not an executable mapping: the pin asserts **only the mechanically checkable subset** — (a) every "Our class" cell ∈ `LIVENESS_CLASS_VALUES`, (b) every flavor cell ∈ the frozen flavor tokens, (c) the **L5 obligations row carries the R-14 residual marker** (the residual itself is authoritative in `plan-overview.md` §11). The former claim that the table is "reproduced **exactly** by the classifier's own mapping" is **DROPPED** — **no such mapping artifact exists** (constraint **VC-6**). | RED | GREEN | drop a leg or a residual marker from the table ⇒ RED. |
| **LTC-24** | **the RENAME is applied at the value level** (mapping authoritative: `plan-overview.md` §1; the ONE phase1 copy is in P1-1a — cited, not restated): `LIVENESS_CLASS_VALUES` contains **`status_claim_refuted`** and **`delivery_carrier_absent`** (and the enum members are `STATUS_CLAIM_REFUTED` / `DELIVERY_CARRIER_ABSENT`); it does **NOT** contain `class_1_reconcilable_lie` / `class_2_carrier_minting_failure` — the **values are the contract** | RED (the module does not exist) | GREEN | reintroduce a former value (or a former member name) ⇒ RED |
| **LTC-25** | **the instance row is read as an ORM object**: the classifier reads `row.status` — **not** `row["status"]`. The fixture's repository returns an object exposing a `.status` attribute and **no** `__getitem__` ⇒ the class is reached. | RED (the module does not exist) | GREEN | read `row["status"]` instead ⇒ RED (a mapping read on an ORM row raises ⇒ the candidate is ineligible ⇒ `UNKNOWN`) |
| **LTC-26** | **the root derivation reads `source_type` from the instance's METADATA and fails closed on a non-`str`**: a row carrying `instance_metadata = {"source_type": "telegram"}` and `parent_id=None` ⇒ `policy_exempt is True`; a row whose `source_type` is **not** a `str` ⇒ **not** exempt (the `isinstance(source_type, str)` check, `daemon/tools/instance.py:3514`) | RED (the module does not exist) | GREEN | drop the `isinstance` guard ⇒ RED / read `source_type` as a column ⇒ RED |
| **LTC-27** (**C-3**) | a raising `final_report_probe` ⇒ `DELIVERY_CARRIER_ABSENT` is **ineligible** ⇒ `UNKNOWN` (an unreadable final-report set cannot prove absence). **Fixture:** the row-6 all-conditions fixture (LTC-29), which carries **no terminal witness** ⇒ precedence 5 is ineligible ⇒ the faulted probe leaves **no** eligible-and-true candidate ⇒ `UNKNOWN`. | RED | GREEN | treat the fault as "no final report" ⇒ RED. |
| **LTC-28** (**C-3**) | a raising `bus_pending_probe` ⇒ `DELIVERY_CARRIER_ABSENT` is **ineligible** ⇒ `UNKNOWN` (a faulted I10 branch is never False). **Fixture:** the row-6 all-conditions fixture (LTC-29), which carries **no terminal witness** ⇒ precedence 5 is ineligible ⇒ the faulted I10 arm leaves **no** eligible-and-true candidate ⇒ `UNKNOWN`. | RED | GREEN | treat the fault as `bus == 0` ⇒ RED. |
| **LTC-29** (**C-3, NON-VACUITY**) | the **all-conditions fixture** reaches `DELIVERY_CARRIER_ABSENT` / flavor `no_carrier_running`: status running, `graph_task_probe False`, empty live-delivery set, **I9 False** (no delivered report for the pair), **I10 True** (an unfulfilled obligation whose Task row is missing), and **no terminal witness** (no completed/failed/cancelled Task row) ⇒ precedence 5 is ineligible ⇒ precedence 6 is reached. **Base-RED repro candidate (anonymized; authoritative in overview §13.5(a) + §14.3, anomaly `58638f7e` — the reconciled `STATUS_CLAIM_REFUTED`/`completed_latest` SWEEP-side base-SQL shape, not this fixture):** latest task COMPLETED, no delivered `report_injections` row for (parent, child), status still running. | RED (the module does not exist) | GREEN | **invert I9** on the fixture (I9 `True` = "a final report WAS delivered" ⇒ the class is **unreachable** ⇒ **RED**) **or invert I10** (I10 `False` = no unfulfilled obligation ⇒ the class is **unreachable** ⇒ **RED**) — **both mutations are PROVEN to flip the pin** (P1 mutation legs). **Ratification R1:** the former example — "wire `report_obligation_probe` as I9 (the `¬p ∧ p` trap)" — was **INERT** on this fixture, which carries `mission=True` / `report_obligation=False`: the re-wiring leaves I9 at the fixture's own value `False`, so the class stays reachable and the pin stays GREEN. "NEVER wired as I9" (P1-2 row 6 / overview §8.2 I10) is a DESIGN prohibition, not a mutation leg. |

**The vocabulary-adoptability pins (PIN-1…PIN-6) belong to the overview's family **F1-I**; the root-probe
pin (LTC-23) belongs to **F1-D**.** Both families are the Architect's **P-10** corrections and are
carried in `plan-overview.md` §10. **PIN-6 is a PARTIAL pin (W-F / R-14):** it checks the documented
leg→class reference's mechanically checkable cells only — it does **not** claim the classifier
reproduces the table by an executable mapping (no such artifact exists).

### P1-9b — `tests/unit/repositories/test_task_witness_primitives_pins.py`

| Pin ID | Predicate | Base-RED leg | Head-GREEN leg | Mutation leg |
|---|---|---|---|---|
| **TWP-01** | `list_live_delivery_tasks_for_instance` exists and returns pending+running rows of ANY `task_type` | RED (the method does not exist at base — it was removed by `5f28bd29b`) | GREEN | add a `task_type` filter ⇒ RED |
| **TWP-02** | it excludes `completed` / `failed` / `cancelled` / `paused` rows | RED | GREEN | include `paused` ⇒ RED |
| **TWP-03** | it orders by `created_at` DESC | RED | GREEN | drop the ordering ⇒ RED |
| **TWP-04** | it is **not** the same query as `list_live_process_report_carriers_for_instance` (the widened scope is real) | RED | GREEN | alias the carrier query ⇒ RED |
| **TWP-05** | `child_has_recent_live_heartbeat` ignores a **COMPLETED** row's fresh heartbeat | RED (the method does not exist) | GREEN | drop the status filter ⇒ RED |
| **TWP-06** | `child_has_recent_live_heartbeat` accepts a **RUNNING** row's fresh heartbeat | RED | GREEN | invert the status filter ⇒ RED |
| **TWP-07** | `child_has_recent_heartbeat` is **byte-identical** to base (the additive change did not mutate the sibling) | GREEN at base | GREEN | change the sibling's SQL ⇒ RED |
| **TWP-08** | `freshest_witness_at` = MAX over `task.created_at` / `started_at` / `last_heartbeat_at` — one fixture per column | RED | GREEN | drop one column ⇒ RED |
| **TWP-09** | `freshest_witness_at` includes `message_queue.enqueued_at` | RED | GREEN | drop the message_queue leg ⇒ RED |
| **TWP-10** | `freshest_witness_at` returns `None` when the instance has **no** witness row | RED | GREEN | return the epoch ⇒ RED |
| **TWP-11** | `freshest_witness_at` reads **no** `last_activity_at` (a fixture with a fresh `last_activity_at` and no witness rows ⇒ `None`) | RED | GREEN | add the `last_activity_at` leg ⇒ RED |
| **TWP-12** | `freshest_witness_at_batch` returns a key for every requested id (missing ⇒ `None`) | RED | GREEN | drop missing ids ⇒ RED |
| **TWP-13** | `reconcile_turn_mirror` still returns the base dict shape **plus** `turn_mirror_drift` and the integer `turn_mirror_drift_count` (a strict superset) | RED at base (the two new keys are **absent** at base — the returned dict carries neither `turn_mirror_drift` nor `turn_mirror_drift_count`) | GREEN | drop either key ⇒ RED |
| **TWP-14** | the reconciler's drift is emitted at **WARNING** (caplog level assertion) | RED (DEBUG at base) | GREEN | keep `logger.debug` ⇒ RED |
| **TWP-15** | the reconciler's `drift_sink` receives the drift record with the instance id, status and work id | RED (no sink at base) | GREEN | drop the sink call ⇒ RED |
| **TWP-16** | the reconciler's **`FOR UPDATE` snapshot guards** and the `turn_transitions` contract are unchanged (a behavioural assertion over the same fixture the base uses) | GREEN at base (a control row) | GREEN | weaken the guard ⇒ RED |
| **TWP-17** (**Decision 3 / Req 5**) | **Root-failure observation:** a fed verdict `STATUS_CLAIM_REFUTED` / flavor `failed_or_cancelled_latest` on a **ROOT** (`parent_id` empty) emits exactly ONE rate-limited WARNING `root_failure_unlanded` (text-free) and increments the `root_failure_unlanded` counter in the drift record; a **child** emits neither. The flavor is produced by the BOUND I4(b) source (`TaskRepository.get_by_instance`, `ORDER BY created_at DESC`, tie-break `id DESC` — overview §8.2 I4 row; B5), read through the sink's injected `task_repository`; the root proof comes from the sink's injected `instance_repository` (or a `parent_id` carried in the record) — the constructor's keyword-only `task_repository` / `instance_repository` / `logger` parameters are exactly what this bound-source derivation demands (Ratification R3). **No status write, no reconciliation, no new service** (overview S-21/O15). | RED (no sink / no observation at base) | GREEN | drop the observation (or make it fire for a child) ⇒ RED |
| **TWP-18** | the truth-surface feed **reuses** the shared classification vocabulary — the sink returns a `LivenessVerdict` whose `klass` is a member of `LIVENESS_CLASS_VALUES` (it does **not** re-derive a parallel classification) | RED (weak RED, declared as such — the `liveness_truth` module does not exist at base ⇒ import failure; the load-bearing evidence is the mutation leg) | GREEN | return a bespoke/parallel class value (or a plain dict) instead of a `LivenessVerdict` ⇒ RED |
| **TWP-19** | the counter `turn_mirror_drift_count` **increments** on each detected drift (the returned dict's counter grows by one per drift event) — and it is **CUMULATIVE per repository instance** (LEADER RULING, Ratification R5: the counter lives on the `TaskRepository` object — `self._turn_mirror_drift_count`, initialized to `0` in `__init__` — and is **never reset**; a call that detects no drift returns the running total unchanged, so a sequence of calls measures drift VOLUME / backlog growth (P1-R2), which a per-call counter — resetting every call — could not) | RED (the counter key does not exist at base) | GREEN | return a constant counter ⇒ RED; **or** reset the counter per call ⇒ the second consecutive drift reads `1` instead of `2` ⇒ RED |

### P1-9c — `tests/unit/services/test_mission_obligation_predicate_pins.py`

| Pin ID | Predicate | Base-RED leg | Head-GREEN leg | Mutation leg |
|---|---|---|---|---|
| **MOP-01** | exactly **one** definition of the obligation fact (a source-level count over the repo) | RED | GREEN | add a second reader ⇒ RED |
| **MOP-02** | the ladder being **inactive** yields a REAL `False` (`unsettled is False`, `source == "inactive"`) — **not** UNKNOWN | RED | GREEN | return `None` when inactive ⇒ RED |
| **MOP-03** | an outstanding **non-advisory** commission ⇒ `unsettled is True`, `count > 0` | RED | GREEN | invert `unsettled` ⇒ RED |
| **MOP-04** | an outstanding **advisory** commission does **not** count (the advisory exclusion is inherited, not re-implemented) | RED | GREEN | drop `advisory_backfill IS FALSE` ⇒ RED |
| **MOP-05** | a commission on a **superseded** epoch still counts (cross-epoch) | RED | GREEN | restrict to the open epoch ⇒ RED |
| **MOP-06** | a **read fault** ⇒ `count == MISSION_READ_UNKNOWN (-1)` and `unsettled is None` and `anchor_has_unsettled_commission` returns `None` | RED | GREEN | return `0` on a fault ⇒ RED |
| **MOP-07** | `anchor_has_unsettled_commission` returns the `unsettled` field verbatim — on the fault path that is `None` (never `False`) | RED | GREEN | coerce `None` ⇒ `False` ⇒ RED |
| **MOP-08** | the **advisory-inclusive** reader `find_outstanding_commission_for_worker` is **not** used by the shared predicate | RED | GREEN | call the worker reader ⇒ RED |
| **MOP-09** | the shared predicate's result equals the gate's legacy count for the same fixture (**parity** — the gate's reader and the shared primitive agree) | RED | GREEN | diverge the two ⇒ RED |
| **MOP-10** | the mode ladder's decision is consulted **before** any row read (a flag-off fixture performs **no** commission query) | RED | GREEN | read first, then gate ⇒ RED |

---

## 5. Risks (phase-specific)

| # | Risk | Impact | Likelihood | Mitigation |
|---|---|---|---|---|
| P1-R1 | **A new module becomes a second authority.** A reader could treat `LivenessVerdict` as an authoritative liveness source. | High | Medium | The module is documented as **read-side only**; "a class may only be concluded from durable evidence; the surface never authorizes a write without a separately-pinned gate" (plan-overview §8.2). No production caller adopts it in this lane. |
| P1-R2 | **The drift WARNING floods the log** (the DEBUG downgrade was a deliberate 2026-08-02 decision). | Medium | **High** | The rationale comment is preserved; the drift is **counted** (`turn_mirror_drift` plus the **cumulative** integer `turn_mirror_drift_count` in the returned dict — R5) so the volume is measurable; the sink lets a caller rate-shape. The reviewer may pin a threshold — but the pin must not silently restore DEBUG (that re-hides the drift). Carried as plan-overview **R-7**. |
| P1-R3 | **The restored probe re-introduces a method the "surface-first" doctrine retired as dead.** | Medium | Low | The restoration is **required** by the watchdog's Leg 1 duck-type — the two are a matched pair. The docstring cites the removal commit (`5f28bd29b`) and the original motivation (`93da27b29`, anomaly `a370b036`), so the next reader sees why it is back. |
| P1-R4 | **The classifier's new predicate differs subtly from the gate's** (mode-awareness, advisory scope, epoch scope). | High | Medium | Pin **MOP-09** asserts parity with the gate's legacy count on the same fixture; **MOP-02** pins the inactive-mode semantics; **MOP-04/05** pin the advisory/cross-epoch semantics. |
| P1-R5 | **A P2/P3 worker widens a P1 file** to fit a downstream need, breaking single ownership. | High | Medium | Plan-overview §5.2 fixes the ownership; the P1 exit criterion requires P2/P3 to report **"zero edits to P1 files"**; the review diffs the P1 files against the P1 head. |
| P1-R6 | **`freshest_witness_at` is wrong about which columns are witnesses** (e.g. `completed_at` excluded — deliberately, since a completed row is *terminal* evidence, not liveness). | Medium | Medium | The column list is written into the docstring and pinned per-column by **TWP-08**; a reviewer who wants a different set changes the pin, not the implementation silently. |
| P1-R7 | **Adding `drift_sink` to `reconcile_turn_mirror` is an ADDITIVE signature change** (one optional keyword-only parameter; the existing parameters, the `FOR UPDATE` guards and the returned dict's base shape are unchanged) and a caller passes it positionally by accident. | Low | Low | The parameter is **keyword-only** with a default of `None`; all existing callers keep working unchanged (RF §3's caller list is enumerated in the review packet). |

---

## 6. Exit criterion

**P1 is DONE when — and only when — every item below is true:**

1. `daemon/services/liveness_truth.py` exists, imports cleanly, and the module-level import graph
   contains **no** `daemon.repositories.*` / `daemon.services.*` import (**LTC-01** — *not* "stdlib
   only": the module imports `daemon.constants`; only the **leaf** is stdlib-only).
1a. `daemon/liveness_vocabulary.py` exists, imports cleanly, and imports **nothing** from `daemon.*`
   (**PIN-1**); the six adoptability constraints **VC-1…VC-6** and the frozen leg→class table hold
   (**PIN-2…PIN-6**, with **PIN-6** the PARTIAL documented-reference pin — W-F / R-14, not a full-parity claim).
2. `LIVENESS_CLASS_VALUES` is exactly the frozen 7-tuple and `LivenessVerdict` has exactly the
   7 frozen fields (**LTC-02**, **LTC-03**).
3. The classifier reaches every class, honours the precedence, never raises, and maps every probe
   fault to `UNKNOWN` with a machine token (**LTC-04**…**LTC-12**, **LTC-21**); in particular it reaches every class **including `DELIVERY_CARRIER_ABSENT` (`LTC-29`) — non-vacuity**: the all-conditions fixture must actually land in that class, and the two new fault paths are pinned (**LTC-27** / **LTC-28** — C-3).
4. `policy_exempt` is derived **structurally** and never from a config knob; the completed-latest
   child carries the reason token `completed_not_landed_child` (**LTC-13**…**LTC-16**, **LTC-22**);
   the tri-state root probe's three states are pinned (**LTC-23**); the **ORM-row** read and the
   **metadata** `source_type` read (with the fail-closed `isinstance` guard) are pinned
   (**LTC-25**, **LTC-26**); the verdict records `witnesses["never_dispatched_predicate"]`
   (**LTC-18**).
4a. The class vocabulary carries the **neutral values only** — `status_claim_refuted` /
   `delivery_carrier_absent`, never the former `class_1_reconcilable_lie` /
   `class_2_carrier_minting_failure` (**LTC-24**).
5. `list_live_delivery_tasks_for_instance` is restored with the exact `93da27b29` semantics
   (**TWP-01**…**TWP-04**); `child_has_recent_live_heartbeat` is added and additive
   (**TWP-05**…**TWP-07**); `freshest_witness_at` (+batch) is added and reads **no**
   `last_activity_at` (**TWP-08**…**TWP-12**).
6. The reconciler's drift is WARNING-visible, structured, feedable, and its base contract is intact
   (**TWP-13**…**TWP-19**); the drift is **counted** as `turn_mirror_drift_count` and the
   root-failure observation fires once with its counter (**TWP-17**). **Deferrals (binding):** this
   lane does **NOT** flip root status and does **NOT** reconcile — Req 4 = detect + COUNT only
   (overview **S-20 / O14**), Req 5 = a read-side WARNING + counter only (overview **S-21 / O15**).
7. The shared mission predicate exists in **one** place, is mode-aware, advisory-excluding,
   cross-epoch, and fault-true (**MOP-01**…**MOP-10**).
8. **Every predicate change carries a head-GREEN leg, a base-RED leg, and a mutation leg**, and the
   mutation leg flips the pin (**P1-10**). A pin whose mutation does not flip it is a **FAIL**, not
   a warning.
9. **The FC sweep is 7/7 GREEN**: FC-1 (`error_reporting.py:505-508` byte-identical), FC-2
   (`instance_read.py:293-303` byte-identical), FC-3 (no `SESSION_IDLE_BY_DESIGN`), FC-4 (no
   migration, no `instances` column), FC-5 (no gate-leg polarity change; `MISSION_READ_UNKNOWN` is
   still `-1`), FC-6 (`child_reports.py` diff empty in P1), FC-7 (the `instance/repository.py` and
   `mission_record/repository.py` diffs empty in P1).
10. **The POK grep pin is GREEN**: no new code in this phase reads `instances.last_activity_at`.
11. **Zero edits to P2/P3-owned files** — the P1 diff touches **only**:
    `daemon/services/liveness_truth.py` (new), `daemon/liveness_vocabulary.py` (new),
    `daemon/repositories/task/repository.py`, `daemon/services/mission_record_reads.py`, and the
    three new pin files.
12. **Zero edits to the P1-owned files by P2/P3** — P2 and P3 must report **"zero edits to P1
    files"** in their exit evidence (plan-overview S-16).
13. **The class vocabulary carries the NEUTRAL names only** — `STATUS_CLAIM_REFUTED` /
    `DELIVERY_CARRIER_ABSENT` (the values `status_claim_refuted` / `delivery_carrier_absent`);
    `CLASS_1_RECONCILABLE_LIE` / `CLASS_2_CARRIER_MINTING_FAILURE` appear **only** as the
    left-hand side of the mapping; the flavors are unchanged.

**Explicit zero-edit wording for the downstream phases (binding, quoted into P2 and P3):**
> *"P2 and P3 consume P1's symbols with **ZERO edits to P1-owned files**
> (`daemon/services/liveness_truth.py`, `daemon/liveness_vocabulary.py`,
> `daemon/repositories/task/repository.py`,
> `daemon/services/mission_record_reads.py`). If a downstream need appears to require a P1 change,
> the worker STOPS and reports the required change back to the planner — it does not make the edit."*

---

*End of Phase 1. P2 and P3 are specified by their own phase files — [`phase2-plan.md`](./phase2-plan.md) (the P2 authority) and [`phase3-plan.md`](./phase3-plan.md) (the P3 authority); plan-overview §5.3/§5.4 are summaries that cite them.*
