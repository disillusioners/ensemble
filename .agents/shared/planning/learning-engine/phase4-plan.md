# Phase 4 — RECEIPT & ATTRIBUTION SPINE: the instance_id join, the per-mechanism receipts, the D bucket, and the engine's own receipt substrate

**Amendments:** `architecture-recommendation.md` AMD-n applies to this phase; where this body and an amendment disagree, the amendment wins.
**Depends on:** **nothing** — a ROOT. **FEEDS IN (declared shapes P4 builds against; NOT edges):** P1 (the carrier census — the population the receipt must cover, and the false-dark shapes the receipt must not reproduce) · P2 (the CAPTURE ADMISSION signal's row shape, the D-BY-PROOF vs D-UNKNOWN labelling — P4's D4.7 is its INPUT — and the carrier-enum rendering) · P5 (**the `engine_runs` substrate this phase extends** and the `JobSpec` that carries the receipt read — the attach is P5's OWN deliverable; `daemon/services/engine/` is wired at boot and DORMANT in live, so the substrate EXISTS in the tree and P4 does not depend on P5 to start).
**Feeds:** P2 (the report contract: the CAPTURE ADMISSION signal, the D-BY-PROOF/D-UNKNOWN labelling,
the carrier-enum rendering) · P5 (the consumer + the report writer: the receipt read and the D bucket).

**Authority.** Same as `phase3-plan.md`: the commission brief as amended by the **REVISION 2
addendum** and corrected by the **REVISION 3 errata** (itself amended), and as amended by
**`architecture-recommendation.md` (AMD-1..AMD-14)** — read order brief → revision-2 → revision-3 →
architecture, later file wins. Revision-2/3 are AUTHORITATIVE over the brief's C7, C11, C12, C15 and the
review substance they restated. Probe findings are cited as "probe finding, relayed"; code claims carry `file:line` and were
**re-verified in the worktree** at base `4bf02c122a901333321b704fd7abe1b8ebcfac0b`. No Emperor words
are quoted here.

**Phase-numbering note.** As in `phase3-plan.md`: the commission names P1..P5 without allocating them.
This document states its scope exhaustively so it can be reconciled against `plan-overview.md`.

---

## 1. Objective

1. **Make the receipt join EXIST.** No row carries both an instance and a slug today; the join key
   shape `(instance_id, slug, injected_at)` is unanswerable. This phase adds **one additive
   `instance_id TEXT`** to `pok_write_gate_ledger` and threads it at the **two** seams that already
   hold it.
2. **Choose and PRICE the route for capturing EXCLUSIONS.** There is **no generic decision point**:
   every excluded set is discarded inside its own builder before control returns.
3. **State the USED stage honestly.** It is closed for exactly ONE mechanism; for the rest it is
   **not computable in principle** ⇒ `D=0-BY-PROOF` is a **structural limit**, not a gap to be closed.
4. **Give the engine's own receipt substrate an `instance_id`** — and NOT drop it at the ledger
   boundary (the tool-usage tap pattern).
5. **Coordinate the two cross-lane collisions** before anything lands.

---

## 2. Scope

**In.**
- The `pok_write_gate_ledger.instance_id` column: model field + recorder parameter + the two call
  sites + **its own migration file** + the PG mirror.
- The POK admission receipt: the rejected-slug set that the CAPTURE ADMISSION signal needs.
- The carrier-enum reconciliation (**15** repo-wide `CONTEXT_KIND_*` constants, one named dead
  constant, the injector count still OPEN) and the reused in-band budget counts (critical notes,
  project metadata).
- `engine_runs.instance_id` — a new column on the engine's own append-only substrate + its migration
  file + the PG mirror.
- The arbitration gap: NAMED, with its proof-of-absence.
- The coordination subsection (both lanes, the shared surfaces, who contacts whom, fixed vs negotiable).

**Out.**
- Building an arbitration/arbiter — P4 NAMES the gap; the consolidation map + P5's headline own it.
- The report artifact, the board items, the consumer, the disposition-ledger join — P5 / the brief's
  C4–C6.
- The cost spine — P3.
- `checkpoint_blobs.thread_id` as a receipt — **FORBIDDEN** (D4.12; recorded as rejected).
- The query leg's instance attribution — named as a follow-on (D4.5), not silently dropped.
- Capturing the excluded set for blueprint / RAG / snapshot in v1 — named, priced, deferred (D4.6).

---

## 3. Decisions

| ID | Decision | Rationale (anchor) | Rejected |
|---|---|---|---|
| D4.1 | **The receipt join target is `pok_write_gate_ledger` + one additive `instance_id TEXT` (NULLABLE).** It is threaded at the **two `make_retrieval_recorder(...)` call sites** — `daemon/services/pok_context.py:207` and `daemon/services/pok_ari_seam.py:188` (verified). **BOTH SEAMS ALREADY HOLD `instance_id`** — `daemon/services/pok_context.py:118` (the `_maybe_pok_context_message` parameter) and `daemon/services/pok_ari_seam.py:107` (`current_instance_id`) (verified). The change is: one model field, one `instance_id` parameter on `make_retrieval_recorder` (`daemon/services/pok_injection.py:645-652`, verified — it has NO instance parameter today), and the parameter forwarded into the ledger row. | Addendum §4: the ALTER target is CONFIRMED and QUANTIFIED. The code proof is the same fact the probe found: `make_retrieval_recorder`'s signature has no instance parameter and `admit_view` (`daemon/services/pok_injection.py:318-329`) has no instance/turn/task parameter — **that is exactly why the join is absent**. The ledger class (`daemon/repositories/pok/models.py:443` — `__tablename__` at `:485`, **24 columns** in total) already carries `entry_id` (`:559`), `candidate_slug` (`:563`), `source` (`:594`), `target_slug` (`:616`) and `agent_id` (`:640`) — and **no `instance_id`**. | A NEW receipt table (the brief's C6/C7 discipline is JOIN, not table — a second table would need its own migration file AND its own grain AND its own join); the `instances.metadata` JSONB route (D4.2). |
| D4.2 | **The named no-migration alternative — `instances.metadata.pok_injection_receipt` JSONB — is REJECTED for v1**, because it is not actually cheaper: (a) it **requires the seam to hand the slug list back**, and the slug list is assembled inside `admit_view` and discarded at the block boundary — so it is a seam-signature change, not a flag write; (b) it puts an unbounded JSONB array on a per-instance metadata row that every turn touches (a read-modify-write hazard); (c) it **duplicates** the ledger instead of joining it — the opposite of the "join, not a table" discipline the house holds elsewhere; (d) it cannot answer a relational per-slug join. **What evidence would flip it:** lane `edc5eca8`'s readiness audit concluding the ledger is at a size/retention ceiling a new column would breach; or a house ruling that `pok_write_gate_ledger` may not gain columns; or a measured material latency cost from the ALTER — which does not exist, because the ALTER adds **no commits** (D4.1 cost line). | Addendum §4 names the option ("A `pok_injection_receipt` JSONB key on `instances.metadata` at the consumer (`daemon/services/instance_messaging.py:5423` region — verified: `set_metadata(instance_id, POK_INJECTION_FLAG, True)`) — requires the seam to hand the slug list back"). The consumer's own flag write is at `daemon/services/instance_messaging.py:5415-5432` (verified). | The JSONB route (above); the "carry both candidates as equals" framing the addendum overturned — **the ALTER is the decision; the JSONB route is the named fallback with its own price.** |
| D4.3 | **The row GRAIN stays the existing per-slug grain** (one ledger row per admitted entry). The per-event alternative (one row per injection event carrying a slug array — **~350 rows/day**, probe finding, relayed) is REJECTED for v1: it would put two grains in one table, need a new array column, and force the array→slug expansion at read time. **What evidence would flip it:** the per-row write cost of the injection leg measured as a material share of the seam's latency — `append_ledger` is **one INSERT + one COMMIT per row** (`daemon/repositories/pok/repository.py:681-686`, verified) and the measured density is **avg 8.12 slugs/event** (probe finding, relayed) ⇒ ~8 commits per injection event. If that is material, the right answer is a **SECOND table with an event grain** (never a mixed-grain table) and a join key of `(instance_id, event_id, slug)`. | Addendum §4's cost line; the measured 8.12 slugs/event; the ledger's existing per-row writer. | The per-event row shape in the same table (mixed grain); chunking the commit (the ledger's atomicity posture is one row, one commit). |
| D4.4 | **The cost of the ALTER is ZERO new rows and ZERO new commits** — the per-slug retrieval rows are **already being written today**. | **Verified in the worktree**: `make_retrieval_recorder`'s inner `_record` loop appends one `POKWriteGateLedger` row **per admitted entry** with `phase="RETRIEVAL"`, `entry_id`, `candidate_slug`, `source`, `agent_id` (`daemon/services/pok_injection.py:690-706` — verified). **⇒ This DIVERGES from the addendum's cost line** ("~2,844 rows/day (per-slug, doubling the injection leg)"): the per-slug leg is NOT doubled by the ALTER — it already runs at that volume. The ALTER is a **pure additive column on rows that already exist**. | The addendum's "doubling" reading (it treats the per-slug rows as new); a new receipt row written in parallel (that would double the leg for real). |
| D4.5 | **The QUERY leg stays instance-less in v1, and that is NAMED, not silently dropped.** `POKService._record_query_retrievals` receives `project_id` + `agent_id` only (`daemon/services/pok_service.py:1195-1230`, verified) ⇒ `source="query"` rows carry no instance ⇒ the report's C/D split for the QUERY leg is **UNKNOWN-BY-STRUCTURE**. The follow-on (the POK tool surface must pass the instance id) is named here so the report can state it. | The read-side sibling (`source="query"`, one row per returned row) is wired by a DIFFERENT call chain from the injection recorder (same docstring, `daemon/services/pok_injection.py:676-682`). Threading it is a separate change on a separate surface. | Silently attributing query rows to the agent (an agent is not an instance — the agent-level attribution is a coarser key and would be a guess). |
| D4.6 | **THE EXCLUSIONS ROUTE: ROUTE A — N per-mechanism receipts — is CHOSEN for v1, scoped to the carriers where the excluded set is cheap to surface. ROUTE B — a Receipt accumulator threaded through each builder's admission call — is REJECTED for v1.** | Addendum §5: the generic OUTPUT shape is uniform but **THE GENERIC DECISION POINT DOES NOT EXIST**; by the time control returns, every excluded set has been discarded inside its builder — POK discards per-unit cost on rejection (`daemon/services/pok_injection.py:410-414` region), blueprint's `ScopeOutcome.detail` is computed then discarded (`daemon/services/context_messages.py:2518-2519` returns `outcome.text` only), RAG's `MatchedFile` scores are dropped (`:2959` region); the one generic observation surface (`_make_context_message`, `daemon/services/context_block.py:37-43`) records only what was **INCLUDED**. | Addendum §5's binding consequence: "The plan MUST state which route it takes and PRICE it." |
| D4.6a | **Route A's price, per carrier (v1 = IN; v1 = OUT):** **POK — IN** (M: `admit_view` must return the rejected slugs + reasons; this is the source of the CAPTURE ADMISSION signal's ineligible bucket, and `pok_family_full` cannot fire for 332 no-family-key rows — C9). **Critical notes — IN** (S: the dropped COUNT is already in-band — `(N additional notes not shown — use project_cn_list …)`, `daemon/services/context_messages.py:~953-1011`, the live hints at `:1089`/`:1098`). **Project metadata — IN** (S: `_omitted_metadata_keys` already exists — the tail key at `daemon/services/context_messages.py:1223`, written in the shed loop). **Blueprint — OUT** (M: `ScopeOutcome.detail` — `retained_trimmable_paragraphs`, `area_paragraphs`, `scoped_chars`, the fired rule — is computed then discarded at `daemon/services/context_messages.py:2518-2519`; `ScopeOutcome` is `daemon/services/_blueprint_scope.py:152-171`, and the matcher's `max_results=5` at `daemon/services/blueprint_matcher.py:162`/`:188` drops a SECOND set before admission; surfacing the detail buys no mandated signal). **RAG — OUT** (M: `MatchedFile` scores are dropped). **Snapshot digest — OUT** (M/L: the truncation is a prose hint line with **no flag/count/offset** — it names the CEILING, not a dropped count (`daemon/services/context_messages.py:280-284`); the ceiling is `SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS = 25_000` at `:269`). | The addendum's per-budget observability classes, **with the split corrected by REVISION 3 (E7): 3 / 3 / 2** — THREE of the six expose a count in-band (the POK block's omitted count at `daemon/services/pok_injection.py:621-626`, the POK metadata tail, the critical-notes count), THREE do not (skills, blueprint scope, snapshot digest), and **TWO drops happen BEFORE admission** (the skills slice at `daemon/services/skill_search_service.py:1682` AND the blueprint matcher's `max_results=5`). An in-band prose count is still NOT a structured receipt field, so the binding conclusion is unchanged. The mandated signals (CAPTURE ADMISSION, STALENESS) need the POK rejection set and the `last_verified` coverage leg — not the three OUT carriers. | Capturing all six in v1 (three extra seams for no mandated signal); capturing NONE (the CAPTURE ADMISSION signal would be asserted, not measured). |
| D4.6b | **Route B (the accumulator refactor) is REJECTED for v1** and named as the v2 upgrade. Its price: a shared accumulator threaded through `admit_view`, the blueprint scope, the RAG matcher, the critical-notes assembler, the metadata assembler and the snapshot digester — i.e. **signature changes on shared admission functions other lanes also call** (the ari seam, the POK tools, the read paths) ⇒ the widest blast radius in the program, a per-turn allocation on hot paths, and **no measurement value until the receipt substrate itself exists** (the accumulator would have nowhere to write). | Addendum §5: "capturing exclusions requires N per-mechanism receipts **OR** threading a Receipt accumulator through each builder's admission call — **a REFACTOR, not a hook**." | Route B in v1 (a refactor bought before the substrate that would consume it). |
| D4.7 | **The USED stage is closed for exactly ONE mechanism — SKILLS — and for the rest it is NOT COMPUTABLE IN PRINCIPLE.** `skill_usage_records` carries `skill_id`, `instance_id`, `selected`, `applied`, `task_succeeded`, `feedback_applied`, `feedback_usefulness`, `feedback_improvement` ⇒ **ELIGIBLE → ADMITTED → INJECTED → USED** is closed (caveat: **per-skill-AT-COMPLETION, not per-turn**). **POK's USED stage is structurally unrepresentable**: `access_count` is **query-path only**, the ledger records **injection, not use**, and there is **NO `pok_feedback` tool**. For RAG / snapshot / blueprint / project metadata / critical notes / memoir: **no usage table, no feedback hook, no per-item access log.** ⇒ **`D=0-BY-PROOF` IS A STRUCTURAL LIMIT, not a gap to be closed** — and that is exactly why the handed-over baseline reads D=0-BY-PROOF. | Addendum §8 (binding): the earlier "C/D split" framing where it implied D was merely "unresolved" is OVERTURNED — "it is not-computable-in-principle for most carriers". | Publishing D as "unresolved" (the wrong word — it implies a to-do); reporting D=0 as a measurement (it is a proof, and it must be labelled as one). |
| D4.8 | **The carrier enum source is the `CONTEXT_KIND_*` vocabulary — 15 constants REPO-WIDE** (REVISION 3 E6): **13** in `daemon/services/context_messages.py:131-246` (verified: `project`, `shared_context`, `auto_load_skills`, `skills`, `task_context`, `blueprint`, `project_scope_guide`, `shared_meta_kv`, `symptom_repair`, `child_report_check`, `snapshot_digest`, `memoir`, `memoir_refresh`) **PLUS TWO defined outside that file** — `daemon/services/joined_room_context.py:66 CONTEXT_KIND_JOINED_ROOM` and `daemon/services/pok_context.py:53 CONTEXT_KIND_POK` ⇒ **15** (verified by a repo-wide grep of the definitions). The **DEAD constant is NAMED: `CONTEXT_KIND_CHILD_REPORT_CHECK`** (`:205`): the kind was **REMOVED 2026-09-18 (D-CTD-7)** — the producer mint site in `daemon/services/child_reports.py` was deleted; the CONSTANT IS KEPT so the resolver-side `_is_child_report_check_note` detector still recognises note-shaped messages that older agents may have preserved through compaction (`daemon/services/context_block.py:134-143` — verified). **The phase reconciles 9 / 15 / ~16+ EXPLICITLY**: **9 is the review's SPEC number, not a code-derived count**; **15** is the repo-wide constant vocabulary; **~16+ is the injector count and it is STILL OPEN** — the probe missed EIGHT `[SYSTEM CONTEXT:` sites (`daemon/compaction.py:1154` "Compacted Context", `daemon/compaction.py:2054` "Compaction Notice", `daemon/graph.py:5191` "Completion Check Nudge", `daemon/graph.py:5265` and `:5277` "Final Report Reminder", `daemon/services/room_nudge.py:373` "Team Room Nudge", `daemon/services/context_messages.py:277` the snapshot-digest wrapper, `daemon/services/context_messages.py:1837` the inline auto-load wrapper — all verified). ⇒ the plan presents the injector census as **OPEN**, not closed. | Addendum §6 (binding): "use the `CONTEXT_KIND_*` vocabulary as the enum source and **name the dead constant**" — **REVISION 3 E6 corrects the count from 13 to 15 repo-wide and keeps the injector count open.** | The review's "NINE carriers" as a code-derived count (the consolidation map must say so explicitly); presenting the injector census as closed after eight sites were missed. |
| D4.9 | **The engine's receipt substrate is `engine_runs` + a NEW `instance_id` column.** The table today has **13 columns** — `id`, `job_id`, `service_tag`, `started_at`, `finished_at`, `outcome`, `skip_reason`, `duration_seconds`, `attempt`, `error_class`, `error_digest`, `boot_id`, `host_pid` (`daemon/repositories/engine/models.py:339-424` — the class's last field closes at **`:424`** (the class extent runs to `:426`); `:427+` is `__all__` — re-derived) — APPEND-ONLY, restart-safe, and **NOT behind `limits.metrics_enabled`**. The writer is `daemon/services/engine/state.py:141` (verified). Adding `instance_id` makes 14. | Addendum §10: "The engine's own receipt substrate is `engine_runs` … **plus an `instance_id` column** to add." The engine's own substrate is the C12 substance that survives the correction unchanged ("Keep the C12 *substance* (the engine's own substrate) — it survives this correction unchanged"). | A separate engine-receipt table (a second substrate for the same rows). |
| D4.10 | **The engine does NOT drop `instance_id` at its own ledger boundary** — and the plan says so EXPLICITLY, naming the pattern it refuses. | Addendum §10: "⛔ the tool-usage tap **RESOLVES `instance_id` per batch** and then **DELETES it at the ledger boundary** — a deliberate drop." **REVISION 3 E5 refines the mechanism**: the DROP is a **SIGNATURE-LEVEL ABSENCE, not a `del` of a resolved value** — the sink's frozen signature carries **no `instance_id` parameter** (`daemon/services/tool_usage_observation.py:255-262`; the `del` at `:270` discards the OTHER unused fields, and the key tuple at `:271` is `(day, project_id, tool_name, agent_id)` — no instance), while the resolve block is `:459-466` (the instance comes from the LangGraph `configurable.thread_id`) + `:476-481`. The engine's writer must carry the instance through to the row. | Repeating the tool-usage pattern (it is exactly the failure the receipt exists to detect). |
| D4.11 | **The arbitration gap is NAMED as the report's headline — `plane_workspace_discipline` lives in FOUR carriers with NOTHING reconciling them:** (1) the **POK store**; (2) the **project-metadata carrier** — because it is literally in `POK_METADATA_ALLOWLIST` (`daemon/services/context_messages.py:1159-1173`; `plane_workspace_discipline` is a member at `:1162`, and also appears in the shed order at `:1187` — verified) ⇒ **DESIGNED TO BE INJECTED TWICE IN THE SAME TURN**; (3) the **critical notes** (cn `5c1d9535`); (4) the **dispatch system context**. **Proof of absence (verified):** `grep 'arbitrat\|precedence'` over the five context files ⇒ exactly TWO unrelated hits (one is a comment at `daemon/services/context_messages.py:963`); **`grep -c 'hashlib\|sha256' daemon/services/context_messages.py` = 0** ⇒ **there is NOT EVEN CONTENT-HASH COMPARISON AT THE SEAM to detect duplication**; the only cross-block logic is `_dedupe_turn1_skills` — **within**-mechanism. **Second instance:** `source-01-never-read-the-checkout` is duplicated into skill bodies ⇒ POK's own admission renders two assertions of the same invariant adjacently with no merge. | Addendum §9 (binding): "this is **the consolidation map's arbitration point AND the report's headline**." | Building the arbiter here (P4 names it; the consolidation map places it); treating the duplication as a POK-only defect (it is a cross-carrier one). |
| D4.12 | **`checkpoint_blobs.thread_id` is FORBIDDEN as the durable receipt — recorded here as REJECTED, with its evidence.** It **is** `instance_id` by construction and recovers an exact slug set for **956 instances (avg 7.51)** — but it is **a PARSE, not a key**, with **35.3% coverage**, and its **tightest reclamation bound is 24 h, not 168 h** (**3,919 blobs today vs 38,406 on 2026-11-23**) ⇒ a receipt that disappears with the checkpoint. ⛔ **The MECHANISM is three routes, not a 168 h blob TTL** (REVISION 3 E2): **Op B** — `CHECKPOINT_TTL_HOURS = 168` (`daemon/constants.py:170`) drives `daemon/services/maintenance.py:2498-2509` over the **CHECKPOINTS** rows (`updated_at`); blobs go when their checkpoint does. **Op B2 — the TERMINAL-THREAD REAP, default 24 h — THE TIGHTEST BOUND**: `_reap_terminal_threads` (`daemon/services/maintenance.py:2577-2645`, dispatched `:2213-2219`) reaps TERMINAL instances older than `now − ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS` (**`DEFAULT_TERMINAL_REAP_HOURS = 24`**, `:403`; "7x tighter than the 168h TTL"; batch `DEFAULT_TERMINAL_REAP_BATCH = 50`, `:406`) via `adelete_thread`, which deletes **checkpoints + checkpoint_writes + checkpoint_blobs in ONE transaction** (`:2610-2611`). **Op E** — the reference-aware **anti-join prune** (`daemon/services/maintenance.py:2986` "Phase 1 C3"; `daemon/checkpoint_adapter.py:1031+`; `daemon/constants.py:523-569 CHECKPOINT_BLOB_PRUNE_*`) plus the **UN_GATED backstop job** `checkpoint_backstop_prune` (`:328` `IdlePolicy.UN_GATED`, `run_backstop_prune` `:3039`). | Addendum §4: "Any plan that proposes it as the durable receipt is wrong on the evidence." ⛔ **REVISION 3 E2 corrects the attribution in both directions** — there is NO 168 h TTL ON BLOBS, and there IS a tighter route; the observed collapse (38,406 → 3,919) is real, the mechanism attribution was wrong. **A 24-hour receipt is worthless as a durable join key**, so the CONCLUSION is unchanged and now STRONGER. (Cross-reference: the 24 h reap is itself an **existing self-audit surface with a real reader** — the class the consolidation map must place, not hide.) | The thread_id route. |
| D4.13 | **The two cross-lane collisions are coordinated BEFORE anything lands** — §8.1. | Addendum §10 (binding): "the plan carries a **coordination section** naming (a) and (b), states the shared-surface risks, and proposes the coordination mechanism (who contacts which lane, and what is fixed vs negotiable)." | Landing the ALTER and the family registration without coordination (two lanes writing the same table/registry). |
| D4.14 | **THE COVERAGE FLOOR — COMPUTED PER CARRIER, WITH A CANNOT-DERIVE BRANCH.** `coverage = (rows with a non-null instance_id) ÷ (rows in THAT CARRIER's window)`, published as a **4-tuple** `(value, method, coverage, timestamp)`. **THE DENOMINATOR IS PER CARRIER**: the ledger also holds **non-RETRIEVAL gate-chain rows** (`phase` ∈ {ADMISSION, RETRIEVAL, EXECUTION, ASK_*} — `daemon/repositories/pok/models.py:489-497`), so "rows in the window" across the whole ledger is itself the **S5 wrong-denominator shape**. **CANNOT-DERIVE BRANCH:** when a carrier's rows are **not separable** from other ledger rows in that window, coverage is **UNKNOWN** ⇒ **every incident in that carrier/window is UNKNOWN** (never a negative). **F = 0.90**: below the floor the per-incident INJECTED stage renders **`UNKNOWN-BY-COVERAGE(value, floor, method)`** — **never "not injected"**. **Aggregate counts stay valid 4-tuples**; only the per-incident INJECTED verdict degrades. | **AMD-4c — a NEW decision authored here** (the commission's "coverage floor ⇒ every incident UNKNOWN" guard had **no counterpart** in the plan bodies: the plan's UNKNOWN rule was **evidence-based**, not **threshold-based**). **P4 owns the COMPUTATION (this row); P2's D2.15 owns the RENDERING** of the verdict and the aggregate-vs-per-incident split. The floor is a threshold, and thresholds invite the wrong-denominator shape — which is why the denominator is per carrier and is published beside the floor. | A single global coverage number (S5); "not injected" below the floor (asserts a negative the data cannot support); applying the floor to aggregate counts (aggregates stay valid 4-tuples); a coverage floor with no cannot-derive branch (an unseparated carrier would silently read as 0% coverage, not UNKNOWN). |

---

## 4. Task decomposition

| ID | Task | Outcome | Files / anchors |
|---|---|---|---|
| T4.1 | **The ALTER: ONE nullable TEXT column PLUS ONE INDEX ON `instance_id`.** `ALTER pok_write_gate_ledger ADD instance_id TEXT NULL` + **one index covering `instance_id`** (`CREATE INDEX ... ON pok_write_gate_ledger (instance_id)` — non-unique, no partial predicate), plus the model field, the recorder parameter, the two seam call sites (`daemon/services/pok_context.py:207`, `daemon/services/pok_ari_seam.py:188` — both seams already hold the instance at `:118` / `:107`), the **PG mirror leg** (`daemon/manager.py::_ensure_postgres_columns`; precedent `20261107_110003`), and the migration file (blueprint rule: every new column follows the migration-file discipline; the `.sql` runner is SQLite-only). **NO new rows and NO new commits** (D4.4). **THE INDEX BUILD IS BOUNDED AGAINST THE 120 s BOOT SLO:** the index lands via `_ensure_postgres_columns` at BOOT (the PG mirror leg), inside the boot sequence — **`CREATE INDEX CONCURRENTLY` is NOT usable there** (it cannot run inside a transaction, and the mirror leg is a boot-sequence DDL pass), so the plain `CREATE INDEX … ON pok_write_gate_ledger (instance_id)` is the only option and its cost must stay bounded: the ledger's one-row-per-event grain over this programme's write volume keeps the table small — **the gate asserts < 1 s at 10^4 rows on the fixture**; a build exceeding the bound is RED. | The join becomes answerable **without a growing scan**. | `daemon/repositories/pok/models.py:544-647` · `daemon/services/pok_injection.py:645-652` · `daemon/services/pok_context.py:207` · `daemon/services/pok_ari_seam.py:188` · `daemon/manager.py:9153` (the PG mirror) · migration `daemon/migrations/versions/` |
| T4.2 | **The POK admission receipt.** `admit_view` returns the rejected slugs (+ the reason token) alongside the admitted set; the seam writes them into the receipt row. | The CAPTURE ADMISSION signal's ineligible bucket becomes MEASURED (reachability denominator + the ineligible bucket) instead of asserted. | `daemon/services/pok_injection.py:318-329` (signature), `:410-414` (the discarded per-unit costs) |
| T4.3 | **The reused in-band counts.** Read (not build) the critical-notes dropped COUNT and the metadata `_omitted_metadata_keys`; carry them into the receipt/report as counts-with-caveat. | Two of the six budgets become observable at zero build cost. | `daemon/services/context_messages.py:868` (critical-notes cap), `:1222` + `:1423` (metadata cap + shed loop) |
| T4.4 | **`engine_runs.instance_id`.** Model field (`daemon/repositories/engine/models.py:339-424`), the writer (`daemon/services/engine/state.py:141`), the migration file, the PG mirror. **The instance is carried to the row, not dropped** (D4.10). | The engine's own receipt substrate gains instance attribution — the pattern the tool-usage tap refuses. | `daemon/repositories/engine/models.py` · `daemon/services/engine/state.py:141` · `daemon/manager.py:9153` |
| T4.5 | **The carrier-enum table.** A data module: the **15** repo-wide `CONTEXT_KIND_*` constants (13 in `daemon/services/context_messages.py:131-246` + `daemon/services/joined_room_context.py:66` + `daemon/services/pok_context.py:53`), the named dead constant with its removal note (`daemon/services/context_block.py:134-143`), the **9 / 15 / ~16+** reconciliation with the injector count marked **OPEN** (eight `[SYSTEM CONTEXT:` sites were missed by the first census — D4.8), and the per-carrier receipt availability (IN / OUT per D4.6a). | One honest carrier census for the report to render. | new data module (shared with P1's census and P5's report) |
| T4.6 | **The arbitration gap write-up.** The four carriers, the two independent injections, the proof-of-absence greps, the second instance (`source-01-never-read-the-checkout`). | The consolidation map's arbitration point is named with evidence, and the report has its headline. | feeds `consolidation-map.md` + P5's report |
| T4.7 | **The coordination record.** §8.1 executed: contact lane `31e4523e` (family names), contact lane `edc5eca8` (the shared ledger), record the answers in the plan. | The two collisions are resolved before T4.1 and P3's T3.5 land. | this document (§8.1) |
| T4.8 | **The coverage computation (per carrier, with the cannot-derive branch).** Per carrier per window: the numerator is the count of rows with a non-null `instance_id`; the denominator is the count of **that carrier's** rows in the window — **never** the whole ledger's row count (it also holds non-RETRIEVAL gate-chain rows). Publish the 4-tuple. When the carrier's rows are **not separable** in that window ⇒ emit the **CANNOT-DERIVE** branch (coverage UNKNOWN ⇒ every incident in that carrier/window is UNKNOWN). Below **F = 0.90** ⇒ per-incident INJECTED renders `UNKNOWN-BY-COVERAGE(value, floor, method)`; aggregates stay valid 4-tuples. | The floor is computable per carrier and its denominator is never wrong by construction. | `daemon/repositories/pok/models.py:544-647` (the `phase` column, which separates RETRIEVAL from the gate-chain rows) · D4.14 · P2 D2.15 (the rendering) |
| T4.9 | **The P4 pack — `test/packs/learning_engine_receipt_unit_test.sh`.** One pack carrying this phase's gates: the ALTER's migration+PG-mirror idempotency (G4.1), both seams forwarding the instance (G4.2), the join on `(instance_id, candidate_slug, created_at)` (G4.3), zero new writes (G4.4), the omission receipt (G4.5), the engine's run rows carrying the instance (G4.6), the D bucket labelling (G4.7), the arbitration proof-of-absence greps (G4.8), the carrier-enum reconciliation (G4.9), the coverage floor + cannot-derive branch (G4.11), and the forced-append containment (G4.12). **REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **this gate asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**; every pack in this programme carries the same registration clause. | Every P4 gate is mechanically enforced, not prose. | `test/packs/` (the house pack convention — `test/packs/*_unit_test.sh`) |

---

## 5. Effort

| Task | Estimate | Basis |
|---|---|---|
| T4.1 | **S** | Four call sites + one model field + one recorder parameter + the mechanical migration/PG-mirror pair. The ALTER's cost line is **zero rows, zero commits** (D4.4) — the cheap part of this phase. |
| T4.2 | **M** | The return-shape change on `admit_view` touches a shared admission path (the two seams + the query path's own `admit_view` use) — the rejection reason tokens must be chosen once and reused by the report's classifier. |
| T4.3 | **S** | Two reads; the discipline is to carry the caveat, not to build. |
| T4.4 | **S–M** | One column + one writer change + the migration pair; the risk is dropping the instance at the boundary (D4.10) — the reason the phase states it explicitly. |
| T4.5 | **S** | Data + the reconciliation prose; the research is done (15 repo-wide constants, one dead constant), but the **injector count stays OPEN** (eight sites missed by the first census — D4.8). |
| T4.6 | **S** | Prose + the two greps (both re-verified here). |
| T4.7 | **S** | Coordination, not code — but it is on the critical path of T4.1 and P3's T3.5. |

**Total: ~1.5–2 developer-weeks**, of which ~0.5 is the coordination wait. Sized for one developer
instance, sequenced AFTER the two lanes in §8.1 have answered.

---

## 6. Fences that constrain the design

1. **The join is a JOIN.** No new receipt table in v1 (the brief's C6/C7 discipline: join what exists;
   build where no record exists).
2. **The ALTER is additive and nullable.** No backfill, no data migration, no NOT NULL — the rollback
   is "ignore the column". **AND IT CARRIES ONE INDEX ON `instance_id`** (AMD-4b) — the POK ledger has **NO
   prune/TTL/delete anywhere in `daemon/`** (grep-verified) and its own index list (`daemon/repositories/pok/models.py:511-515`, plus the partial unique index at `:534`) carries **no index covering `instance_id`**, so the hourly receipt read is a growing scan; the index
   bounds the READ, not the GROWTH (the retention policy is a separate commission, routed).
3. **No `checkpoint_blobs.thread_id`** (D4.12).
4. **No per-turn accounting of USE for carriers that have no usage table** (D4.7) — the report states
   the structural limit; it does not approximate one.
5. **The engine must not drop `instance_id` at its ledger boundary** (D4.10).
6. **DORMANT.** The receipt work is inert until the engine-arc flip (C2); the ALTER itself is
   behaviour-neutral (a nullable column on existing rows).
7. **Never-raise.** The receipt write sits on the injection path — **a forced ledger-append failure
   yields: the POK block still renders, the query result still returns, exactly one counted drop,
   zero propagated exceptions** (G4.12). **The POK recorder's double containment is the precedent,
   NOT the statement** (`daemon/services/pok_injection.py:690-706`).
8. **The arbitration gap is NAMED, not fixed here** (D4.11) — a fix belongs to the consolidation map's
   owner, and an ad-hoc dedupe at one seam would hide the cross-carrier defect.

---

## 7. Dependencies

- **On P1:** the carrier census (the population this phase must cover) and the false-dark shapes (C9's
  S1–S6) — a receipt that reports a dark leg as "never verified" is S3.
- **On P5:** the engine attach — `engine_runs` is THIS phase's substrate and this phase adds the
  `instance_id` column to it (D4.9); the `JobSpec` that carries the receipt read is P5's (D5.4a; the
  consumer's four-case gate is D5.5). The engine API verified for this phase:
  `registry.aregister(spec) -> int`
  (`daemon/services/engine/registry.py:176`), `set_executor(job_id, fn)`
  (`daemon/services/engine/engine.py:275`), `IntervalTrigger` (`daemon/services/engine/spec.py:191`),
  `concurrency_class="DB_OFFLOAD"` (`spec.py:276`), `kill_switch_key` (`spec.py:281`); the boot wiring
  precedent `daemon/api.py:4269-4310`. P5 also **CONSUMES** this phase's output — the report writer
  and the consumer take the receipt read, the D bucket and the arbitration headline. The
  **single front-door read** (brief C14: "The engine provides the SINGLE front-door read (pending +
  ledger in one call)") is where this phase's receipt read lands — one call, pending + ledger, not two
  surfaces the report has to join itself (P5 owns the READ MECHANISM; P2 D5.10 owns the PAYLOAD
  CONTRACT).
- **On P2:** the report contract — the CAPTURE ADMISSION signal's row shape (P2 D2.5: a reachability
  denominator plus an ineligible bucket, five columns exactly), the D-BY-PROOF vs D-UNKNOWN labelling
  (P2 D2.10 — this phase's D4.7 is the INPUT it renders), the carrier-enum rendering (P2 D2.1's riding
  block; the enum's CONTENT is this phase's T4.5), and the report spine's slot for the two mandated
  signals (P2 D2.1, section (3)).
- **On P3:** the family-name negotiation (this phase may publish a receipt-coverage family; if it does,
  it rides the SAME negotiated naming as P3's cost family — §8.1).

---

- **THE REASON-TOKEN VOCABULARY IS OWNED BY THE SNAPSHOT-SUBSTRATE LANE'S REASON-CODE ENUM — which is NOT YET COMMITTED.** `daemon/services/snapshot_reason_codes.py` **does not exist in this tree** (verified: the file is absent; `reason_code` returns **0 hits OUTSIDE THIS CLAIM'S OWN PASSAGES** across the thirteen learning-engine documents). ⇒ **consume the constants BY NAME once committed; until then carry the published lexemes with a documented mapping — NEVER re-derive them.**
  - **Owner:** the snapshot-substrate lane (`31e4523e`) owns the enum's **shape and the lexemes**; P4 owns the **consumption**, P2 owns the **rendering** of the token.
  - **Blocking condition:** the reason-token vocabulary is **consumed BY NAME** only after that lane commits `daemon/services/snapshot_reason_codes.py`. Until then the rejection-reason tokens are **carried as published lexemes with a documented mapping** to the eventual enum members — **never re-derived from prose**, because two independently-re-derived token sets would make the report's reasons unjoinable across versions.
  - **Why it binds here:** P4's `admit_view` rejection reasons (T4.2) and P2's classifier reason tokens must be the SAME tokens; a divergence would let the CAPTURE ADMISSION signal report a reason the census cannot join on.

## 8. Parallelism

| With | Overlap | Shared surface | Mechanism |
|---|---|---|---|
| **P3** | **Full — and NOT disjoint** | The metrics family registry (P3's cost family; this phase's receipt-coverage family if published) **PLUS TWO SHARED SURFACES: `daemon/migrations/versions/` (P3's T3.1 M1-table `.sql` vs this phase's T4.1 ledger `.sql` + its index) and `daemon/manager.py::_ensure_postgres_columns` (P3's T3.1 M1 columns vs this phase's T4.1/T4.4 mirror at `daemon/manager.py:9153`)** | **MERGE OWNER: P3** — P3 lands the mirror leg first; **this phase rebases its T4.1/T4.4 onto P3's hunk** (per `plan-overview.md` §4's P3∥P4 non-disjointness ruling — "MERGE OWNER: P3 owns the `manager.py` mirror hunk; P4 rebases onto it"). ONE naming negotiation (§8.1). The two additions are textually disjoint within the function, so either order auto-merges — but a *simultaneous* edit of the same function is a real conflict. |
| **P1** | Full | The carrier census data | P4's carrier-enum table (T4.5) is the input to P1's census rows; P1 owns the false-dark labelling. |
| **P5** | Partial | The receipt read + the D bucket + the arbitration headline | T4.5/T4.6 are data + prose P5 renders. |
| **Lane `edc5eca8`** | **SEQUENCED — this phase waits** | **THE SAME TABLE**: `pok_write_gate_ledger` | See §8.1(a). |
| **Lane `31e4523e`** | **SEQUENCED on naming** | The metrics family names (fixed as final by that lane) | See §8.1(b). |

### 8.1 The two cross-lane collisions

**(a) "POK Injection Ledger Readiness Audit" worker (`edc5eca8`) — running on the SAME
`pok_write_gate_ledger` this phase's `instance_id` column touches.**

- **Shared-surface risk:** both lanes write the same table's columns. If the audit's conclusion is
  "the ledger is ready for X" and this phase adds a column, the audit's readiness statement may be
  made against a schema that has moved under it — or the audit may recommend a schema change that
  collides with this one (a second column, an index, a retention change).
- **Who contacts which lane:** **this phase contacts `edc5eca8`** (it is the lane that owns the
  ledger's readiness; this phase is the lane that would change it). The contact happens BEFORE T4.1 is
  developed, not after.
- **What is FIXED:** the ledger's existing grain (one row per event/step) and its append-only posture
  (`daemon/repositories/pok/repository.py:681-686`), and the `uq_pok_ledger_gate_chain` partial UNIQUE
  index — declared at **`daemon/repositories/pok/models.py:534`** (the `Index(…)` construction; the prior `:695-701` pointed PAST the class end) — the ALTER touches none of them.
- **What is NEGOTIABLE:** whether an `instance_id` column is acceptable to the audit (its readiness
  criteria), and the migration's ordering.
- **Proposed coordination mechanism:** (1) this phase posts the intended DDL (one nullable `TEXT`
  column, no index, no constraint, no backfill) to that lane and asks for a readiness verdict;
  (2) if the audit objects, this phase falls back to the NAMED alternative (D4.2) or to the
  event-grained second table (D4.3's flip condition), both of which are already priced;
  (3) both lanes' migration files are sequenced so the ledger's schema changes land in ONE window;
  (4) the receipt read is published only after the audit's verdict, so the report never reads a
  schema it disputes.

**(b) "Snapshot Metric Substrate" coder lane (`31e4523e`) — building a metric substrate THE ENGINE
LANE CONSUMES BY NAME, with the family naming FIXED AS FINAL.**

- **Shared-surface risk:** the engine lane's published family names must be COORDINATED with that
  lane, not chosen independently. A name collision in the family registry breaks the census pack
  (the adjudication test asserts `registered == set(REGISTERED_FAMILIES)` and the catalog count).
- **Who contacts which lane:** **P3 contacts `31e4523e` first** (P3 owns the first family
  registration in the program); P4 joins that negotiation rather than opening a second one.
- **What is FIXED:** that lane's naming convention, cluster assignment, label-vocabulary shape, and
  the single-sourced roster + adjudication entries.
- **What is NEGOTIABLE:** the exact family ids and metric names for the learning-engine's cost
  (P3) and receipt-coverage (P4) signals.
- **Proposed coordination mechanism:** one naming agreement, recorded once, applied by both phases;
  the census pin moves **exactly +1 per family** (29→30→31), each with one roster row.

---

## 9. Risks / mitigations

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| R4.1 | **The ALTER is made against a schema another lane is auditing** ⇒ the audit's verdict and the shipped schema disagree, and the report reads a disputed schema. | **HIGH** | §8.1(a) — the DDL is proposed to `edc5eca8` before development; the receipt read publishes only after the verdict; both fallback routes are pre-priced. |
| R4.2 | The `instance_id` is resolved but DROPPED somewhere in the chain — the tool-usage tap's exact failure, reproduced on the POK side. | **HIGH** | G4.2 asserts end-to-end equality between the instance that received the block and the instance on the ledger row — a fixture, not an inspection. D4.10 names the pattern for the engine side too. |
| R4.3 | The receipt is written but the QUERY leg is not ⇒ a report that reads "the join exists" while half the traffic is unattributed. | MEDIUM | D4.5 names the query leg as a follow-on; the report must state the leg's coverage; the fixture asserts the injection leg only. |
| R4.4 | The POK rejection set is captured but its REASON vocabulary is not stable ⇒ the report's classifier churns between versions. | MEDIUM | The reason tokens are defined once (T4.2) and pinned by a test; the report renders the token, not a prose gloss. |
| R4.5 | The arbitration gap is "fixed" ad hoc at one seam ⇒ the cross-carrier duplication is hidden rather than resolved, and the headline becomes false. | MEDIUM | D4.11 + Fence 8: P4 names it; the fix belongs to the consolidation map's owner. The report carries the gap as the headline. |
| R4.6 | The D bucket is reported as "unresolved" ⇒ the plan implies a to-do that is not computable in principle. | MEDIUM | D4.7: the classifier distinguishes **D-BY-PROOF** (structural limit) from **D-UNKNOWN** (receipt side) — the two are different things and the report labels them differently. |
| R4.7 | The family naming collides with lane `31e4523e` ⇒ two registrations for one id, and the census pack fails. | MEDIUM | §8.1(b); the census pin moves exactly +1 per family. |
| R4.8 | The engine's `engine_runs.instance_id` is added but the engine's writer path has no instance in scope ⇒ the column is permanently NULL and the receipt reads as an empty join. | MEDIUM | G4.6 asserts a real instance id on a real run row, not just the column's existence. |

---

## 10. Acceptance gates (measurable)

| ID | Gate | Measurement |
|---|---|---|
| G4.1 | **The ALTER lands under the house migration rule.** | A `.sql` file exists in `daemon/migrations/versions/`; a FRESH database has the column; an EXISTING database gains it via the PG mirror; the mirror is idempotent across **two** consecutive boots; the column is NULLABLE and the rollback is "ignore it" (no data migration ran). | **AND THE BUILD IS TIMED:** the boot mirror's index build is asserted under **1 s at the fixture's 10^4-row scale** (the 120 s boot SLO is the parent budget; `CONCURRENTLY` is unavailable in the boot path — T4.1).
| G4.2 | **Both seams forward the instance.** | A fixture that injects a POK block into an instance produces a ledger row whose `instance_id` **equals** the receiving instance's id and whose `candidate_slug` equals the injected slug; the ari seam fixture likewise. Equality, not presence. |
| G4.3 | **The join answers.** | **AMENDED (AMD-4d): the join key is the REAL column set `(instance_id, candidate_slug, created_at)` — the prior body used `(instance_id, slug, injected_at)`, and **`injected_at` DOES NOT EXIST on any column in this tree**. The gloss: **a RETRIEVAL row's `created_at` IS the injection time** (the row is appended at the moment of injection). The query on `(instance_id, candidate_slug, created_at)` returns ≥ 1 row for a fixture instance that received a POK block, and 0 rows for an instance that received none. |
| G4.4 | **The ALTER costs no new writes.** | The ledger row count and the commit count on the injection path are **identical** before and after the ALTER on the same fixture (D4.4). |
| G4.5 | **The POK rejection receipt names the omissions.** | A fixture whose POK block exceeds `POK_BLOCK_MAX_ENTRIES` (8) / `POK_BLOCK_MAX_CHARS` (2,900) yields a receipt naming the **omitted slugs** (not merely a count). |
| G4.6 | **The engine's run rows carry the instance.** | An engine run executed for a consumer instance writes a **non-NULL** `instance_id`; a fixture asserts the tool-usage drop pattern is NOT reproduced. |
| G4.7 | **The D bucket is labelled, not guessed.** | The classifier test asserts: skills is the ONLY D-closed carrier; a carrier with no usage table is classified **D-BY-PROOF** (never D-UNKNOWN, never a guessed number); the C/D "unknown" bucket still holds for the RECEIPT side. |
| G4.8 | **The arbitration gap is stated with its proof.** | The report names the four carriers of `plane_workspace_discipline` and the second instance (`source-01-never-read-the-checkout`); a pack assertion reproduces the proof-of-absence greps at the plan's base — `grep -c 'hashlib\|sha256' daemon/services/context_messages.py` = **0** and `grep 'arbitrat\|precedence'` over the five context files ⇒ 2 unrelated hits. |
| G4.9 | **The carrier enum is reconciled, and the open part stays open.** | The carrier table lists exactly the **15** repo-wide `CONTEXT_KIND_*` constants (13 in `context_messages.py:131-246` + `joined_room_context.py:66` + `pok_context.py:53`), names `child_report_check` as the dead one with its removal note, and states the **9 / 15 / ~16+** reconciliation explicitly (9 = the review's SPEC number; ~16+ = the injector count, marked **OPEN** with the eight missed `[SYSTEM CONTEXT:` sites listed — `compaction.py:1154`/`:2054`, `graph.py:5191`/`:5265`/`:5277`, `room_nudge.py:373`, `context_messages.py:277`/`:1837`). |
| G4.10 | **The coordination answers are recorded.** | §8.1(a) carries the `edc5eca8` verdict and §8.1(b) the agreed family names; no task lands before both are recorded. |
| G4.11 | **The coverage floor is computed per carrier, with the cannot-derive branch, and never asserts a negative.** | **AMD-4c.** (i) coverage = non-null-`instance_id` rows ÷ **that carrier's** rows in the window, published as a 4-tuple; (ii) a **coverage of 0.89** renders `UNKNOWN-BY-COVERAGE(value, floor, method)` for **EVERY** incident in that carrier/window and **NEVER** "not injected"; (iii) a carrier whose rows are **not separable** in that window renders **UNKNOWN** for that carrier (the cannot-derive branch); (iv) the aggregate counts in the same window **remain valid 4-tuples** — only the per-incident INJECTED verdict degrades. |
| G4.12 | **A forced ledger-append failure is CONTAINED, not merely asserted.** | A fixture forces the `append_ledger` call to raise: (i) **the POK block still renders** (the block content is unchanged); (ii) **the query result still returns** (the POK tool is unaffected); (iii) **exactly ONE counted drop** is recorded; (iv) **ZERO exceptions propagate** to the injection caller. The prior body carried this as **PROSE ONLY** — containment was stated in the fence but never gated. |

**AMD-4 RIDER INDEX (the FIVE receipt riders — a navigation aid for T4.1's implementer; “five”, never “four”):** **4a** → **§8** (the ALTER's scope) · **4b** → **Fence 2 + G4.1** (the resource/index bound) · **4c** → **G4.11** (the coverage floor) · **4d** → **G4.3** (the REAL join key `(instance_id, candidate_slug, created_at)`) · **4e** → **G4.12** (containment-as-assertion).

---

**Inherited decisions this phase does NOT re-open** (brief C1–C16, closed elsewhere): C1
attach-don't-build-a-scheduler · C2 ships dormant · C3 kill-switch rider · C4 three-role consumer +
the single-flight lease keyed on the prior consumer's TERMINATION · C5 batch atomicity (the unit is an
action GROUP; the batcher packs whole groups FIFO under the caps; ONE board item per GROUP) · C6 the
disposition ledger is a JOIN over board items by batch tag (fallback ONLY if the board cannot carry
per-group rows: one new table + its migration file) · C8 the registry census is a direct table read,
NEVER `task_schedule_list` · C9 the false-dark shapes S1–S6 · C10 the metric spine is the review's
SEVEN · C14 the report contract (portable, secret-free, NO daemon action; the single front-door read)
· C16 the consolidation map placements. **The cost spine is P3's; the report's CONTRACT is P2's (P2 D2.1) and its ASSEMBLY — the writer, the
artifact, the board items, the consumer — is P5's.**
