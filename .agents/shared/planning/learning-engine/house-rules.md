# HOUSE RULES (ruled conventions) — Learning Engine plan set

This file carries the plan set's **house rules**: conventions that bind **every** lane in this
programme, not one phase. Each rule is quoted verbatim from its ruling, carries its provenance,
and is cited from the phase body that owns the surface it constrains. The plan set's
`decisions.md` carries the same rules in its **Part H** (the ledger home); the rule text is
identical in both, and this file is the long form (evidence + operational reading).

**SCOPE NOTE (2026-12-05):** THIS FILE CARRIES THE TWO REGISTERED-GATE RULES (HR1 measurement-before-iterating · HR2 one-writer-lane-at-a-time). The "house migration rule" that `phase4-plan.md` G4.1/T4.1 invoke is the migration-file discipline (every new SQLModel column carries its own `daemon/migrations/versions/*.sql`; the `.sql` runner is SQLite-only) and lives in the blueprint and `decisions.md` — NOT here.

**Rule index**

| rule | subject | cited from |
|---|---|---|
| HOUSE RULE 1 (registered-gate measurement) | a lane that touches a REGISTERED gate instrument must EMIT A MEASUREMENT before it keeps iterating | `phase3-plan.md` §6 fence 9 · `phase3-plan.md` T3.8 · `decisions.md` Part H · `phase4-plan.md` T4.9 (the pair citation) |
| HOUSE RULE 2 (registered-gate one-writer) | a REGISTERED GATE INSTRUMENT has ONE WRITER LANE AT A TIME | `phase3-plan.md` §6 fence 9 · `phase3-plan.md` T3.8 · `decisions.md` Part H · `phase4-plan.md` T4.9 (the pair citation) |

Phase 4's own gates — `phase4-plan.md` G4.13 (the engine-core footprint closure) and G4.14 (the sink's permanent disarm) — enforce P4's declared footprint and the no-arming invariant; both are asserted by the same pack that carries the pair citation (T4.9).

---

## HOUSE RULE (registered-gate measurement)

> **A LANE THAT TOUCHES A REGISTERED GATE INSTRUMENT MUST EMIT A MEASUREMENT BEFORE IT KEEPS ITERATING.** When you modify a registered gate, produce a run and its REAL OUTPUT before iterating further. A gate that can go false-green is the most expensive failure mode in this build, because it is SILENT — and a backgrounded subshell that loses a `pass()`/`fail()` increment is precisely a false-green generator.

**Provenance:** proposed by the **developer**, **UNPROMPTED**, during the Phase 3 fix round
(2026-12-04) — it raised the defect it had just found instead of waiting to be asked.

**The evidence (the incident that produced the rule):** a worker left a regression in the
**registered** pack (`test/packs/learning_engine_cost_unit_test.sh`): it **backgrounded all 17
mutation legs**, and `pass()`/`fail()` increment a plain shell variable — so a backgrounded
subshell **LOSES the increment**, meaning **a failing leg would have become invisible in the
verdict**. It also spliced stray `wait`s into argument lists that would have created a `wait/`
directory in the worktree root. It was caught only because someone **happened to time the
artifact** — the rule exists so that timing is not the ONLY thing that catches a false-green.

**How it is read operationally:**

1. If you modify a **registered** gate instrument (a pack listed in `.agents/tester/PACKS.md`, an
   audit script under `scripts/audit/`, or any gate whose verdict another lane consumes), you
   **EMIT A MEASUREMENT** — a real run and its **REAL OUTPUT** — **before** you keep iterating
   on it.
2. The measurement is the artifact of record: the run's own output, never a claim about it.
3. A gate that can go false-green is the most expensive failure mode in this build, because it
   is **SILENT**; a backgrounded subshell that loses a `pass()`/`fail()` increment is precisely a
   false-green generator.

**Scope:** every lane in this programme. A lane that finds a false-green in a registered
instrument **reports it** (as this one did) rather than iterating past it.

---

## THE PAIR — HOUSE RULE 1 + HOUSE RULE 2 (they bind TOGETHER; read them as one rule)

**(1) ONE WRITER AT A TIME** — a registered gate instrument has a single writer lane at any moment; and
**(2) THE WRITER MUST EMIT A MEASUREMENT BEFORE IT KEEPS ITERATING** — the writer's own runs are the evidence.

Either half alone is insufficient: one writer with no measurement still ships a false-green gate, and a
measurement with two writers still measures a file that changed under it. **A lane that touches a registered
gate obeys BOTH.**

## HOUSE RULE 2 (registered-gate one-writer)

> **A REGISTERED GATE INSTRUMENT HAS ONE WRITER LANE AT A TIME.** A lane that needs a registered gate changed makes the change; a lane that needs it *run* runs it. If two lanes both need to edit it, they do not edit concurrently — one lands, the other re-reads and applies on top. **The lease protects RUNS; it does not protect EDITS to the artifact under test.** Evidence: the pack overwritten twice, a 233 s run killed mid-flight, and — the deeper cost — **a verdict that could never have been trusted had it been produced.**

**Provenance: the INCIDENT, not a person.** This rule is attributed to what happened, not to who did it:
two lanes held concurrent write authority over the same registered instrument — one adding its containment
set, one refining the pack's secret scan — and the artifact was edited under a running lane.

**The incident's shape (recorded so the rule is not a platitude):**

* The pack was overwritten at **10:54:59** and again at **11:08:52** while the other lane held the lease.
* The overwrite was a **“parallel version” that OVERWROTE BYTES THE OTHER LANE HAD JUST REVERTED** — the
  signature of two lanes each believing they owned the file.
* A **233-second run died with a bash syntax error at line 1395** — a line truncated mid-string, the
  signature of **bash reading a script lazily by byte offset** while the file was replaced underneath it.
* **A run whose bytes shift mid-flight cannot produce a verdict at all.**
* The deeper cost is not the crashed run: it is **a verdict that could never have been trusted had it been
  produced.**

**The lease protects RUNS; it does not protect EDITS to the artifact under test.** A lease is taken for a
run; the bytes on disk are a separate resource, and two lanes editing them concurrently produce a run that
measured nothing.
