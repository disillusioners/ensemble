# Phase 2 — THE REPORT CONTRACT: the closed false-dark vocabulary, the two mandated signals, the seven-slot metric structure, and the classifier harness

**Amendments:** `architecture-recommendation.md` AMD-n applies to this phase; where this body and an amendment disagree, the amendment wins.
**Depends on:** **nothing** — a ROOT. **FEEDS IN (declared shapes P2 renders; NOT edges):** P1 (the dark-switch registry + the surface census + the consolidation map — the report's sections 1, 2 and 6) · P3 (the cost spine: M1, the lane rollup, the threshold key — section 4) · P4 (the receipt & attribution spine: the `pok_write_gate_ledger.instance_id` join, the carrier enum, the POK admission receipt — section 3).
**Feeds:** P5 (the renderer: the artifact writer, the PENDING board landing, the consumer, the staged
release). **P5 owns the engine attach** — the two `JobSpec`s, the boot pass, the kill-switch rider and
the late-bound getters are **P5's** (its D5.4a/D5.5/D5.15/D5.16). This phase owns **no attach**.

**Authority.** This phase is a planning document. Its authority is the commission brief
(`.agents/shared/planning/learning-engine/_commission-brief.md`) **as amended by**
`_revision-2-addendum.md`, **as corrected by** `_revision-3-errata.md`. Read order is brief →
revision-2 → revision-3; where two disagree the later file wins. Every probe finding is cited as
"probe finding, relayed"; every code claim carries `file:line` and was **re-verified in the WORKTREE**
`/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (house rule
`source-01-never-read-the-checkout`; the main checkout is detached at `bf4bfde6e720` where
`daemon/api.py` is shorter and `w5.py` / `tool_usage_observation.py` are absent — checking there yields
FALSE CONTRADICTIONS). No Emperor words are quoted: none are attributed in-tree for this phase.

**RELOCATION NOTICE — this phase's decisions MOVED OUT OF `phase5-plan.md`.** P5 was written as a
single catch-all and acquired a block of decisions that belong to the report-contract phase. They are
**relocated here**; P5 keeps the renderer's mechanics and cites this document. The map is in §11 and
is auditable: **26 P5 decision rows** were read (D5.1–D5.25, including D5.4a); **10 relocate** here
and **16 stay**. **Six relocated decisions keep their original D5.x id as their row id here**
(`D5.3`, `D5.10`, `D5.11`, `D5.12`, `D5.17`, `D5.18`) so no cross-reference anywhere in the program
dangles; **four are re-issued under a new id with the old id kept as the anchor**
(`D5.19 → D2.4/D2.5`, `D5.20 → D2.10`, `D5.21 → D2.12`, `D5.22 → D2.1` — see §11.1). P2's own new
decisions are numbered `D2.1`–`D2.14`. **P5's §3 table ALREADY carries the tombstones for the 10 relocated rows** — committed at `phase5-plan.md:104+`, where the pointer rows stand in place of the bodies; **the ids stay resolvable in BOTH documents** (this one carries the relocated register, P5 carries the pointers).

**Phase-numbering note.** The commission names P1..P5 without allocating them. This document states
its scope exhaustively so it can be reconciled against `plan-overview.md` when that file lands.

---

## 1. Objective

1. **Own the report CONTRACT** (brief C14) — the ordered spine, the `(value, method, coverage,
   timestamp)` value rule, the secret-free rule, and the "proposes, never acts" rule. The report is a
   **portable artifact**, not a control surface.
2. **Own the CLOSED false-dark label set** (brief C9) — `S1–S6` **plus** census `FD-1..7`, **plus**
   `S7`, each with a one-line definition and one concrete example. A free-text label is **REFUSED at
   the emitter**: the vocabulary is data, and the emitter is a lookup, not a formatter.
3. **Own the two MANDATED SIGNALS' concrete form** (brief C9) — STALENESS in two labelled legs
   (never "never-verified" for a dark leg) and CAPTURE ADMISSION as a reachability denominator plus an
   ineligible bucket.
4. **Own the SEVEN-SLOT metric STRUCTURE** (brief C10) — exactly seven slots with four fields each
   (`name · surface · computation · EXISTS|CREATE`), every slot marked
   **`TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`**, plus the CUT-LIST table and the
   PROVISIONAL-to-CUT migration rule as a schema field.
5. **Own the CLASSIFIER HARNESS** (brief C10) — a **table-driven** harness whose bucket definitions
   are DATA, which **refuses to classify without the required evidence**, with **A–E marked
   `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay`** and exactly one rule wired now:
   **"no receipt ⇒ UNKNOWN, never a guess."**
6. **Own the SIX delivery budgets' render contract** (brief C15 as superseded) and the **posture
   line** (brief C12 as corrected by E1/E4) — both are report SECTIONS whose shapes must be fixed
   before the renderer exists.
7. **Own the ARBITRATION HEADLINE** (brief C16 / addendum §9) — the report's first line names the gap,
   and the report says out loud that its own numbers are ambiguous because of it.

---

## 2. Scope

**In.**
- The report contract: the ordered section spine, the value shape, the secret-free discipline, the
  "no daemon action" rule, and the single front-door read's payload shape.
- The false-dark label module: the closed vocabulary as DATA (`S1–S6`, `FD-1..7`, `S7`), each with a
  definition + a citable example; the emitter that refuses free text.
- The two mandated signals' row shapes (STALENESS two legs; CAPTURE ADMISSION five columns).
- The seven-slot table + the cut-list table + the `superseded_proposals[]` schema field.
- The classifier data table + the table-driven harness + the A–E placeholders + the UNKNOWN rule.
- The six-budget table (observability class per budget) + the unchanged conclusion.
- The posture line's three labelled facts + the corrected `door_state` wording.
- The arbitration headline's placement in the report.
- The acceptance gates for every one of the above.

**Out.**
- The artifact writer, the HTML/JSON render, the board landing, the consumer, the disposition join,
  the staged release — **P5** (its D5.1/D5.2/D5.4/D5.4a/D5.5/D5.6/D5.7/D5.8/D5.9/D5.10/D5.13/D5.15/
  D5.16/D5.23/D5.24/D5.25/T5.1–T5.7/T5.11–T5.13).
- The engine attach: the `JobSpec`s, the boot pass, the kill-switch rider, the late-bound getters —
  **P5** (D5.4a/D5.5/D5.15/D5.16). **One line only: P5 owns the attach.**
- The M1 table, the rollup, the threshold key, the metrics family and its pull adapter — **P3**.
- The `instance_id` ALTERs, the POK admission receipt, the carrier enum — **P4**.
- The dark-switch registry's CONTENT and the census's CONTENT — **P1**.
- Any metrics family, any settings flip, any new SQL table, any code at all (this is a design phase;
  the modules it names are DATA modules P5 imports).

---

## 3. Decisions

| ID | Decision | Rationale (anchor) | Rejected |
|---|---|---|---|
| **D5.3** *(relocated from P5)* | **The report renders every value as `(value, method, coverage, timestamp)` or as `UNMEASURABLE(<reason>)`.** No section may emit a bare number, and **no section may emit a zero it did not measure.** An absent section is rendered as `UNMEASURABLE(<reason>)` **in place** — never omitted, because an omitted section reads as "not applicable", which is a different claim. | Brief C14 + brief C8's census discipline ("EVERY count is emitted as `(value, method, coverage, timestamp)` — never a bare number"); brief C9's S4 ("structural-zero-reported-as-store-property") and S5 ("denominator-wrong-by-construction") are exactly the shapes a report INVENTS when it prints a bare number. The quoted principle (via the front door): "an honest gap beats a fabricated number." | Printing `0` for an empty leg (S4); printing lane-hours without its `320 task rows / 6,457 instances` caveat (P3 D3.5 — probe finding, relayed); omitting a section (it reads as "not applicable"). |
| **D5.10** *(relocated from P5)* | **The single front-door read is the report artifact's JSON — and that JSON carries BOTH the pending set and the ledger rollup.** No new REST route in v1; the artifact IS the payload. | Brief C14: "The engine provides the SINGLE front-door read (pending + ledger in one call)." A new route is a new auth surface with its own 401/302 story and its own 503 contract (E1) — for data the artifact already carries to its only consumer. | A `GET /api/learning-engine/report` route (new surface, new auth posture, no new consumer). |
| **D5.11** *(relocated from P5)* | **The posture line carries exactly THREE labelled facts**: `own_posture` (dormant / shadow / live, derived from the engine switches via `describe_use_engine_flags` — `daemon/services/engine/boot.py:246-283`), `door_state`, and `source_per_signal` (which substrate each mandated signal came from). **The report is VALID in all three postures** and states its own posture. | Brief C14 ("the posture line"), brief C15's posture-agnosticism ("the report is valid in dormant/shadow/live and states its own posture"), and POK row `engine-posture-01-use-engine-flags-truthful` (the posture line must render REAL flag values — a flag-blind claim is false). `describe_use_engine_flags` renders `"all unset (0/N)"` or `"SERVICES_A_USE_ENGINE=1 … (2/N)"` from the live env (`boot.py:263-283`) — a truthful renderer, not a claim. | An unconditional "the system is healthy" line (the false-green the whole program exists to detect); a posture line that omits `own_posture` when the engine is dormant (that is precisely when a reader needs it). |
| **D5.12** *(relocated from P5)* | **`door_state` is stated in the CORRECTED form, verbatim:** *"On live the D6 act is ONE switch because `ENSEMBLE_AUTH_ENABLED=true` is set in the env tier, so `auth_config` is populated and the door never 503s. The 503 path itself is REACHABLE and is the designed fail-closed contract for the auth-OFF posture; it is not a dead branch."* And on the switch: *"the door is never **refusing**-gated; the switch can only DARKEN a family (`{"state":"dark","reason":"census_gated"}`), never refuse a request."* The **door is LIVE**: 21 of 37 families served `state="live"` over HTTP on 2026-12-02 (probe finding, relayed). `limits.metrics_enabled` is the **census/exposition COLLECTION gate**, **not** a door gate. | E1: `api_router.include_router(metrics_router)` is **UNCONDITIONAL** (`daemon/api.py:7263`); `app.state.auth_config` has exactly **two** assignment sites, both auth-guarded (`daemon/api.py:7140` inside `if auth_enabled:`, and `:3828` in the lifespan) ⇒ in auth-OFF neither runs and `_require_auth_on` raises 503 (`daemon/routers/metrics.py:139-155`, whose own docstring calls it "The D3 fail-closed posture"). E4: `provider.census_enabled` reads **through** `CensusSampler.gated` (`daemon/services/metrics_query/provider.py:119-132`) and only produces the `census_gated` dark reason (`daemon/services/metrics_query/availability.py:9-15`, `:99-100`); the knob's own two call sites are the census tick (`daemon/services/metrics_census.py:355-363`) and the exposition body (`daemon/services/metrics_listener.py:482-493`), and only F24 ANDs it (`daemon/services/metrics_query/wiring/w5.py:205`; `:55`/`:179` are docstring lines). The door's own contract text is at `daemon/routers/metrics.py:213-218`. | REVISION 2's "the 503 is UNREACHABLE" (INVERTED — E1); "the two-switch package" (the one-switch conclusion survives, for the opposite reason); "the door never reads the switch" (it reads through, and only ever darkens). |
| **D5.17** *(relocated from P5)* | **The report is SECRET-FREE by construction: names + `sha256[:12]` prefixes only.** No key material, no credential, no connection string, no absolute host path outside the declared `data_dir` root. A section that cannot be stated without a secret states the **FACT** of the omission. **The rule is enforced by the WRITER, not by a render-time redaction pass.** | Brief C14: "Portable; secret-free (names + `sha256[:12]` prefixes)". The house has paid for this twice: the 2026-10-03 probe leaked a live `OPENAI_API_KEY` + `SYSTEM_ENCRYPTION_KEY` into a transcript (critical note `8fe271db`), and critical note `e33c34f5af4278a0` records an `env`-continuation leak into a pack transcript. **A report is a transcript-shaped artifact.** | Redacting at render time only (a filter that can be forgotten by one section is a filter that WILL be forgotten); naming a key's value and calling it "internal". |
| **D5.18** *(relocated from P5)* | **THE SEVEN METRIC SLOTS ARE A TABLE SHAPE WITH FOUR FIELDS EACH — `name · surface · computation · EXISTS\|CREATE` — AND EVERY SLOT IS MARKED `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`.** `EXISTS` = computable today = **READ scope**; `CREATE` = must be instrumented = **BUILD scope**. **No metric is invented.** A CUT-LIST table sits beside them: **a cut item is NOT built, even if an earlier brief proposed it.** The cost probe's **M1–M7 is explicitly NOT "the seven"**. | Brief C10 verbatim: "Define exactly SEVEN SLOTS with those four fields + a CUT-LIST table; mark every slot 'TO FILL FROM THE REVIEW'S SPEC — reconcile on relay'; populate only from a citable probe finding, labelled PROVISIONAL; do NOT treat the cost probe's M1–M7 as 'the seven'." | Filling the slots from the probes (a fabricated metric spine — the review's spec is not the probe's list); leaving the slots out (the report could not be reconciled when the spec arrives). |
| **D2.1** | **THE REPORT CONTRACT IS AN ORDERED SPINE OF EIGHT SECTIONS, and the order is FIXED.** (1) the **DARK-SWITCH REGISTRY** (P1) · (2) the **census with its accuracy statement** (P1) · (3) the **two mandated signals** (P4 + P1) · (4) **lane-hours (rough) and tokens** (P3) · (5) the **false-dark labels emitted** (this phase) · (6) the **consolidation map** (P1) · (7) the **posture line** (this phase) · (8) **`proposed_actions[]`** (this phase + P5). **Four further blocks RIDE as labelled blocks, not as new spine entries**: the threshold publish (P5 D5.23), the six-budget delivered-vs-exists table (D5.21), the carrier enum (P5 D5.22), the `D-BY-PROOF` labels (D5.20), and the seven slots + cut list (D5.18). | Brief C14 verbatim: "carries (in order) the DARK-SWITCH REGISTRY, the census with its accuracy statement, the two mandated signals, lane-hours (rough) and tokens (M1, or 'UNMEASURABLE' honestly if M1 is judged out of v1), the false-dark labels emitted, the consolidation map, the posture line, and `proposed_actions[]` with `group_id`/`depends_on`." P5 §3 already carries the same eight-row table; relocating it here makes one owner. | A different order (the order is the reader's contract — the registry is first because it is the section that explains why the other sections look wrong); adding a ninth spine section (the riding blocks are labelled blocks — a spine section implies a required order the brief did not specify). |
| **D2.2** | **THE FALSE-DARK LABEL SET IS CLOSED, AND IT IS DATA — AND ITS COUNT COMES FROM THE RECONCILIATION TABLE (D2.16), NOT FROM THIS ROW.** The vocabulary is `S1–S6` **plus** census `FD-1..7` **plus** `S7`; each label carries `{id, definition, example, evidence}`, and the **emitter refuses an unregistered label**. **THE COUNT (as derived from D2.16's table): names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined today · 7 emittable today** (the `FD-1..7` rows are defined in NO in-tree document and are therefore NOT emittable until the routed research task lands). **This row's prior "20 labels" is SUPERSEDED.** | **AMD-11 + the reviewer's finding that G2.3 was unsatisfiable as written** (the set asserted 20 at D2.2, 21 at D2.3, and enumerated 14 rows). The count is now a DERIVED quantity of one table, so it cannot drift from the enumeration. | A count asserted beside an enumeration (the prior body — the two disagreed); treating the undefined FD rows as emittable (seven undefined rows in a "closed" set is itself a false-dark risk). |
| **D2.3** | **`S7` (switch-scope misread) IS A MEMBER OF THE CLOSED SET** — declared as a NEW label by the consolidation map's decision **D-CM-1** (`consolidation-map.md` §6), and carried as its own row in D2.16's reconciliation table with `in commission? = no` and `provenance = plan`. **Its prior "21 labels, not 20" is SUPERSEDED** — the count now lives in D2.16's table. | **AMD-11 + the reviewer's G2.3-unsatisfiable finding.** D-CM-1 owns the *finding* (a real shape the commission missed); this phase owns the *vocabulary* (the row that makes it emittable). | Asserting the count here (the prior body); a second closed-vocabulary declaration (two closed sets would be a defect). |
| **D2.4** | **STALENESS IS TWO LABELLED LEGS, AND THE DARK LEG IS LABELLED `DARK`, NEVER `NEVER-VERIFIED`.** Leg 1: `last_verified` coverage, labelled **LIVE**. Leg 2: the gate's `verify_count`, labelled **DARK until `pok_gate.semantic_enforcement` is ON**. The row shape is fixed (below). The report MUST NOT merge the two legs, and MUST NOT print `0` for leg 2. | Brief C9 verbatim: "STALENESS = two labelled legs (`last_verified` coverage LIVE; gate `verify_count` DARK until `semantic_enforcement` ON — never report dark as never-verified)". **Code-verified at this tree:** `verify_count` has exactly ONE writer, the tool's **no-delta MERGE** path → `_stamp_target_verification` (`daemon/tools/pok.py:1271`, `:629-652`) → `POKRepository.record_verification` (`daemon/repositories/pok/repository.py:936-951`). That path is reached only for a NON-shadow verdict: in SHADOW the gate returns `(None, verdict)` early (`daemon/services/pok_service.py:844-847`) and no MERGE executes ⇒ **with `semantic_enforcement` OFF the writer is structurally unreachable** — leg 2 is genuinely DARK, and "0 verified" would be a **false** statement. Leg 1 is live: the no-op echo path refreshes `last_verified` (`daemon/services/pok_service.py:577-584` → `stamp_last_verified`). | One merged "staleness score" (it would average a live leg with a dark one — S1, two-ceilings/two-populations); reporting leg 2 as `0` (S4 — a structural zero reported as a store property); reporting leg 2 as "never verified" (the dark leg is dark, not empty). |
| **D2.5** | **CAPTURE ADMISSION IS A REACHABILITY DENOMINATOR PLUS AN INELIGIBLE BUCKET — FIVE COLUMNS, EXACTLY.** `attempted · admitted · refused_by_reason · ineligible · unknown`. `ineligible` is a **named bucket, not a residue**: it counts rows that **cannot reach the admission gate at all**, with the named vacuity that `pok_family_full` **cannot fire for the 332 no-family-key rows** (probe finding, relayed) — those rows have no family to exceed, so their absence from `refused_by_reason` is a **structural property of the denominator**, not a pass. | Brief C9 verbatim: "CAPTURE ADMISSION = reachability denominator + ineligible bucket (`pok_family_full` cannot fire for 332 no-family-key rows)". **Code-verified:** the family cap is applied only when `_slug_family(slug)` is not `None` (`daemon/services/pok_service.py:657-660`; `_slug_family` → `pok_family_key`, `:183-186`), and the bound is `POK_FAMILY_MAX = 3` (`:151`) ⇒ **a slug with no family key can never trigger `pok_family_full`** — the 332 figure is structurally explained, not merely observed. `unknown` is the fifth column because "we could not determine" is a distinct outcome from "refused" (the UNKNOWN rule, D2.11). | A single admitted/refused ratio (it hides the ineligible bucket ⇒ the ratio's denominator is wrong by construction — S5); counting the 332 as "not refused" and calling that coverage (it is a **vacuity**, and it must be named). |
| **D2.6** | **VERDICT METRICS COUNT JUDGED WRITES, NOT LEDGER ROWS.** Where a slot counts gate outcomes, its computation filters the ledger to **`phase = "ADMISSION"` rows whose `verdict` is a judged verdict** — it does **not** divide by total ledger rows (which carry `RETRIEVAL` rows, `ASK_*` rows and `EXECUTION` rows in the same table). **The affected slot is the gate-verdict slot among the seven** (its id is `TO FILL`; the RULE is fixed here and survives the relay). | Brief C9 verbatim: "Verdict metrics count JUDGED WRITES, not ledger rows." The ledger is multi-phase by construction: `POKWriteGateLedger.phase` distinguishes `ADMISSION` / `ASK_MINTED` / `ASK_ANSWERED` / `ASK_EXECUTED` / `RETRIEVAL` / `EXECUTION` (`daemon/repositories/pok/models.py:443-…`, **24 columns** — AST-parsed), and one write produces **two** rows in a plain ACCEPT/MERGE chain (the verdict row + the execution row) and **three** in an ASK chain (the ledger's own docstring, `:443-470`). A ledger-row denominator therefore over-counts every write by 2–3×. | Counting ledger rows (the denominator is wrong by construction — S5); counting only `EXECUTION` rows (that measures the tool, not the judge). |
| **D2.7** | **THE `TO FILL` MARKERS ARE LITERAL AND EVERY SLOT CARRIES ONE.** The seven slot rows and the five A–E classifier rows each carry the marker string **verbatim** — `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` for the metric slots, `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` for the classifier buckets. **The markers are not paraphrases and are not consolidated**: a reader (or a script) must be able to grep the artifact for the marker and find **12 marked ROWS** — 7 slot rows + 5 bucket rows. (The census is over marked rows, not over prose mentions: the program may *refer* to the marker string, but only a table ROW may carry it.) | Brief C10 names both marker strings, in two different forms (SPEC for the metrics, TESTS for the classifier). Collapsing them into one phrase would lose the distinction between "the review says what to compute" and "the review says what shapes to test". | Paraphrasing the marker ("TBD" / "to be defined") — it stops being greppable and its loss becomes invisible; omitting a marker on a slot that *looks* well-determined (that is exactly the slot a reader trusts wrongly). |
| **D2.8** | **THE PROVISIONAL-TO-CUT MIGRATION RULE IS A SCHEMA FIELD, `superseded_proposals[]`, ON EVERY SLOT ROW.** A slot may carry `provisional_from` (the citable probe finding that populated it) and `superseded_proposals[]` (earlier proposals that did not survive). **On relay:** any provisional metric outside the seven **moves to the CUT-LIST with its evidence**, and the report **names which earlier proposals did not survive** — the report does not silently drop them. | Brief C10: "On relay, any provisional metric outside the seven moves to the cut list with evidence, and the report names which earlier proposals did not survive." Making it a **field** rather than a paragraph is what makes it auditable: a reviewer can ask "which slot replaced which earlier proposal?" and get an answer from the artifact. | A prose note (undiscoverable); deleting a provisional slot when the spec arrives (the reader cannot tell whether a metric was never proposed or was dropped). |
| **D2.9** | **THE CLASSIFIER IS TABLE-DRIVEN AND IT REFUSES TO CLASSIFY WITHOUT THE REQUIRED EVIDENCE.** Bucket definitions live as DATA: `{bucket → {predicate, required_evidence[], definition}}`. A classification attempt with a missing required-evidence field **does not fall through to a neighbouring bucket** — it returns `UNKNOWN` and records the missing evidence. **A–E are marked `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay`**; the ONE rule wired now is **"no receipt ⇒ UNKNOWN, never a guess."** | Brief C10 verbatim: "a TABLE-DRIVEN TEST HARNESS (definitions as data) with the ONE known rule wired — 'no receipt ⇒ UNKNOWN, never a guess' — and A–E marked 'TO FILL FROM THE REVIEW'S TESTS — reconcile on relay'; if review tests and implementation disagree on any shape, reconcile explicitly." | A hand-written `if/elif` classifier (the bucket set is then a fact of the code, not a table, and the review's tests cannot be replayed against it); a classifier that infers a bucket from partial evidence (that is a guess wearing a bucket's name). |
| **D2.10** | **D-BY-PROOF vs D-UNKNOWN ARE DISTINGUISHED, AND D-BY-PROOF IS A STRUCTURAL LIMIT — NOT A GAP TO BE CLOSED.** `D-BY-PROOF` = the USED stage is **not computable in principle** for that carrier (no usage table / no feedback hook / no per-item access log). `D-UNKNOWN` = the **receipt side** has no receipt yet (computable in principle, not yet computed). The report renders `D=0-BY-PROOF` as a **proof**, never as a measurement. | P4's D4.7 (the INPUT to this phase's harness): "POK's USED stage is structurally unrepresentable: `access_count` is query-path only, the ledger records injection, not use, and there is NO `pok_feedback` tool. For RAG / snapshot / blueprint / project metadata / critical notes / memoir: no usage table, no feedback hook, no per-item access log. ⇒ `D=0-BY-PROOF` IS A STRUCTURAL LIMIT, not a gap to be closed." The one closed case is **skills** (`skill_usage_records` — ELIGIBLE → ADMITTED → INJECTED → USED, per-skill-AT-COMPLETION, not per-turn). | One "unresolved" bucket (it implies a to-do that does not exist for D-BY-PROOF carriers — the plan implies work that is not computable); rendering `D=0` as a measurement (a proof printed as a measurement — S4). |
| **D2.11** | **"NO RECEIPT ⇒ UNKNOWN, NEVER A GUESS" IS THE HARNESS'S ONE WIRED RULE, AND IT IS ENFORCED BY TEST, NOT BY CONVENTION.** The harness's `classify(evidence) -> bucket` returns `UNKNOWN` for any carrier whose receipt evidence is absent — **including** the carriers whose USED stage is closed (skills): a missing receipt for skills is `UNKNOWN`, not `D`. | Brief C10's "the ONE known rule wired". It is the rule that makes the whole harness safe to extend: a bucket that cannot be evidenced never gets filled by inference, so the harness can grow the A–E table on relay without any risk of a fabricated classification. | A default bucket (a default IS a guess); inferring "not used" from the absence of a receipt (that is the guess the rule forbids). |
| **D2.12** | **THE SIX BUDGETS ARE SIX, AND THE REPORT SHOWS DELIVERED-VS-EXISTS WITHOUT CLAIMING A CUT-SET.** Observability class per budget: **in-band count** (POK block, POK metadata, critical notes) · **needs a code change** (blueprint scope, snapshot digest) · **dropped before admission** (skills search-result cap, blueprint matcher's `max_results=5`). **⇒ NO BUDGET CUT IS OBSERVABLE AS A STRUCTURED RECEIPT FIELD AT ANY SEAM — an in-band prose count is NOT a structured receipt field.** The skills cap is a **SEARCH-RESULT cap, not a delivery cap**: the carrier is **unbounded in bytes** once selected. | E7 (superseding rev-2 §7's `2/3/1`): 3 of 6 expose a count in-band, 3 do not, and **TWO** drops happen before admission. **The binding conclusion is unchanged** and is printed adjacently so the tally change is not read as weakening it. The skills cap is `max_inject_skills=2` (`daemon/config.py:6734`) applied inside the SEARCH (`daemon/services/skill_search_service.py:1682`, `candidates[:max_results]`); `:1691` is the LOW-MATCH window. | The brief's FOUR-budget framing; rev-2's `2/3/1` tally; describing the skills cap as a delivery budget; publishing "rows omitted by budget X" as a field. |
| **D2.13** | **THE REPORT'S HEADLINE IS THE ARBITRATION GAP, AND THE REPORT SAYS ITS OWN NUMBERS ARE AMBIGUOUS BECAUSE OF IT.** `plane_workspace_discipline` is asserted in **FOUR** carriers with **nothing** reconciling them; the project-metadata carrier is **DESIGNED to double-inject it** (it is literally in `POK_METADATA_ALLOWLIST`, `daemon/services/context_messages.py:1159-1173`, member at **`:1162`**, also in the shed order at `:1187`); and the seam **cannot detect the duplication** — `grep -c 'hashlib\|sha256' daemon/services/context_messages.py` = **0**, there is not even a content-hash comparison at the seam; the only cross-block logic is `_dedupe_turn1_skills` (`:2086`, **within**-mechanism). | Addendum §9 (binding): "this is **the consolidation map's arbitration point AND the report's headline**." The second instance (`source-01-never-read-the-checkout` duplicated into skill bodies ⇒ POK's own admission renders two assertions of the same invariant adjacently with no merge) makes it a mechanism-level gap, not a one-off. Proof of absence re-verified in the worktree: `grep -rn 'arbitrat\|precedence'` over the five context files ⇒ exactly **two unrelated hits** (one a render-order comment at `context_messages.py:963`, one fusion ranking inside ONE view at `daemon/services/pok_injection.py:501`). | A neutral title with the gap in a footnote (a reader who reads only the headline then reads every number as unambiguous); building an arbiter here (P4 D4.6b prices the refactor; it is out of v1 and would be the widest blast radius in the program). |
| **D2.14** | **THIS PHASE ADDS NO METRICS FAMILY, NO SETTINGS FLIP, NO TABLE, NO COLUMN AND NO CODE.** The census pin is `len(CATALOG_FAMILY_VERDICTS) == 29` with **13 IN + 6 PARTIAL = 19** `REGISTERED_FAMILIES` (`tests/unit/metrics/test_metrics_family_adjudication.py:487-506`); the program's single **+1** (29→30 / 19→20) belongs to **P3 alone** (P5 D5.13). The engine registers **ZERO** families — "no `ensemble_engine_*` family is registered here (F-1). P6 owns the family ceremony." (`daemon/services/engine/metrics.py:4-5`; the addendum cites `:5-6`, which starts one line below the F-1 sentence — re-verified). **The trailing clause is STALE — these are the door's words AT COMMIT TIME; the single +1 is P3's, corrected by `phase3-plan.md` T3.9/G3.10.** `job_metrics()` is **byte-shape pinned** — `assert set(block) == {"last_success_ts", "consecutive_skips"}` (`tests/unit/test_maintenance_idle_starvation.py:820`, in `test_job_metrics_exposes_one_block_per_job`; the producer is `daemon/services/maintenance.py:856-875`) ⇒ **no field may be added to it**. The report's publication, if it ever rides a family, is a **PULL** adapter (`register_pull_adapter`, `daemon/services/metrics_query/wiring/registry.py:187-189`; the `adapt_f23` shape at `daemon/services/metrics_query/wiring/w4.py:260-313`), which consults **no gate** ⇒ **the report's publication costs ZERO flips**. | P5 D5.13/D5.14 (relocated knowledge, restated as a fence). The `job_metrics()` pin's **exact line is `:820`**, not `:800-804` as circulated — the pin is inside `test_job_metrics_exposes_one_block_per_job` (`:812-823`). | A family for the report's own counters (a ceremony P3 owns; a second `+1` makes the pin ambiguous — the census pin is the only thing that tells a reader the family set is closed); adding a field to `job_metrics()` (breaks a live pin — F-2). |
| **D2.15** | **THE COVERAGE FLOOR — A CANNOT-DERIVE BRANCH, PER CARRIER, WITH THE DENOMINATOR PUBLISHED BESIDE IT.** The receipt's coverage is computed **PER CARRIER** over a window: `coverage = (rows with a non-null instance_id) ÷ (rows in that carrier's window)`, published as a **4-tuple** `(value, method, coverage, timestamp)`. **The denominator is PER CARRIER** — the ledger also holds NON-RETRIEVAL gate-chain rows, so "rows in the window" across the whole ledger is itself the S5 wrong-denominator shape. When the denominator **cannot be derived** (the carrier's rows are not separable from other ledger rows in that window), the branch is **CANNOT-DERIVE ⇒ coverage is UNKNOWN ⇒ EVERY incident in that carrier/window is UNKNOWN**. The floor is **F = 0.90**: below F, the per-incident INJECTED stage renders **`UNKNOWN-BY-COVERAGE(value, floor, method)`** — **never "not injected"** (a low-coverage window must not assert a negative). **Aggregate counts stay valid 4-tuples**; only the per-incident INJECTED verdict degrades. | **AMD-4c — a NEW decision authored here** (the commission's "coverage floor ⇒ every incident UNKNOWN" guard has **no counterpart** in the plan bodies; the plan's UNKNOWN rule is **evidence-based**, not **threshold-based**). P4's D4.14 owns the computation; P2's D2.15 owns the **rendering** of the verdict and the aggregate-vs-per-incident split. | A single global coverage number (S5 — the denominator is wrong by construction); "not injected" below the floor (asserts a negative the data cannot support); applying the floor to aggregate counts (aggregates stay valid 4-tuples). |
| **D2.16** | **ONE RECONCILIATION TABLE — one row per LABEL NAME, across every vocabulary the programme knows.** The columns are exactly: `label | in plan? | in commission? | FD family? | keep/drop/alias | canonical id | definition | example | provenance`. The table is the **authoritative statement of the closed set**; D2.2/D2.3's counts are DERIVED from it, never asserted beside it. **The commission carries S1–S6 + census FD-1..7** (13 names — `_commission-brief.md:170-173`, verified in-tree). The plan's set adds **S7** (switch-scope misread — `consolidation-map.md` §6 / D-CM-1). The five names **reason-code-collapse · wrong-subject · proxy-for-state · turn-end≠dead · render-time-silent-drop** are **FRONT-DOOR-RELAYED, NOT COMMISSION-CARRIED** — they appear in **no in-tree document**, so their `provenance` column reads *"front-door relayed (not in this tree)"*. They are **not** dropped: each is either **aliased** onto an existing canonical id or **added** as a new label row with a definition and an example (the plan's own escape path, R2.5). **THE FD FAMILY OCCUPIES ONE ROW STANDING FOR SEVEN NAMES (`FD-1..FD-7`); ITS VERDICT IS THE FAMILY'S.** Individual FD names receive their own row — definition, example, verdict — **only when a definition lands** (a routed research task). Until then the count is: **names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable.** **The FD-1..7 rows carry NO definition in any in-tree document** — they are a routed research task (AMD-11 / AMD-13(a)) and are marked **"not defined in this tree"**, so they are **NOT emittable** until defined; the emitter's closed-set assertion compares against the **DEFINED** set, not an empty half. | **AMD-11 (RECLASSIFIED from should-carry to MUST-CARRY by this amendment round)** + the reviewer's finding that the divergence runs **in BOTH directions**: the emitter REFUSES an unregistered label (`LABEL_UNREGISTERED` + a counter), so five real shapes would be **refused** while three real labels would be **absent from the reader's frame**. The prior body asserted "**20 labels**" at D2.2 and "**21 labels**" at D2.3 — **two different numbers for one set** — while the enumeration (S1–S6 + FD-1..7 + S7) is **14 rows** ⇒ **G2.3 was unsatisfiable as written**. One table with a derived count removes all three defects at once. | Asserting a count beside an enumeration (the prior body — the count and the enumeration disagreed); dropping the five relayed names (they are REAL shapes the emitter would refuse); treating the undefined FD rows as emittable (seven undefined rows in a "closed" set is itself a false-dark risk). |

---

## 4. Task decomposition

### 4.0 The two table shapes this phase FIXES (rendered verbatim, markers literal)

**The seven metric slots (D5.18/D2.7/D2.8).** Exactly seven rows, four fields each; every row
carries the literal marker; the four field names are `name · surface · computation · EXISTS|CREATE`.

| Slot | name | surface | computation | EXISTS\|CREATE | status | provisional_from | superseded_proposals[] |
|---|---|---|---|---|---|---|---|
| **1** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **2** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **3** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **4** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **5** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **6** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |
| **7** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` | — | — |

**The classifier's A–E buckets (D2.9/D2.11).** Exactly five rows; each carries its own marker; the
`predicate` and `required_evidence[]` columns are empty until the relay fills them, and an empty
predicate means **"no classification"**, never "always true".

| Bucket | predicate | required_evidence[] | definition | status |
|---|---|---|---|---|
| **A** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` |
| **B** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` |
| **C** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` |
| **D** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` |
| **E** | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `⟨TO FILL⟩` | `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay` |

**The one rule wired now, beside the empty table (D2.11):** `no receipt ⇒ UNKNOWN, never a guess` —
the harness classifies **nothing** until the buckets are filled, and returns `UNKNOWN` for every
input in the meantime.

### 4.0b THE RECONCILIATION TABLE (D2.16) — the authoritative closed set

**One row per LABEL NAME across every vocabulary the programme knows.** The columns are exactly:
`label | in plan? | in commission? | FD family? | keep/drop/alias | canonical id | definition | example | provenance`.

| label | in plan? | in commission? | FD family? | keep/drop/alias | canonical id | definition | example | provenance |
|---|---|---|---|---|---|---|---|---|
| two-ceilings / two-populations | yes | **yes** (S1) | — | **keep** | `S1` | two ceilings or two populations averaged into one number | a "carrier count" without the three-population split | commission (`_commission-brief.md:170`) |
| stale-snapshot-survives-restart | yes | **yes** (S2) | — | **keep** | `S2` | a census read from a boot-time snapshot after a registration changed | the census served from a boot snapshot | commission (`:170`) |
| headline-describes-dark-behavior | yes | **yes** (S3) | — | **keep** | `S3` | the headline describes dark behaviour as if it were live | "the metrics door is dark" (it is LIVE) | commission (`:170`) |
| structural-zero-reported-as-store-property | yes | **yes** (S4) | — | **keep** | `S4` | a structural zero reported as a property of the store | "the engine produces nothing" (it writes 3 `SKIPPED_SHADOW` rows/interval) | commission (`:170`) |
| denominator-wrong-by-construction | yes | **yes** (S5) | — | **keep** | `S5` | the denominator is wrong by construction | a closed injector count; an unqualified lane-hours figure | commission (`:170`) |
| key-queried-by-wrong-name-reads-as-absent | yes | **yes** (S6) | — | **keep** | `S6` | the key was queried by the wrong name, so it reads as absent | a prefix-dropped managed key | commission (`:170`) |
| *switch-scope misread* | **yes** (S7) | **no** | — | **keep** | `S7` | a switch whose OFF state is read as "the mechanism is off" while it gates only a FRAGMENT | `limits.metrics_enabled=false` read as "metrics are off" | **plan** — `consolidation-map.md` §6 (D-CM-1) |
| *reason-code-collapse* | **no** | **no** | — | **alias → `S3`** | `S3` | the reason code collapses several distinct causes into one, so the headline describes dark behaviour | one verdict token standing for "several causes" | **front-door relayed — NOT in this tree** |
| *wrong-subject* | **no** | **no** | — | **alias → `S4`** | `S4` | the number measured belongs to a different subject than the one reported | a per-store count rendered as a property of the mechanism | **front-door relayed — NOT in this tree** |
| *proxy-for-state* | **no** | **no** | — | **alias → `S5`** | `S5` | a proxy is reported where the state itself was never measured | an access count standing in for a use count | **front-door relayed — NOT in this tree** |
| *turn-end≠dead* | **no** | **no** | — | **alias → `S2`** | `S2` | the end of a turn is not the same fact as death, so a stale snapshot survives | "the turn ended" read as "the instance is dead" | **front-door relayed — NOT in this tree** |
| *render-time-silent-drop* | **no** | **no** | — | **alias → `S4`** | `S4` | a structural zero is dropped at render time and reported as a store property | a tier-3 render omitting a failing series ⇒ reported as absent | **front-door relayed — NOT in this tree** |
| census labels FD-1 … FD-7 | yes (7 rows) | **yes** (the FAMILY) | **yes** | **keep the family; NOT EMITTABLE until defined** | `FD-1` … `FD-7` | **NOT DEFINED IN THIS TREE** — the names are carried by the commission (`:171`) but no in-tree document defines them | *(none — a definition is required before an example can exist)* | commission, family named only; definitions = **a routed research task** (AMD-11 / AMD-13(a)) |

**⇒ THE CLOSED SET, AS COUNTED FROM THIS TABLE:**

| population | count | members |
|---|---|---|
| **Names enumerated** | **19** | 6 (S1–S6) + 1 (S7) + 5 (front-door-relayed, aliased) + 7 (FD-1..FD-7 **names**) |
| **Rows in the table** | **13** | 6 (S1–S6) + 1 (S7) + 5 (front-door-relayed, aliased) + **1** (the FD family row standing for seven names) |
| **Canonical ids the emitter may emit** | **14** | `S1`–`S7` (7) + `FD-1`…`FD-7` (7) |
| **Of those, DEFINED today** | **7** | `S1`–`S7` — **the FD half is undefined in every in-tree document** |
| **Emittable TODAY** | **7** | `S1`–`S7`. The `FD-1..FD-7` rows are **NOT emittable** until their definitions land (AMD-11 / AMD-13(a)). |

**The prior counts are superseded.** D2.2 said "**20 labels**", D2.3 said "**21 labels**", and the
enumeration (S1–S6 + FD-1..7 + S7) is **14 rows** — three mutually inconsistent numbers for one set, and
G2.3's "the emitter's set == this table == the map's declared set" was **unsatisfiable as written**. The
count now comes from **this table alone**, and the table distinguishes **rows** (19) from **canonical ids**
(14) from **defined** (7) from **emittable today** (7) — four different populations that were previously
collapsed into one number. **A set with undefined rows is not "closed" in the sense the emitter needs**;
that gap is a routed task, not a hole (§ Part D).

### 4.1 The tasks

| ID | Task | Outcome | Files / anchors |
|---|---|---|---|
| **T2.1** | **The report schema + the ordered spine.** One data module declaring the eight sections in order, the riding blocks, the per-section source, and the value shape. The spine is **data** so the renderer (P5) cannot reorder it and the gates can assert the order. | A single source of truth for the report's shape, consumable by P5's writer and by this phase's gates. | new data module (shared with P5's writer) · brief C14 · D2.1 · D5.3 · D5.10 |
| **T2.2** | **The false-dark label module + the reconciliation table.** The table rows of D2.16 (**names enumerated = 19 · rows in the table = 13**, across 4 populations), each `{id, definition, example, evidence}`; the **emitter** that looks a label up and **REFUSES** an unregistered one (raises + counts + renders `LABEL_UNREGISTERED(<text>)`); the closed-set assertion against the **DEFINED** set (7 defined ids today — the FD half is **not** emittable until its definitions land). | A closed, data-backed vocabulary with a DERIVED count; no free-text label can reach the artifact; the count cannot drift from the enumeration. | new data module · D2.2 · D2.3 · **D2.16 (the reconciliation table)** · `consolidation-map.md` §6 (D-CM-1) |
| **T2.3** | **The two mandated signals' row shapes.** STALENESS: two legs, each `{leg, label, value, method, coverage, timestamp}` with `label ∈ {LIVE, DARK}`; CAPTURE ADMISSION: five columns `attempted · admitted · refused_by_reason · ineligible · unknown`, with the ineligible bucket's vacuity named in-band. | Two row shapes the renderer emits without inventing a value; the dark leg is labelled dark. | new data module · D2.4 · D2.5 · D2.6 · `daemon/services/pok_service.py:844-847`, `:657-660`, `:151` · `daemon/repositories/pok/repository.py:936-951` |
| **T2.4** | **The seven-slot table + the cut list.** Seven rows with `name · surface · computation · EXISTS\|CREATE`, every row carrying the literal `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`; the CUT-LIST table; the `superseded_proposals[]` + `provisional_from` fields. | The metric spine's shape, ready to reconcile on relay, with nothing invented. | new data module · D5.18 · D2.7 · D2.8 |
| **T2.5** | **The classifier data table + the table-driven harness.** `{bucket → {predicate, required_evidence[], definition}}`; the A–E rows each carrying the literal `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay`; the harness that refuses to classify without the required evidence; the UNKNOWN rule wired; the D-BY-PROOF / D-UNKNOWN distinction. | A classifier that cannot be talked into a guess, and whose bucket set can be filled on relay without touching the harness body. | new data module + harness · D2.9 · D2.10 · D2.11 · P4 D4.7 (the input) · P4 G4.7 |
| **T2.6** | **The six-budget table.** budget · value · home · **observability class** · what survives · what is lost, with the two pre-admission drops named and the unchanged conclusion printed adjacently. | Delivered-vs-exists per carrier with no cut-set claimed. | new data module · D2.12 · E7 · `daemon/services/pok_injection.py:621-628` · `daemon/services/context_messages.py:1223`, `:1367`, `:1414`, `:1428`, `:1089`, `:1098`, `:269`, `:280-284`, `:2518-2519` · `daemon/services/skill_search_service.py:1682` · `daemon/services/blueprint_matcher.py:162`, `:188` |
| **T2.7** | **The posture line.** The three labelled facts + the verbatim corrected `door_state` text (D5.12) + the three-posture validity assertion. **AMD-2's THREE FACTS, LANDED:** (1) **WHERE — the engine's OWN substrate:** the engine's liveness is read through the **already-shipped** `GET /api/engine/jobs/{job_id}` (`daemon/routers/engine.py:270-329`, mounted `daemon/api.py:7334-7336` — the import + `api_router.include_router(engine_router)`) — `engine_runs` freshness + outcome; **NO dedicated liveness route** is added (a second auth surface + a second endpoint for an endpoint that already serves the runs tail — the architect's D2 option (2)); `limits.metrics_enabled` **STAYS OFF** (its flip starts a recurring PG census against `ensemble_prod` + the exposition body + F24 — global, forward-only, for zero liveness gain). (2) **WHAT — THE LIVENESS RULE:** **liveness reads INSTANCE/MISSION STATE** — the `instances` row's status and the mission's own state — **never a job row, never an idle stamp**; `last_activity_at` age is NOT liveness, and **an engine run row's recency is NOT an instance's liveness**; **`turn-end ≠ dead`** is the alias (→ `S2`, stale-snapshot-survives-restart) and the rule it names. (3) **NEVER SUBSTITUTED:** a queue-state read MAY serve as a **SKIP GUARD** (dedup — D5.5 case (i): the consumer job in a non-terminal queue state ⇒ SKIP); it is **NEVER a liveness source**; the two reads are different predicates and are never substituted for one another. The line renders `own_posture · door_state · source_per_signal` (D5.11, D5.12). | A posture line that is truthful in dormant, shadow and live, and never says "the door is dark" — and a liveness predicate that no stale stamp and no finished job row can satisfy. | new data module · D5.11 · D5.12 · `daemon/services/engine/boot.py:246-283` · `daemon/routers/metrics.py:213-218` · `daemon/routers/engine.py:270-329` · `daemon/api.py:7334-7336` · D2.16 (`turn-end≠dead` → `S2`) |
| **T2.8** | **The arbitration-headline block.** The headline text + the four carriers + the double-injection fact + the zero-content-hash proof + the ambiguity disclaimer that the report's own numbers inherit. | The report's first line names the gap and says what the gap does to its other numbers. | new data module · D2.13 · `consolidation-map.md` §1 · `daemon/services/context_messages.py:1159-1173`, `:1162`, `:1187`, `:963`, `:2086` |
| **T2.9** | **The pack.** One pack with the phase's gates — **the FULL set G2.1–G2.14 (fourteen; the list below is illustrative)**: the label-emitter refusal, the closed-set count, the `TO FILL` marker census (12), the classifier's evidence refusal, the UNKNOWN rule, the no-cut-set assertion, the secret-free fixture, the spine order, and the posture validity in three postures. **REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **this gate asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**; every pack in this programme carries the same registration clause. | Every claim in this phase falsifiable in one run, without touching P5's renderer. | `test/packs/learning_engine_report_contract_unit_test.sh` · `tests/unit/services/learning_engine/` |
| **T2.10** | **The P5 hand-off note.** A short appendix naming the ten relocated D5.x decisions, the sixteen that stay, and the two edits P5's §3 table needs (strike the ten rows, repoint the seven task rows). | The relocation is auditable and P5's edit is mechanical. | this document §11 · `phase5-plan.md` §3 |
| **T2.11** | **The coverage-floor rendering.** Render P4's per-carrier coverage as a **4-tuple** `(value, method, coverage, timestamp)` **beside** the floor it is compared against (never the floor alone — a threshold without its denominator invites S5). Below **F = 0.90**, render **`UNKNOWN-BY-COVERAGE(value, floor, method)`** for every incident in that carrier/window — **never "not injected"**. The **cannot-derive** branch (the carrier's rows are not separable) renders **UNKNOWN** for that carrier. Aggregate counts stay valid 4-tuples. | The report says "we do not know" where the data cannot support a negative, and says it with the denominator beside it. | P4 D4.14 (the computation) · P4 T4.8 · D2.5 (the `refused_by_reason` / unknown columns) · D2.15 |

---

## 5. Effort

| Task | Estimate | Basis |
|---|---|---|
| T2.1 (schema + spine) | **S–M** | eight rows + five riding blocks + the value shape; the cost is deciding what "riding" means in the schema, not the code |
| T2.2 (label module + emitter) | **M** | **names enumerated = 19 · rows in the table = 13 · 14 canonical ids (`S1`–`S7` + `FD-1..FD-7`), of which 7 (`S1`–`S7`) are DEFINED and EMITTABLE today; the FD family is NOT EMITTABLE until defined** — each defined row carrying a definition + a citable example, + a lookup emitter + the refusal path. The **writing** is the cost: each example must be a probe finding or a code fact, not an invention. |
| T2.3 (signal row shapes) | **M** | two shapes + the ineligible vacuity + the judged-writes rule; the row shape is small, the naming discipline is not |
| T2.4 (seven slots + cut list) | **S** | seven row shapes + a cut table + two fields. **Deliberately no research** (brief C10: the content has not reached this lane) |
| T2.5 (classifier table + harness) | **M–L** | the data table + the evidence-refusal machinery + the UNKNOWN rule + the D-BY-PROOF split. The harness must be generic before the buckets are known — that is the whole point of definitions-as-data, and it is a design cost, not a typing cost |
| T2.6 (budget table) | **S** | six rows with an observability class each; the research is done (E7 + the re-verified anchors) |
| T2.7 (posture line) | **S** | three labelled facts + the verbatim `door_state` text |
| T2.8 (headline block) | **S** | prose + the four carriers + the two proofs; the research is done (`consolidation-map.md` §1) |
| T2.9 (pack) | **M** | **fourteen gates — the phase's full G2.1–G2.14 set**, one of which (the secret-free fixture) needs a fake key that must never be printable — the same shape as the house's credential-leak guards |
| T2.10 (hand-off note) | **S** | a table |
| **Phase total** | **~30–50 h** | ~**2.2–3.5 developer-weeks** — **one developer instance**, the commission's constraint. The range's width is T2.5 (a generic harness written before its buckets are known) and T2.2 (the **19 names** — **13 table rows** — written to a citable-evidence standard; the prior "21 definitions" count is **SUPERSEDED**: the count is derived from D2.16's table). |

---

## 6. Fences that constrain the design

1. **NO BARE NUMBER, EVER** (D5.3). Every value is `(value, method, coverage, timestamp)` or
   `UNMEASURABLE(<reason>)`. A zero is emitted only when zero was measured.
2. **THE LABEL SET IS CLOSED** (D2.2/D2.3/**D2.16**). The emitter refuses an unregistered label. The count is
   derived from **D2.16's reconciliation table**: **names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable
   today**. Canonical ids: `S1–S6` + `S7` (7 defined) + `FD-1..FD-7` (7, **undefined in this tree** → not
   emittable until the routed research task lands).
3. **THE `TO FILL` MARKERS ARE LITERAL** (D2.7). 12 occurrences, greppable, un-paraphrasable.
4. **THE HARNESS REFUSES TO CLASSIFY WITHOUT EVIDENCE** (D2.9/D2.11). "No receipt ⇒ UNKNOWN, never a
   guess" is the only rule wired in v1 and it is enforced by test.
5. **NO BUDGET CUT-SET IS CLAIMED** (D2.12). An in-band prose count is not a receipt field.
6. **SECRET-FREE BY CONSTRUCTION** (D5.17) — asserted at the writer, not redacted at render; the
   house has two live precedents of keys reaching transcripts.
7. **THE REPORT PROPOSES; IT NEVER ACTS** (brief C14). `proposed_actions[]` is a list, not a command:
   no executable handle, no job dispatch, no daemon action from the artifact's own content.
8. **ZERO FAMILIES, ZERO FLIPS** (D2.14). The census pin moves 29→30 / 19→20 **by P3 alone**;
   `job_metrics()`'s byte shape is pinned (`:820`); the engine registers zero families (F-1).
9. **NO DAEMON ACTION, NO CODE, NO TABLE, NO COLUMN, NO FLIP.** This phase is a design phase; it
   produces DATA MODULES and a pack, not behaviour.
10. **THE REPORT IS VALID IN DORMANT, SHADOW AND LIVE** (D5.11) — it states its own posture and
    never claims a health it did not measure.
11. **THE HEADLINE IS THE ARBITRATION GAP, AND THE REPORT ADMITS ITS NUMBERS ARE AMBIGUOUS** (D2.13).

---

## 7. Dependencies

- **On P1:** the dark-switch registry (with the re-typed `limits.metrics_enabled` row), the surface
  census in its `(value, method, coverage, timestamp)` form, and the consolidation map's four
  placements — the report's sections 1, 2 and 6.
- **On P3:** M1 and the lane rollup — the report's section 4 (tokens, or `UNMEASURABLE` honestly if M1
  is judged out of v1) and the threshold publish.
- **On P4:** the POK admission receipt (the CAPTURE ADMISSION `refused_by_reason` / `ineligible`
  columns), the carrier enum, and **D4.7** (the D-BY-PROOF vs D-UNKNOWN distinction — the classifier's
  INPUT). P4's G4.7 is the classifier's acceptance partner: it asserts the D bucket is *labelled*,
  never guessed.
- **On P5:** the renderer consumes this phase's modules (T2.1–T2.8); P5 owns the attach, the writer's
  mechanics, the board landing, the consumer and the release.
- **On the brief:** C9 (the label set + the two mandated signals), C10 (the seven slots + the cut list +
  the classifier harness), C14 (the report contract), C15-as-superseded (the budgets), C12-as-corrected
  (the posture line), C16 + addendum §9 (the arbitration headline).

---

- **THE REASON-TOKEN VOCABULARY IS OWNED BY THE SNAPSHOT-SUBSTRATE LANE'S REASON-CODE ENUM — which is NOT YET COMMITTED.** `daemon/services/snapshot_reason_codes.py` **does not exist in this tree** (verified; `reason_code` returns **0 hits OUTSIDE THIS CLAIM'S OWN PASSAGES** across the thirteen learning-engine documents). ⇒ **consume the constants BY NAME once committed; until then carry the published lexemes with a documented mapping — NEVER re-derive them.**
  - **Owner:** the snapshot-substrate lane (`31e4523e`) owns the enum's **shape and the lexemes**; P4 owns the **production** of the rejection reasons; P2 owns the **rendering** of the token in the classifier's `refused_by_reason` column (D2.5).
  - **Blocking condition:** P2's classifier renders the token **as the enum member name** once the enum is committed. Until then the rendered token is the **published lexeme with a documented mapping** — never a re-derived synonym, because the CAPTURE ADMISSION signal's `refused_by_reason` must join against P4's production of the same token.
  - **Why it binds here:** a token set re-derived independently in P2 and P4 would make the report's reasons unjoinable, and an unjoinable reason column is a silent data loss — the S4 shape (a structural zero reported as a property).

## 8. Parallelism

| With | Overlap | Shared surface | Mechanism |
|---|---|---|---|
| **P1** | Full | The census + registry + map are P1's CONTENT; this phase defines the report's consumption of them | No shared file. P1 owns the content, this phase owns the spine. |
| **P3** | Full | The cost spine + the threshold key; the metrics family's +1 | No shared file. This phase's T2.4 consumes P3's numbers as PROVISIONAL slots, never as the review's spec. |
| **P4** | Partial | The classifier's INPUT (D4.7) and the receipt's `refused_by_reason` vocabulary (P4 R4.4 names the classifier's churn risk) | **P4 owns the reason tokens**; this phase owns the bucket table. The tokens are defined once (P4 T4.2) and consumed here — the reverse would make the classifier churn. |
| **P5** | Partial — **P5's §3 table needs an edit** | The ten relocated D5.x decisions | **Sequenced:** this document is canonical for the ten; P5 strikes them and cites here. **No shared file** — P5 edits its own §3/§4 rows; this phase writes its own modules. |
| **Lane `31e4523e`** | None | The metrics family names | Not this phase's surface: this phase registers **no** family (D2.14). |
| **Lane `edc5eca8`** | None | `pok_write_gate_ledger` | Not this phase's surface: this phase adds no column. |

**Parallelism verdict:** this phase is **fully parallel** with P1, P3 and P4 — it consumes their outputs
as data and owns none of their surfaces. It is **sequenced before P5's renderer** (T2.1–T2.8 must
land before P5's writer) and **sequenced after P4's D4.7** (the classifier's input).

---

## 9. Risks / mitigations

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| R2.1 | **A reader mistakes a PROVISIONAL slot for the review's spec.** The seven slots are the report's most quoted table, and a populated row reads as authoritative. | **HIGH** | Every slot carries the literal `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` (D2.7) **and** a `provisional_from` field naming the probe finding it came from (D2.8). G2.4 asserts the marker is present on **all seven** rows and that a populated row without `provisional_from` fails. |
| R2.2 | **The report becomes a SECOND SOURCE OF TRUTH** — the artifact restates values that a carrier already owns, and a reader edits the artifact instead of the carrier. | **HIGH** | Every value carries `(value, method, coverage, timestamp)` — `method` names the **read site**, so the artifact points at the owner rather than replacing it. The posture line's `source_per_signal` names the substrate per signal (D5.11). The report is a **read**, never a write; it proposes, it never acts (fence 7). |
| R2.3 | **A SECRET REACHES THE TRANSCRIPT.** The report is a transcript-shaped artifact; the house has two live precedents (critical note `8fe271db` — a live `OPENAI_API_KEY` + `SYSTEM_ENCRYPTION_KEY` in a transcript; `e33c34f5af4278a0` — an `env`-continuation leak into a pack transcript). | **HIGH** | D5.17's rule is enforced **at the writer** (names + `sha256[:12]` only), not by a render-time filter. G2.7 renders a fixture carrying a **fake** key and asserts the secret-free rule holds — and that the fake key never appears in the artifact, the log, or the pack output. The writer's assertion is the house's `retention-surface-audit-for-leaked-credentials` discipline in miniature. |
| R2.4 | **The classifier's UNKNOWN bucket becomes a dumping ground** — a carrier that "could not be classified" is parked in UNKNOWN instead of being labelled D-BY-PROOF, so the report under-reports the structural limit. | MEDIUM | D2.10 splits `D-BY-PROOF` (structural limit — not computable in principle) from `D-UNKNOWN` (the receipt side). G2.5 asserts a carrier with **no usage table** classifies as `D-BY-PROOF`, never `D-UNKNOWN` — P4's G4.7 is the acceptance partner for exactly this. |
| R2.5 | **The label vocabulary drifts** — a writer adds "S4-ish" prose because the closed set does not fit, and the reader cannot tell a new shape from a re-worded old one. | MEDIUM | D2.2's emitter REFUSES an unregistered label (`LABEL_UNREGISTERED(<text>)` + a counter). The escape hatch is **a new label row with a definition and an example**, not free text — and `S7` is the worked example of that path (D2.3). |
| R2.6 | **The label set and the map's S7 diverge** — the map declares S7, the report renders a different count, and the reader sees two vocabularies. | MEDIUM | **AMENDED (AMD-11): the divergence is resolved by ONE reconciliation table** (D2.16) whose `in plan?` / `canonical id` columns bind the map's declaration to the report's emission; G2.3 asserts the two agree **by content**, not by a count asserted twice. The prior wording ("the report renders 20") is superseded by the table's derived populations. |
| R2.7 | **The dark STALENESS leg is reported as "never verified"**, which asserts a fact about the world rather than about the switch. | MEDIUM | D2.4 fixes the label vocabulary to `{LIVE, DARK}` and forbids the merge. G2.6 renders the report with `semantic_enforcement` OFF and asserts leg 2 reads `DARK` with a reason, and that the string "never verified" appears **nowhere** in the artifact. |
| R2.8 | **The budget table grows a cut-set column** because "we know the cap, so we know what was cut" feels available — it is not: no cut-set is retained at any seam. | MEDIUM | D2.12 + G2.8: the rendered budget payload contains no field naming which rows a budget cut, and the assertion is on the **rendered artifact**, not on the module. |
| R2.9 | **The classifier harness is written to the buckets it will one day have** and must be rewritten on relay. | LOW | D2.9's definitions-as-data + the A–E placeholders exist precisely so the relay fills a TABLE, not a code path. G2.5 asserts the harness classifies with an EMPTY bucket table (every input → `UNKNOWN`) — a harness that needs its buckets to exist is not table-driven. |
| R2.10 | **A pending-relay metric silently becomes permanent** — the spec arrives, a slot matches, and the reader never learns that six other proposals were cut. | LOW | D2.8's `superseded_proposals[]` + the CUT-LIST + the rule that the report **names which earlier proposals did not survive**. G2.4 asserts every cut row carries its evidence. |

---

## 10. Acceptance gates (measurable)

| ID | Gate | Measurement |
|---|---|---|
| **G2.1** | **Every numeric field carries `(value, method, coverage, timestamp)`.** | A regex over the rendered artifact's JSON: every numeric field is the 4-tuple `{value, method, coverage, timestamp}`; **zero** bare numbers; every `method` names a read site (a non-empty string). An absent section renders `UNMEASURABLE(<reason>)` **in place** — never omitted. |
| **G2.2** | **A report rendered with the door dark is VALID.** | The report renders identically in three postures — dormant / shadow / live — and the `posture_line` block differs only in `own_posture` and `source_per_signal`. The `door_state` text matches D5.12's wording verbatim, in all three, and **never** contains "the door is dark" or "503 is unreachable". |
| **G2.3** | **THE RECONCILIATION TABLE IS COMPLETE, THE COUNT IS DERIVED FROM IT, AND ZERO free-text false-dark labels pass the emitter.** | **AMENDED (AMD-11) — the prior body was UNSATISFIABLE AS WRITTEN** (it asserted a closed set of **21** against an enumeration of **14** rows, so the cross-file equality could never hold). The gate now asserts FOUR things: **(a) THE COUNT** — the emitter's label count equals the count derived from D2.16's table, per population (names enumerated = 19 · rows in the table = 13 · 14 canonical ids · 7 defined · 7 emittable today); **(b) EVERY ROW'S `defined` FLAG IS DERIVED — NOT A COLUMN** (D2.16 fixes the columns to nine, so `defined` cannot be one of them): **an ALIAS row INHERITS its canonical target's flag**; the `FD-1..FD-7` family row is `false`; `true` ⇒ the row's **canonical id** carries a non-empty definition AND a non-empty example; `false` ⇒ the row is marked **NOT EMITTABLE** and its label appears in **NO** emitter (asserted by a label grep over the emitter source set). **Placeholder text ('NOT DEFINED IN THIS TREE', '(none — …)') NEVER satisfies it**; for a `defined=false` row, a **NON-placeholder (real)** definition or example is a **FAIL**; **the placeholder is permitted ONLY on `defined=false` rows** — so "populated" cannot be read to include the placeholder and fail the FD row on a technicality — and the `FD-1..FD-7` row is `defined=false` **today**, which is the correct signal that the routed research task has not landed (they are excluded from the EMITTABLE set until defined, and the gate asserts that exclusion rather than hiding it); **(c) THE EMITTABLE SUBSET IS EXACTLY THE SET OF CANONICAL IDS WITH `defined=true`** — the emitter's set is a subset of the table's canonical ids, and the subset is **exactly** the `defined=true` set (**the five ALIAS rows' real definitions/examples INHERIT their target's flag and add no canonical id — the arity is 7 defined / 7 emittable against 14 canonical ids, NEVER "12 defined"**); **(d) EVERY COMMISSION NAME HAS A keep/drop/alias VERDICT** — the commission's S1–S6 + FD-1..7 all appear in the table with a non-empty verdict cell, and so does each of the five front-door-relayed names. **The FD cell is a FAMILY verdict** — it covers `FD-1..FD-7` as **ONE** row standing for seven names, so it is **not** seven per-name verdicts (D2.16's preamble states the granularity once). Plus: the emitter raises on an unregistered label id, renders `LABEL_UNREGISTERED(<text>)`, and increments the counter. The cross-file check compares the table to the map's declared set **by CONTENT**, so the map and the report cannot drift. |
| **G2.4** | **The UNKNOWN rule is enforced by test.** | `classify(evidence_without_receipt) == "UNKNOWN"` for **every** carrier, including the one whose USED stage is closed (skills): a missing receipt is `UNKNOWN`, never `D`. The classifier **raises/returns UNKNOWN** rather than falling through to a neighbouring bucket when a required-evidence field is absent. The harness with an **empty** bucket table returns `UNKNOWN` for every input. |
| **G2.5** | **The classifier refuses to classify without evidence.** | For each bucket row, removing one required-evidence field makes the classification return `UNKNOWN` (and name the missing field) — never a neighbouring bucket. A carrier with **no usage table** classifies as `D-BY-PROOF`; the receipt-side absence classifies as `D-UNKNOWN`; the two are distinguishable. |
| **G2.6** | **No budget cut-set is claimed.** | The rendered budget payload contains **no** field naming which rows a budget cut, and no field carrying a cut-set. The six rows carry their observability class (`in-band count` / `needs a code change` / `dropped before admission`); two rows are marked pre-admission; the skills row is marked `SEARCH-RESULT cap — not a delivery cap`; and the phrase "no budget cut is observable as a structured receipt field at any seam" is present adjacently to the table. |
| **G2.7** | **The secret-free rule holds under a fixture carrying a fake key.** | A fixture payload containing a fake `sk-…`-shaped secret and a fake `SYSTEM_ENCRYPTION_KEY` is rendered; the artifact contains **neither** (only the name and a `sha256[:12]` prefix), the pack output contains neither, and the writer's assertion fires on a payload that would leak. |
| **G2.8** | **The seven slots, the cut list and the markers are exact.** | The metric table has exactly **7** rows with exactly 4 fields each (`name · surface · computation · EXISTS\|CREATE`); **each of the 7 rows' status cells carries the literal `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay`** (7 marked rows — the census is over MARKED ROWS, not over prose mentions of the marker); a CUT-LIST table exists; every cut row carries its evidence; every populated row carries `provisional_from`; and the strings "M1–M7" / "M1-M7" never appear as a label for the seven. |
| **G2.9** | **The classifier's A–E rows carry their own literal marker.** | The classifier data table has exactly **5** bucket rows (A–E); **each of the 5 rows' status cells carries the literal `TO FILL FROM THE REVIEW'S TESTS — reconcile on relay`** (5 marked rows); the harness treats an empty predicate as "no classification", not as "always true"; and the harness classifies **nothing** until the buckets are filled (every input ⇒ `UNKNOWN`). |
| **G2.10** | **The two mandated signals render in their exact shapes.** | STALENESS renders **two** legs with labels from `{LIVE, DARK}`; with `semantic_enforcement` OFF the gate leg reads `DARK` with a reason and the artifact contains **no** occurrence of "never verified". CAPTURE ADMISSION renders exactly the five columns `attempted · admitted · refused_by_reason · ineligible · unknown`; the ineligible bucket names the `pok_family_full` vacuity in-band; the verdict-counting rule (judged writes, not ledger rows) is asserted by a fixture whose ledger carries `RETRIEVAL` + `ASK_*` + `EXECUTION` rows alongside `ADMISSION` rows and whose computed count matches the judged-write count. |
| **G2.11** | **The arbitration headline is the report's first line, and the ambiguity is stated.** | The artifact's first rendered block is the arbitration headline; it names the **four** carriers, states that the project-metadata carrier is allowlisted (⇒ designed to double-inject), states that there is **no content-hash comparison at the seam**, and carries the ambiguity disclaimer. The artifact's own numbers carry a reference to it. |
| **G2.12** | **This phase changed no family, no flip, no table, no column.** | `len(CATALOG_FAMILY_VERDICTS) == 29`; `len(REGISTERED_FAMILIES) == 19`; `limits.metrics_enabled` reads its unoverridden default; the migrations directory count is unchanged; `git diff --stat` touches no `daemon/migrations/versions/*.sql` and no `daemon/repositories/**/models.py`; and `assert set(block) == {"last_success_ts", "consecutive_skips"}` (`tests/unit/test_maintenance_idle_starvation.py:820`) is green. |
| **G2.13** | **The relocation is complete and auditable.** | Every one of the ten relocated ids appears in **this** document — six as decision rows in §3 (**D5.3, D5.10, D5.11, D5.12, D5.17, D5.18**) and four as an explicit §11.1 mapping to their new home (**D5.19 → D2.4/D2.5**, **D5.20 → D2.10**, **D5.21 → D2.12**, **D5.22 → D2.1**); the ten and the sixteen partition P5's 26 decision ids exactly (no id is dropped and none is claimed twice); P5's §3 table no longer carries the ten as its own decisions; and the two documents agree on the sixteen that stay. |
| **G2.14** | **The coverage floor renders as UNKNOWN-BY-COVERAGE, never as a negative, and the aggregates stay valid.** | P2 renders **P4's rows VERBATIM** (no re-derivation): (i) a coverage of **0.89** renders `UNKNOWN-BY-COVERAGE(value, floor, method)` for **EVERY** incident in that carrier/window and **NEVER** "not injected"; (ii) a **cannot-derive** carrier renders **UNKNOWN** for that carrier; (iii) the aggregates in the same window **remain valid 4-tuples**; (iv) the rendered 4-tuple carries the **denominator beside the floor**. |

---

## 11. THE RELOCATION MAP (auditable)

### 11.1 RELOCATED **TO P2** — 10 decision ids (P5's §3 must strike them; this document is canonical)

| Id | Subject | New home | Why it moved |
|---|---|---|---|
| **D5.3** | every value is `(value, method, coverage, timestamp)` or `UNMEASURABLE` | **P2 D5.3** | it is the REPORT CONTRACT, not a writer mechanic — the renderer cannot honour it unless the contract states it |
| **D5.10** | the single front-door read is the artifact's JSON | **P2 D5.10** | it defines the payload CONTRACT the renderer fills |
| **D5.11** | the posture line's three labelled facts | **P2 D5.11** | a section's shape, not a writer detail |
| **D5.12** | the corrected `door_state` wording | **P2 D5.12** | the wording IS the contract; a writer detail would drift |
| **D5.17** | the report is secret-free | **P2 D5.17** | a property of the CONTRACT and its writer; P5 keeps only "the writer asserts it" |
| **D5.18** | the seven slots as a table shape, all `TO FILL` | **P2 D5.18** | the metric spine's STRUCTURE — C10, with the classifier, is this phase's charter |
| **D5.19** | the two mandated signals' two-leg / denominator+ineligible forms | **P2 D2.4/D2.5** | the signals' concrete FORM; P5 renders the rows it is handed |
| **D5.20** | `D-BY-PROOF` vs `D-UNKNOWN` labelling | **P2 D2.10** | the classifier's vocabulary; P4 D4.7 is the input, this phase owns the distinction |
| **D5.21** | the six budgets, split 3/3/2 | **P2 D2.12** | a section's shape + its observability classes |
| **D5.22** | the carrier enum `9 / 15 / ~16+ (OPEN)` as a RENDERED shape | **P2 D2.1** (riding block) | the enum's **content** is P4's (T4.5); the report's **rendering** of it is the contract's |

### 11.2 STAYS IN P5 — 16 decision ids (unchanged; P5 remains their owner)

`D5.1` (the artifact is a daemon-written file) · `D5.2` (no passcode minting) · `D5.4` (PENDING board
items, one per group) · `D5.4a` (two `JobSpec`s) · `D5.5` (the consumer's four-case gate) · `D5.6`
(the consumer-wait problem) · `D5.7` (the gate also skips on a RUNNING consumer) · `D5.8` (the
disposition ledger is a JOIN) · `D5.9` (the named fallback + its trigger) · `D5.13` (zero families,
zero flips) · `D5.14` (the publish path is PULL) · `D5.15` (the kill-switch rider, priced) · `D5.16`
(the kill-switch-key semantics) · `D5.23` (the threshold publish shape) · `D5.24` (the report path is
never-raises) · `D5.25` (the artifact retention).

### 11.3 P5 EDITS REQUIRED BY THIS RELOCATION

1. **P5 §3 (Decisions):** strike the ten relocated rows; their ids stay resolvable here.
2. **P5 §4 (Task decomposition):** re-point `T5.8` (seven slots + cut list), `T5.9` (two signals +
   labels), `T5.10` (budgets + carrier table + D-BY-PROOF) at this phase's modules — they become
   **renders**, not constructions; `T5.7` (posture line) renders P2's posture module.
3. **P5 §2 (Scope):** the "report contract / labels / seven slots / classifier" bullets become
   "renders P2's data modules".
4. **P5 §10 (Gates):** `G5.11` (seven slots + cut list) and `G5.4` (no bare numbers) become
   cross-references to this phase's `G2.8` / `G2.1`; the SECRET-FREE gate is `G2.7` here and P5 keeps
   only the writer-side assertion.

### 11.4 WHAT P2 DOES **NOT** TAKE FROM P5

The **engine attach** (the two `JobSpec`s, the boot registration pass, the kill-switch rider's
implementation, the late-bound dependency getters). P5 owns it (D5.4a/D5.5/D5.15/D5.16). This phase's
fences and gates touch the attach **only** through `D2.14`'s census-pin assertion (`29` / `19`, and
`job_metrics()`'s byte shape) — it never writes to the engine substrate.

---

**Inherited decisions this phase does NOT re-open** (closed elsewhere; cited so a reviewer can see the
boundary): C1 attach-don't-build-a-scheduler · C2 ships dormant · C3 kill-switch rider · C4 the
three-role consumer + single-flight lease · C5 batch atomicity (group unit, FIFO under the caps, one
board item per GROUP) · C6 disposition ledger = a JOIN over board items by batch tag · C7 receipt-as-a-
join · C8 registry census = direct table read, NEVER `task_schedule_list` · C11 the cost spine · C13 the
threshold key · C16 the consolidation map's placements.
