# Phase 5 — REPORT & DELIVERY: the report contract, the PENDING board items, the three-role consumer, the disposition join, the single front-door read, and the staged release

**Amendments:** `architecture-recommendation.md` AMD-n applies to this phase; where this body and an amendment disagree, the amendment wins.
**Depends on (edge rule applied — an EDGE exists only where P5 cannot START until the other phase's DELIVERABLE exists; a render/consume relationship is a FEED, not an edge):** **P2 — a HARD EDGE** (the report contract is what T5.1 IMPLEMENTS) and **P4 — a HARD EDGE for T5.4/T5.5** (the consumer gate and the join read `pok_write_gate_ledger.instance_id` and `engine_runs.instance_id`, which must exist before they can run). **FEEDS (coordination, NOT edges — P5 can start against their declared shapes):** P1 (the dark-switch registry + the surface census + the consolidation map — the report's first three sections and its placement table) · P3 (the cost spine: the M1 token ledger, the lane rollup, the per-batch threshold key, the PULL publish path). **THE ATTACH IS P5's OWN DELIVERABLE** (§16's three `JobSpec`s — the pre-amendment “P2 (the engine attach)” alias is CORRECTED here), and **the clock is `task.completed_at`, NEVER `engine_runs.finished_at`** (D5.6 / AMD-6; the status-guarded `UPDATE … WHERE id = :task_id AND status = :status_completed`, `daemon/repositories/task/repository.py:4767-4772`) — `engine_runs` is the RECEIPT substrate the consumer extends, not the clock's source.
**Feeds:** the staged release + staged verification (this document's §12 — the program's last item);
the Ari prompt duty (§11.5).

**Authority.** This phase is a planning document. Its authority is the commission brief
(`.agents/shared/planning/learning-engine/_commission-brief.md`) **as amended by**
`_revision-2-addendum.md`, **as corrected by** `_revision-3-errata.md`. Read order is brief →
revision-2 → revision-3; where two disagree the later file wins. Every probe finding below is cited as
"probe finding, relayed"; every code claim carries `file:line` and was **re-verified in the WORKTREE**
`/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (house rule
`source-01-never-read-the-checkout` — the main checkout `/home/nea/ensemble-src` is detached at
`bf4bfde6e720` where `daemon/api.py` is 6,543 lines and `w5.py` / `tool_usage_observation.py` do not
exist; cross-checking there yields FALSE CONTRADICTIONS). No Emperor words are quoted here: none are
attributed in-tree for this phase.

**Phase-numbering note.** The commission names P1..P5 without allocating them. This document states
its scope exhaustively so it can be reconciled against `plan-overview.md` when that file lands.

---

## 1. Objective

1. **Make the report EXIST as one portable artifact** carrying the ordered sections brief C14
   requires — and make every number in it either measured-with-its-coverage or the word
   `UNMEASURABLE`, never fabricated.
2. **Land reports IMMEDIATELY as PENDING board items** — one per ACTION GROUP — so delivery is never
   throttled even when autonomy is (brief C4).
3. **Throttle only the CONSUMER**: one ari spawn per ≥12 h, keyed on the prior consumer's
   TERMINATION, single-flight, never two in flight (brief C4).
4. **Close the loop by JOIN, not by assertion**: the disposition ledger is a join over board items by
   batch tag, rolled up per group (brief C6).
5. **Serve the front door in ONE call**: pending + ledger in a single read (brief C14).
6. **Publish the engine's own signals through a PULL adapter with ZERO settings flips** — and *not*
   add a metrics family (P3 owns the program's single family registration; §8.2).
7. **End with a staged release and a staged verification** — dormant disclosure, slot derived LIVE at
   stage time, **NO promote** (the ceremony is the user's).

---

## 2. Scope

**In.**
- The report artifact: its writer, its home, its retention — and the RENDERING of P2's ordered
  sections (P2's D2.1 spine) into it. P5 owns the writer; **P2 owns the section order, the value
  shape, the posture line, the secret-free rule, the label set, the seven slots, the classifier and
  the budget table** (P5 renders each; P5 constructs none of them).
- `proposed_actions[]` with `group_id` / `depends_on` (brief C5), and the batch atomicity rules.
- The PENDING board items — one per action GROUP, daemon-authored, landed at report time.
- The TWO `JobSpec`s — `learning-engine-report` (artifact + board landing) and
  `learning-engine-consumer` (four-case gate + single-flight lease + restart discrimination via
  `engine_runs.boot_id` / `host_pid`, not a new `instances` column) — plus their executors (D5.4a).
- The disposition ledger JOIN over board items by batch tag, rolled up per group, with the named
  fallback.
- The single front-door read (pending + ledger in one payload).
- The RENDER of P2's posture line (own-posture, door-state, source-per-signal) into the artifact —
  valid in dormant / shadow / live. P2 T2.7 + P2 D5.11/D5.12 own the wording; P5 supplies the flag
  read and renders it.
- The report's consumption of P1/P3/P4 data: dark-switch registry, census-with-accuracy, CAPTURE
  ADMISSION, STALENESS, lane-hours, tokens, the consolidation map, the threshold publish — each
  rendered into the artifact in the shape P2 declares.
- The RENDER of P2's data modules: the six-budget table (P2 T2.6), the carrier enum (P2 D2.1's riding
  block), the two mandated signals (P2 T2.3), the closed false-dark label set (P2 T2.2), the SEVEN
  slots + CUT LIST (P2 T2.4 — the `TO FILL FROM THE REVIEW'S SPEC` markers are P2's, per P2 D5.18 +
  D2.7) and the classifier's verdict labels (P2 T2.5). **P5 constructs none of them; P5 renders them
  verbatim and invents no metric.**
- The kill-switch rider (both options priced, one recommended), and the kill-switch-key semantics
  decision (husk precedent followed or explicitly rejected).
- The Ari prompt duty via the DB-versioned prompt lane — **NOT** a file write (§11.5).
- The staged release + staged verification (§12), including the release note's dormancy wording.

**Out.**
- The dark-switch registry's CONTENT, the surface census, the consolidation map — P1 owns them; P5
  renders them.
- **The CONSTRUCTION of the report contract** — the section order, the `(value, method, coverage,
  timestamp)` / `UNMEASURABLE` rendering rule, the posture line's wording, the secret-free rule, the
  closed false-dark label set (S1–S6 + FD-1..7 + S7), the SEVEN slots + CUT LIST, the A–E classifier
  harness and the six-budget table. **P2 owns these; P5 renders them** (§15.1).
- The M1 table, the rollup, the threshold key's mechanics and the family registration — P3.
- The `instance_id` ALTERs, the carrier enum table, the arbitration write-up — P4.
- **Any settings flip.** D5.14: this phase spends **zero** flips, exactly as P3 does.
- **Any metrics family registration** (D5.13). The program's census pin moves **exactly +1**, and that
  one move is P3's.
- Any banked/queued LLM lane other than the consumer ari (§11.5 covers the one prompt change).
- Any change to the metrics door, the FE, the sampler, the census, or the exposition body.
- Any new SQL table. P5 adds **zero** tables (§6, fence 2).
- Building an arbiter for the arbitration gap (P4 names it; the consolidation map places it).

---

## 3. Decisions

| ID | Decision | Rationale (anchor) | Rejected |
|---|---|---|---|
| D5.1 | **The report artifact is a FILE written by a DAEMON-side writer, not by a tool.** It lives at `<data_dir>/reports/learning-engine/<batch_id>.html` + a sibling `<batch_id>.json`, under the daemon-injected `reports` live-view root (`daemon/api.py:485` — the root is injected idempotently and never overrides an operator entry, verified). The writer is a plain service call on the engine executor's thread (the `DB_OFFLOAD` class), **not** the `view_write` tool: that tool is `ari`-only by three stacked gates plus `_is_views_authorized` (`daemon/tools/view_write.py:1-50` — verified) and the engine executor is **not an agent instance**. **THE `reports` ROOT'S REGISTRATION MUST ALLOW `["html", "json"]`:** it is registered `allowed_extensions=["html"]` today (`daemon/api.py:483-489`, verified) and the extension gate rejects anything else with the SAME uniform 404 as a missing file (`daemon/services/live_views.py:934-940`) — **so a `<batch_id>.json` under the unamended root 404s at first flip.** The JSON extension is PART OF THE CONTRACT (the sibling JSON is D5.10's single front-door read), and the ONE-TOKEN change on the injected root is T5.1's explicit leg. **THE CONSUMER'S READ ROUTE (NAMED — the ANONYMOUS DIRECT lane, NOT the passcode lane):** `GET /views/reports/learning-engine/<batch_id>.json` — the direct lane's `GET /{root_name}/{rel_path:path}` on `APIRouter(prefix="/views")`, served by `_resolve` (`daemon/routers/live_views.py:2301`, `:3431`, `:2367`) **behind the operator-fronted OAuth proxy** (`:2310`) — **NOT the file on disk.** **WHY NOT `/views/public/…`:** the public lane is `_public_resolve`'s **passcode + cookie** gate (`:2500`; module docstring “The auth gate for the public lane is the daemon-side passcode + cookie check”), and **D5.2 forbids passcode minting in v1** — no row, no cookie ⇒ the uniform 404/interstitial, so a `/views/public/…` route could never serve the consumer. | The engine executor has no `agent_id` and no instance; a tool path is structurally unavailable to it. The board has exactly this precedent: `decision_overlay` writes a board item from the daemon through `BoardService.create_item(created_by_instance=BOARD_AUTHOR)` where `BOARD_AUTHOR = "ensemble-daemon"` (`daemon/services/decision/overlay.py:123`, write at `:1080` — verified), and the POK librarian stamps `daemon:pok-librarian` (`daemon/services/pok_librarian.py:1197`). The file is written to the SAME root the served surface reads, so no new serving code is added (the `view_write` rationale, verbatim: "the existing `filesystem` root resolver already serves it with the right MIME, the extension allowlist, the containment check and the 32 MiB cap"). | Routing through `view_write` (ari-only gates + no instance); a new live-view root (the `reports` root exists); a new REST route (a new auth surface for a file that is already servable). |
| D5.2 | **NO passcode minting in v1.** The artifact is addressed by PATH under the `reports` root; the report's transport to the front door is the PENDING board item (ari-only) carrying the path + the batch tag. The public passcode lane (`daemon/services/live_views.py:1456-1530` — `build_public_url`, the `/views/public/<root>/<rel>` prefix; the `view_link`/`view_write` minting family) is **not** invoked. | The passcode lane exists to publish a page to an unauthenticated human. This report's consumer is `ari`, an authenticated internal reader; minting a public link for it would widen the exposure of the daemon's internals for no requirement. The 32 MiB served cap (`daemon/services/live_views.py:176` — verified) is the only property inherited, and it is a cap, not a gate. | Minting a passcode per report (unrequested exposure); serving the JSON through a new route (D5.1). |
| D5.3 | **→ relocated to P2 D5.3 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.3)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.3` remain valid. | — (the rejection set moved with the body) |
| D5.4 | **Reports land as PENDING board items at REPORT TIME, one item per ACTION GROUP, authored `daemon:learning-engine`.** The item's `tags` carry the batch tag and the group id (`tags` is **IMMUTABLE post-create** — `daemon/tools/board_tools.py:230-234`, verified — so they are set at create time, never patched later). The item's `body_md` carries the bounded per-action detail plus the artifact path. | Brief C4: "reports land IMMEDIATELY as PENDING board items". Brief C5: "ONE board item per GROUP". The board's own status vocabulary is `todo \| in_progress \| blocked \| done` (`daemon/models/board.py:101-112` — verified) ⇒ the item is created `todo` (the default) and the report's PENDING state is the board's `todo`; the report does NOT invent a fifth status. Author precedent: `daemon:pok-librarian` (`pok_librarian.py:1197`), `daemon:central-maintenance` (`daemon/repositories/source/maintenance_seed.py:158`), `ensemble-daemon` (`decision/overlay.py:123`). | Creating one item per ACTION (violates C5's group unit, and multiplies board noise by ~8); creating items at CONSUME time (that is the throttle C4 forbids — delivery must not be throttled). |
| D5.4a | **THE LANDER IS ITS OWN JOB — two `JobSpec`s, not one.** `learning-engine-report` (hourly, `DB_OFFLOAD`) builds the artifact and lands the PENDING board items; `learning-engine-consumer` (hourly, `DB_OFFLOAD`) evaluates the four-case gate and enqueues the ari run. They are SEPARATE because brief C4 forbids the 12 h clock from throttling the report: if the lander rode the consumer, a throttled consumer would also stop landing reports, and the pending batch would starve. The consumer's case (iii) reads the batch the REPORT job created. | Brief C4 verbatim: "12h backoff throttles the CONSUMER, **never the report**; reports land IMMEDIATELY as PENDING board items". One job cannot satisfy both cadences: the report must run on its own schedule or "immediately" becomes "at most every 12 h". Both jobs are registered through the same `aregister` seam and both stamp `SKIPPED_SHADOW` while dormant. | One combined job (it re-couples the throttle to delivery — the exact violation C4 names); landing reports on a daemon boot hook only (no cadence ⇒ no landing at all on a long-lived process). |
| D5.5 | **The consumer is an engine `JobSpec` (hourly, `DB_OFFLOAD`) whose executor evaluates a FOUR-CASE gate and enqueues ONE ari job on `system_background_queue`.** The four cases: (i) the consumer instance is RUNNING **OR** the consumer job is in a **non-terminal queue state** ⇒ **SKIP**; **no completion timestamp AND no running consumer ⇒ FAIL OPEN to delivery** with a counted event (the dead-letter case — never "never terminated", never a permanently throttled consumer); (ii) elapsed since the prior consumer's TERMINATION `< 12 h` ⇒ SKIP; (iii) pending batch EMPTY ⇒ SKIP; (iv) all three clear ⇒ enqueue. Single-flight by engine job lock **and** by the queue's structural `concurrency_limit=1` (background queues are constrained to 1 by a CheckConstraint and a model validator — `daemon/repositories/job_queue/models.py:195`, `:224-236`, verified). Enqueue precedent: `daemon/services/blueprint_job_helper.py:77-99` (`get_by_name(project_id, "system_background_queue")` then `enqueue(...)`, verified). **THE CLOCK'S ROW-SELECTION KEY IS PINNED (B8):** “the prior consumer ari's task rows” = `SELECT max(t.completed_at) FROM task t JOIN job_queue_items j ON j.job_id = t.work_id WHERE j.metadata->>'trigger' = 'learning-engine-consumer' AND t.is_background = TRUE AND t.status = 'completed'` — **EVERY IDENTIFIER VERIFIED IN THE MODELS (the prior draft named a table and a column that DO NOT EXIST — `jobs` and `metadata_json->>`; an implementer copying it would error on both):** the job table is **`job_queue_items`** (`daemon/repositories/job_queue/models.py:272`); the **SQL column is `metadata`** (JSONB — `metadata_json` is only the PYTHON attribute: `metadata_json: dict = Field(..., sa_column=Column("metadata", JSONBType))` at `:566-568`, so the SQL reads `j.metadata->>`); the **join key is `job_queue_items.job_id`** (its PK, `:317`) against **`task.work_id`** (the Option-B link: “the `job_id` parameter is the `work_id` … the JobItem PK is itself the work_id”, `daemon/services/job_queue_service.py:396-398`); the consumer enqueues with `metadata={"trigger": "learning-engine-consumer", …}` (`enqueue(…metadata=…)`, `job_queue_service.py:1377-1385`). **NO new column** — `work_id` (`daemon/repositories/task/models.py:202`), `is_background` (`:260`), `metadata` (`job_queue/models.py:566-568`) all exist (fence 2 holds). **TWO SILENT MIS-SELECTION MODES this pin closes:** TOO WIDE (an `agent_id='ari'` row outside the join — `MAX` always fresh ⇒ case (ii) SKIPs the consumer FOREVER with NO counted event: a false-dark inside the plan's own throttle) and TOO NARROW (a predicate matching nothing ⇒ dead-letter fail-open EVERY cycle ⇒ the throttle never binds) — **both RED under G5.6**. | Brief C4 names every element: the 12 h backoff throttles the CONSUMER; the clock starts on TERMINATION not spawn; single-flight; the queue alias precedent; "escalation NEVER throttled". A background queue at `concurrency_limit=1` is the house's single-flight primitive (history `f9ec7548`: "the only single-flight primitive, idle-gated, no clock"). | An ari-side loop (ari never spawns instances — brief C4); a fixed-interval spawn with no termination-anchored clock (drifts and can double-spawn). |
| D5.6 | **THE CLOCK IS A RECORDED SET-ONCE TIMESTAMP — NO WAIT.** The 12 h clock reads `MAX(task.completed_at)` over the prior consumer ari's task rows — **`task.completed_at` is written by a STATUS-GUARDED TERMINAL TRANSITION**, not by a `COALESCE`: `UPDATE task SET result = :result, completed_at = :completed_at WHERE id = :task_id AND status = :status_completed` (`daemon/repositories/task/repository.py:4771-4772`; the failed path at `:4884-4885`; the cancel path at `:4972`), so the stamp is **effectively-once** — the guard makes the UPDATE a no-op for an already-terminal task (the repository's own note at `:4700-4704`). **THE `COALESCE(completed_at, …)` AT `:3466` IS NOT THIS COLUMN:** it is inside `UPDATE message_queue … WHERE message_id = :task_message_id` — the MESSAGE_QUEUE's column, not `task.completed_at`'s. The column itself is `daemon/repositories/task/models.py:275`. `engine_runs.finished_at` is the **RECEIPT**, never the clock. **The engine tick is NEVER held**: the consumer job's `timeout_policy="cancel"` and `max_runtime_s` = the gate-evaluation budget (AMD-6; `"extend"` is WITHDRAWN — there is no wait, so there is no extend-wedge and no `extend_ceiling_seconds`). `instances` still has no terminal timestamp column, and none is added — the clock comes from the TASK ledger's recorded terminal timestamp, which is set-once and restart-durable. **THE SELECTION KEY IS THE PINNED PREDICATE ABOVE (D5.5)** — never a bare `agent_id='ari'` scan (too wide ⇒ a false-dark skip) and never an unpinned name match (too narrow ⇒ a permanent fail-open). | **AMD-6 (architecture-recommendation.md) — a REVERSAL of this row's prior body, which proposed waiting on the ari.** The prior body was wrong on three counts the architect verified: (a) waiting blocks the engine's **sequential** tick for the whole wait and stops the stall watchdog's liveness stamp (`daemon/services/engine/execution.py:196-198`, `:229-260`; `daemon/services/engine/watchdog.py:137-147`); (b) the extend-wedge stamps `dead=1` at 2× `max_runtime_s`; (c) the prior rejection of option (b) attacked a strawman — polling a status — which is NOT what (b) does (it reads a recorded set-once timestamp). `task.completed_at` exists, is set-once and restart-durable. | Waiting for the ari (the superseded body); polling the instance `status` (rejected: observation time is not termination time — a silent skew under load); a new `instances.terminal_at` column (the fact `engine_runs`/`task` already carries). |
| D5.7 | **The gate ALSO skips if a RUNNING consumer ari exists OR the consumer job sits in a non-terminal queue state** — belt and braces with the queue's `concurrency_limit=1`. **MECHANISM CORRECTED by AMD-6:** a cancelled engine run leaves **NO ROW AT ALL** — the one write path never writes a NULL `finished_at` (`daemon/services/engine/state.py:141-159` writes the run row only on a terminal stamp; `daemon/services/engine/engine.py:147-168`; the column is nullable `daemon/repositories/engine/models.py:378-380`). ⇒ the consequence stands, but via **ROW-ABSENCE**, not via a NULL column. **With AMD-6 there is no wait to cancel** (the clock is a recorded set-once `task.completed_at`); the guard now protects against a **stuck `PROCESSING` background job after a restart** wedging the `system_background_queue` head. | **AMD-6 (a REVERSAL of the prior mechanism; the prior body said "the run row is left with `finished_at IS NULL`" — that is FALSE).** The guard's PURPOSE is unchanged and is now the *only* thing standing between a restart-wedged queue head and a permanently throttled consumer. | Polling the instance status as the clock (rejected — observation time is not termination time); trusting the queue's `concurrency_limit=1` alone (insufficient: a stuck `PROCESSING` job occupies the single slot without ever terminating). |
| D5.8 | **The disposition ledger is a JOIN over board items by batch tag, rolled up per group** — no fifth status, no second ledger table. `DONE` and `FAILED` map to the board's `done` plus, for a failed group, `done` + a failure note + a re-queue marker. **The canonical body lives in the register (`decisions.md` Part C, `D5.8`); this row is the BODY's POINTER**, added 2026-12-03 so P5's decision list is complete (T5.5 builds the join). | Brief C5: "disposition DONE or FAILED never a third status". The board's own status vocabulary is the substrate; a second ledger table would duplicate it. | — (the rejection set lives with the body) |
| D5.26 | **BATCH ATOMICITY IS A DATA CONTRACT, NOT A PROSE RULE — the action group's FIELD TYPES, the INVARIANTS, and the TYPED DISPOSITION.** (a) **FIELD TYPES**: `group_id: str` (non-empty, stable within a report); `depends_on: list[group_id]` — **same-group only** (a cross-group reference is REJECTED, not ignored); default each action its own group (`group_id` = the action id). (b) **INVARIANTS, each machine-checkable**: **group closure** — every id named in `depends_on` exists within the same group; **acyclicity** — the `depends_on` graph has no cycle (a cycle is REJECTED at assembly, not resolved at dispatch); **cross-group rejection** — an action whose `depends_on` names a different group is a HARD ERROR, never a silent reinterpretation. (c) **A TYPED DISPOSITION** — the disposition is a typed value, not a note: `status: Literal["done", "failed"]` plus a `failure_note: str | None` plus a `requeue_marker: bool` — **never PARTIAL**; a mid-group failure re-queues the **WHOLE GROUP** (`requeue_marker=True`) with the group's **retry cap of 2** as an explicit field (`retry_count: int`, `retry_cap: int = 2`). (d) **ONE BOARD ITEM PER GROUP**. | Brief C5: "Unit = ACTION GROUP … disposition DONE or FAILED never PARTIAL; mid-group failure re-queues the whole group, retry cap 2." **The prior body carried "retry cap 2" as PROSE inside a rationale cell — it had no FIELD and no ASSERTION, so nothing could fail on it.** | A free-text note standing in for a disposition (the prior body — a note cannot be joined, counted, or asserted); resolving a cross-group dependency by reinterpreting it as same-group (a silent semantics change); chunking an oversized group (the invariant is never-split, so the group is escalated instead). |
| D5.9 | **The named fallback, with its trigger.** The board is used **only if** the board can carry per-group rows. Two measured limits: `board_list` caps at **200** with **no offset** (`daemon/services/board_service.py:107` `MAX_LIMIT = 200`; no offset cursor — `daemon/tools/board_tools.py:164-184`, verified) and notes are only returned with `with_notes=True` (`board_service.py:322-348`). **⇒ trigger: a batch whose GROUP count exceeds 200** makes the disposition join unanswerable in one read ⇒ the fallback (one new table + its own migration file) is then required. The report must state the group count and, at > 200, `DISPOSITION_UNREADABLE(joins_or_overflow)`. | Brief C6's own limits, quoted: "`board_list` caps at 200, no offset; notes not exposed in list." Brief C12/C5 discipline: a limit named is a limit survived; a limit hit in silence is an S5 false-dark. | Widening `board_list`'s cap (a board-surface change this phase does not own); paginating by `updated_at` (no cursor exists; inventing one is a new board feature). |
| D5.10 | **→ relocated to P2 D5.10 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.10)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.10` remain valid. | — (the rejection set moved with the body) |
| D5.11 | **→ relocated to P2 D5.11 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.11)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.11` remain valid. | — (the rejection set moved with the body) |
| D5.12 | **→ relocated to P2 D5.12 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.12)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.12` remain valid. | — (the rejection set moved with the body) |
| D5.13 | **P5 registers ZERO metrics families and spends ZERO settings flips.** The program's family census moves **exactly +1** and that single move is **P3's cost family** (`CATALOG_FAMILY_VERDICTS` 29→30, registered 19→20 — re-verified: the dict has **29** keys and the test pins `len(...) == 29` at `tests/unit/metrics/test_metrics_family_adjudication.py:488` with `13 IN + 6 PARTIAL` at `:502-505`). **If a report-delivery family is ever wanted**, it is a COORDINATED addition (§8.2) and NOT v1. | The engine registers zero families today — the door's own words: "no `ensemble_engine_*` family is registered here (F-1). P6 owns the family ceremony." (`daemon/services/engine/metrics.py:4-5`, verified). Addendum §2's binding consequence (pull, zero flips) and the census pin make every family a CONSCIOUS ceremony; a second +1 in the same program would make the pin ambiguous. | Publishing report-delivery counters as a family in v1 (a ceremony P5 does not own, for a signal the artifact already carries); a push sink instead of P3's pull family (D5.14). |
| D5.14 | **THE PUBLISH PATH IS PULL — `register_pull_adapter(family, adapter)` (`daemon/services/metrics_query/wiring/registry.py:187-189`, verified), copying the `adapt_f23` shape (`daemon/services/metrics_query/wiring/w4.py:260-313`; the `.set(value, **labels)` hand-off at `:299`/`:305`/`:311-313`, verified) — and P5 adds no adapter of its own.** The engine's published signals ride P3's single family; the report itself is a FILE, not a series. **NOTE THE FENCE HONESTLY:** pull adapters consult no gate (`grep metrics_gate` in `wiring/w2.py` and `wiring/w4.py` = 0, verified) ⇒ they read live IMMEDIATELY with **no settings change**; but the DOOR still reads the switch transitively through the census (E4) and can darken a family — it just cannot refuse. | Addendum §2 (pull, zero flips) as narrowed by E4. `decision_overlay` is the live precedent for a non-core subsystem registering through the same registrar — **19 metric NAMES** (`daemon/services/decision/metrics.py:219`, `:241`, `:263`; handles `:278-420`, bound `:435-453`) — note E8: these are 19 NAMES, NOT the census's 19 registered FAMILIES, which merely coincide. | A push sink (it inherits the global gate and reads dark/`series_absent` until a flip P5 refuses to spend). |
| D5.15 | **THE KILL-SWITCH RIDER — BOTH OPTIONS, PRICED, WITH A RECOMMENDATION.** *Option A — gate the TICK*: skip the whole dispatch when the lane is off (no `engine_runs` row written for a skipped tick). *Option B — gate the ROW-WRITE*: let the tick run and stamp a skip row. **Recommendation: Option A for THIS lane, because the consumer enqueues an LLM job** — a tick that runs and stamps while "off" would still be a tick that could enqueue; the point of the switch here is "do not spend", and only A guarantees it. Evidence for the problem: `EngineService.start()` starts the tick loop unconditionally (`daemon/services/engine/engine.py:127-149`, verified — no `enabled` read at start), while the per-tick kill resolution happens inside `_dispatch_one` (`execution.py:299-333`) — so a tripped switch still stamps a `SKIPPED_KILL_SWITCHED` row today (brief C3's named defect). | Brief C3 verbatim: "`EngineService.start()` ticks unconditionally; with `ENSEMBLE_ENGINE_ENABLED=0` it still writes `engine_runs` + `engine_jobs` per due job. Gate the tick on enabled." The row-write path is the ONE write path (`daemon/services/engine/state.py:134-190` — `stamp_terminal`, verified), so Option B is a smaller diff but cannot prevent an enqueue that already happened inside the attempted run. | Leaving the rider unbuilt (every off-tick writes two rows: the audit gets a row per skip, which is the "observe forever" cost the Emperor's dormant posture exists to avoid). |
| D5.16 | **THE KILL-SWITCH-KEY SEMANTICS — the husk precedent is REJECTED; this lane uses `ENSEMBLE_LEARNING_ENGINE_ENABLED`.** For a module with a legacy loop, `SERVICES_<MODULE>_USE_ENGINE=0` means "the legacy loop owns" (`daemon/services/engine/dualpath.py:1-40`: OFF ⇒ the engine unregisters and the legacy loop starts, verified). **This lane has NO legacy loop**, so reusing that shape would assert an ownership transfer that cannot happen; `=0` would silently mean "nobody owns it". The husk lane does reuse `SERVICES_HUSK_RECOVERY_USE_ENGINE` (`daemon/services/husk_recovery.py:313`) while also having no legacy loop (boot comment: "the lane has no legacy loop to suppress — the core's tick-time gates are the only gates", `daemon/api.py:4284-4286`, verified) — i.e. the husk precedent **already carries the inversion**, unlabelled. **P5 rejects it and names why.** Cosmetic wrinkle, disclosed: the boot posture line keys off each spec's `kill_switch_key` and renders the distinct names (`engine/boot.py:246-280`), so this lane's key appears in that list phrased as part of the "USE_ENGINE family"; the value it renders is truthful, the family phrasing is not. **AMD-9 — THE RULING IS LAND IT (not “mark it open”): the posture line RENDERS the engine's own state** under its `ENSEMBLE_LEARNING_ENGINE_ENABLED` label — the render requirement is part of this decision's contract, and a gate leg (T5.7's render + G5.9) asserts the line carries the label AND the engine's state. The architect aligns its carriers; this body is the authority. | Brief/rev-2 instruction: "the kill-switch-key semantics collision … follow or explicitly reject the husk precedent" — this is the explicit rejection, with its cost disclosed. `kill_switch_key` is an arbitrary string on the spec (`daemon/services/engine/spec.py:281`) and is resolved per tick through the injected resolver (`daemon/services/engine/killswitch.py:98-132`), so a non-`SERVICES_*` name is fully supported. | Following the husk precedent (an unlabelled semantic inversion — the exact class of defect this program reports on); using `ENSEMBLE_ENGINE_ENABLED` as the per-job key (already the engine-wide tier in the ladder; a per-job key equal to a ladder tier collapses two tiers). |
| D5.17 | **→ relocated to P2 D5.17 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.17)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.17` remain valid. | — (the rejection set moved with the body) |
| D5.18 | **→ relocated to P2 D5.18 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D5.18)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.18` remain valid. | — (the rejection set moved with the body) |
| D5.19 | **→ relocated to P2 D2.4+D2.5 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D2.4 + D2.5)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.19` remain valid. | — (the rejection set moved with the body) |
| D5.20 | **→ relocated to P2 D2.10 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D2.10)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.20` remain valid. | — (the rejection set moved with the body) |
| D5.21 | **→ relocated to P2 D2.12 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D2.12)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.21` remain valid. | — (the rejection set moved with the body) |
| D5.22 | **→ relocated to P2 D2.1 (body in phase2-plan.md).** | The canonical body, its rationale and its Rejected column now live in `phase2-plan.md §3 (D2.1, riding block)`. The id stays resolvable here so §15.3's relocated-id list and every cross-reference to `D5.22` remain valid. | — (the rejection set moved with the body) |
| D5.23 | **The threshold publish shape is brief C13's four facts**: `B` (the live value), the per-batch ACTUAL (last N), the rolling 7-day sum, and the `B / 7-day` ratio — with the invariant **"autonomy throttled, delivery never"** printed beside them. | Brief C13: "Publish per report: B, per-batch actual (last N), rolling 7-day sum, B/7-day ratio." The report is where the user SEES whether the throttle is doing what they set it to do; an unpublished throttle is an unaccountable one. | Publishing only `B` (the user cannot see whether it ever binds). |
| D5.24 | **The report path is NEVER-RAISES, and a broken report NEVER fails the consumer run.** The writer wraps every section builder and every DB read; a failed section renders `SECTION_UNAVAILABLE(<error class>)` and the run continues with `outcome=SUCCEEDED` + a counted `report_sections_failed` internal counter (in `engine_runs.error_digest`, never a metrics family — D5.13). | The POK recorder's double containment is the house precedent (`daemon/services/pok_injection.py:690-706` — per-row `try/except` + a WARNING, verified in P4's work). The alternative — a report failure aborting the consumer — turns an observability defect into an autonomy outage. | Letting a section exception propagate (a failed report must never stop the escalation path — C4's "escalation NEVER throttled"). |
| D5.25 | **The artifact retention is N = 168, stated in TIME, with a per-artifact size budget — SUPERSEDING "keep-last-30".** At the hourly cadence N=168 ≈ **7 days**; N=30 ≈ **30 hours**, which does **not** cover the 12 h consumer backoff **plus** a human read window — and the artifact IS the front door's only read payload (D5.10), so a 30-hour retention truncates the very thing the report exists to deliver. **The artifact is still NOT the ledger** (the ledger is the board items + `engine_runs`). | **AMD-9 (F.2) — SUPERSEDES the prior "keep-last-30" body**, which `decisions.md` had marked "not a ruling". At the hourly cadence keep-last-30 retains ≈ 30 hours. A per-artifact **size budget** accompanies the count. | Keep-last-30 (the prior body — 30 hours is shorter than the 12 h backoff plus a human read); retention expressed as a bare count with no time meaning (the count alone does not tell a reader how long the front door's only payload survives). |

### 3.1 The artifact's section order — brief C14's list, verbatim and complete

> **THIS TABLE IS NOW A MIRROR.** The canonical spine is **P2's D2.1** ("THE REPORT CONTRACT IS AN
> ORDERED SPINE OF EIGHT SECTIONS, and the order is FIXED" — `phase2-plan.md` §3); P2's D2.1 states
> the same rationale for the order ("the registry is first because it is the section that explains why
> the other sections look wrong"). This table is kept as the working record that produced P2's, and
> is re-checked against it; **where the two differ, P2 wins.** The rows below are unchanged.

The developer writes these in this order; a section that cannot be produced renders
`UNMEASURABLE(<reason>)` **in place** (never omitted — an absent section reads as "not applicable", which
is a different claim).

| # | Section | Source | Form |
|---|---|---|---|
| 1 | **The DARK-SWITCH REGISTRY** | P1 (`dark-switch-registry.md`) | Per entry: live value (with the per-type read method named), what it would enable, what it costs to turn on, what depends on it, **subtype** (the SEVEN: S-OFF · S-UNREACHABLE · S-UNCALLED · S-DEGENERATE · S-UNSHIPPED · S-SET-BUT-SOURCELESS · S-UNPERSISTED — note E3 re-types ONE INSTANCE out of S-UNSHIPPED into S-SET-BUT-SOURCELESS; the **subtype vocabulary keeps all seven**, only the eighth instance's typing moves), plus `switches_off_count` and `gated_mechanisms_disabled_fraction` (denominator = mechanisms that HAVE a gate). |
| 2 | **The census, with its accuracy statement** | P1 | Every count as `(value, method, coverage, timestamp)`; the FOUR-method disagreement stated; the `(source_kind, source_id)` dedup key; `"stopped" ≠ dead` / ARMED ONE-SHOT named. |
| 3 | **The two mandated signals** | P4 (+ P1) | STALENESS two legs (`last_verified` coverage LIVE; gate `verify_count` DARK until `semantic_enforcement` ON); CAPTURE ADMISSION (reachability denominator + ineligible bucket). |
| 4 | **Lane-hours (ROUGH) and tokens (M1)** | P3 | Lane-hours with the `320 task rows / 6,457 instances` coverage caveat attached to the VALUE; tokens from M1, or `UNMEASURABLE` honestly if M1 is judged out of v1. |
| 5 | **The false-dark labels emitted** | P3/P4 | S1–S6 + census FD-1..7 as **labels on the values they qualify**, not as prose commentary. |
| 6 | **The consolidation map** | P1 | Every surface with one of four placements: ABSORBED / COORDINATED / UNTOUCHED / RETIRE, each with its reason. |
| 7 | **The posture line** | this phase | `own_posture` · `door_state` (D5.12's verbatim wording) · `source_per_signal`. |
| 8 | **`proposed_actions[]`** | this phase | Per action: `id`, `group_id`, `depends_on` (same-group only), title, body-ref — **data only, no executable handle** (G5.15). |

Also carried (brief C14's "carries (in order)" is the spine; these ride as labelled blocks, not as new
spine entries): the threshold publish (**D5.23 — P5's**), the six-budget delivered-vs-exists table
(**D5.21 → P2's D2.12**), the carrier enum (**D5.22 → P2's D2.1**), the `D-BY-PROOF` labels
(**D5.20 → P2's D2.10**), and the SEVEN slots + CUT LIST (**D5.18 → P2's D5.18**).

---

## 4. Task decomposition

| ID | Task | Outcome | Files / anchors |
|---|---|---|---|
| T5.1 | **The report writer + artifact layout.** One module that assembles the ordered sections, renders HTML + JSON, applies the secret-free writer discipline, writes under `<data_dir>/reports/learning-engine/`, and applies keep-last-N with **N = 168** (AMD-9 — ≈ 7 days at the hourly cadence; the prior N=30 ≈ 30 hours is SUPERSEDED because it does not cover the 12 h backoff plus a human read window), with a per-artifact size budget. Every section builder is independently guarded (D5.24). **LEG (the one-token change, D5.1):** extend the daemon-injected `reports` root's `allowed_extensions` from `["html"]` to `["html", "json"]` at `daemon/api.py:483-489` (the idempotent-injection semantics unchanged) — without it the consumer's read route 404s. | A portable artifact whose sections match brief C14's order and whose every number carries its coverage. | new module under `daemon/services/` · `daemon/api.py:485` (the `reports` root) · `daemon/services/live_views.py:176` (`MAX_SERVED_BYTES`) |
| T5.2 | **`proposed_actions[]` + the batcher.** The action shape as a **typed data contract** (D5.26): `group_id: str`, `depends_on: list[group_id]` (same-group only), default one action per group. The FIFO packer under ≤8 reports / ≤40 actions that **never splits a group**; the oversized-group path (pulled at assembly, escalated with reason `group_exceeds_batch_cap`, dedup per report, counted `oversized_groups_total`) — never chunked, never cap-exceeded, never head-blocking. **Assembly-time validation, each a HARD rejection:** group closure (every `depends_on` id exists in the same group), acyclicity, and cross-group rejection. **The ≤8-reports cap is exercised INDEPENDENTLY of the ≤40-action cap** — a separate fixture with 8 reports of 1 action each (the action cap cannot trigger) proves the REPORT cap alone bounds a batch. | Batch atomicity with starvation impossible and half-execution impossible; the two caps are separately falsifiable. | D5.26 · brief C5 · `daemon/services/board_service.py:136-200` (the board's own title/body caps) |
| T5.3 | **The `learning-engine-report` job + the PENDING board items.** ONE `JobSpec` (hourly, `DB_OFFLOAD`, `kill_switch_key="ENSEMBLE_LEARNING_ENGINE_ENABLED"`) whose executor builds the artifact (T5.1/T5.2) and lands **one item per ACTION GROUP**: `BoardService.create_item(created_by_instance="daemon:learning-engine", tags=[batch_tag, group_id, ...], priority=..., body_md=<bounded detail + artifact path>)`. Created at REPORT time, never at consume time (D5.4/D5.4a). The **disposition is a TYPED VALUE on the item** (D5.26): `status` ∈ {`done`, `failed`} — **never PARTIAL** — plus a `failure_note` and a `requeue_marker`, with the group's `retry_count`/`retry_cap=2` carried so a mid-group failure **re-queues the WHOLE GROUP** and the cap is assertable. | Delivery never throttled by the consumer's 12 h backoff; one item per group; a half-executed group is impossible. | D5.4 · D5.4a · **D5.26 (the typed disposition + retry cap)** · `daemon/services/board_service.py:136-200` (the create signature) |
| T5.4 | **The `learning-engine-consumer` job + executor + the four-case gate.** Hourly `IntervalTrigger`, `concurrency_class="DB_OFFLOAD"`, `max_runtime_s` = the **gate-evaluation budget** (read the clock, evaluate the four cases, enqueue), `timeout_policy="cancel"` (AMD-6: **no wait** — the engine tick is never held), `kill_switch_key="ENSEMBLE_LEARNING_ENGINE_ENABLED"` (D5.16). **The executor NEVER waits for the ari**: it evaluates the gate, enqueues, and returns. `extend_ceiling_seconds` is **not consulted** — the extend path exists only for a held dispatch, and there is none. The executor resolves the four cases (D5.5), enqueues one ari job on `system_background_queue` via the blueprint precedent, and records the run so `engine_runs.finished_at` is the **RECEIPT** — never the clock (the clock reads `MAX(task.completed_at)`, D5.6). | One ari spawn per ≥12 h, termination-anchored, single-flight. | `daemon/services/engine/spec.py:191` (`IntervalTrigger`), `:276` (`concurrency_class`), `:281` (`kill_switch_key`) · `daemon/services/blueprint_job_helper.py:77-99` · `daemon/repositories/job_queue/models.py:195`, `:224-236` |
| T5.5 | **The disposition join.** Read the batch's board items by tag, roll up per group, map to `DONE` / `FAILED(+note)` / `PENDING`, and emit `DISPOSITION_UNREADABLE(joins_or_overflow)` past the 200-group limit (D5.9). No PARTIAL. | Closure is MEASURED (a join), not asserted. | `daemon/services/board_service.py:314-425` (list, `has_more`, `applied_limit`) · `daemon/tools/board_tools.py:149-186` |
| T5.6 | **The single front-door read.** The artifact JSON is the one payload: pending set + ledger rollup + the ordered sections. | Brief C14's one call. | T5.1's JSON |
| T5.7 | **RENDERS P2's posture module into the artifact** (P2 owns the construction: P2 T2.7 "The posture line" + P2's D5.11 + D5.12). P5 reads P2's three labelled facts — `own_posture` from `describe_use_engine_flags`, `door_state` in P2's verbatim corrected wording, `source_per_signal` per mandated signal — and renders them into the artifact's posture block. **P5 does not construct the wording.** | The report states its own posture truthfully in all three postures, using P2's canonical text verbatim (a drift between P2's wording and P5's render is the defect this split prevents). | P2 T2.7 + P2 D5.11/D5.12 (canonical) · `daemon/services/engine/boot.py:246-280` (the flag read P5 supplies) · `daemon/routers/metrics.py:213-218` · `daemon/services/metrics_query/provider.py:119-132` |
| T5.8 | **RENDERS P2's seven-slot table + CUT LIST into the artifact** (P2 owns the construction: P2 T2.4 + P2 D5.18, with the literal `TO FILL` markers per P2 D2.7 and the `superseded_proposals[]` rule per P2 D2.8). P5 renders the seven rows and the cut table exactly as P2 declares them — **P5 constructs no slot and no marker.** | Reconcile-on-relay ready, with the markers verbatim (a P5-authored slot would silently become a second authority). | P2 T2.4 + P2 D5.18/D2.7/D2.8 (canonical) |
| T5.9 | **The two mandated signals + the false-dark label set — RENDERING P2's rows VERBATIM.** STALENESS two legs; CAPTURE ADMISSION five columns (`attempted · admitted · refused_by_reason · ineligible · unknown`); the label lifecycle (a lookup, never free text). **Every coverage value is rendered as P2 produced it — VERBATIM, with no re-derivation and no re-computation**: a carrier below the coverage floor renders `UNKNOWN-BY-COVERAGE(value, floor, method)` exactly as P2 emitted it, and a cannot-derive carrier renders `UNKNOWN`. **P5 re-derives nothing.** | The report's coverage verdicts are byte-identical to the receipt's, so the two surfaces cannot disagree. | P2 D2.15 (the rendering) · P2 D2.5 · P2 D2.4 · P4 D4.14 + T4.8 (the computation) · brief C9 |
| T5.10 | **RENDERS P2's six-budget table, P2's carrier-enum riding block, and P2's classifier verdict labels into the artifact** (P2 owns the construction: P2 T2.6 "The six-budget table" + P2 D2.12 for the budgets; P2 D2.1's riding block for the carrier enum; P2 D2.10 + P2 T2.5 for the `D-BY-PROOF` / `D-UNKNOWN` verdict and its evidence-refusal harness). P5 renders the delivered-vs-exists table **without a cut-set**, the carrier enum as P2 declares it, and the classifier's verdict verbatim — **P5 classifies nothing and labels nothing on its own.** | Delivered-vs-exists per carrier, no cut-set claimed, D labelled as proof by P2's classifier rather than by P5's prose. | P2 T2.5 + T2.6 + P2 D2.1/D2.10/D2.12 (canonical) · P4 D4.7 (the classifier's evidence input) · P4's T4.5 carrier module (the enum's content) |
| T5.11 | **The threshold publish** (D5.23) + the consolidation-map render (four placements: ABSORBED / COORDINATED / UNTOUCHED / RETIRE). | The user can see the throttle and the placements. | P3's gate `B` · P1's `consolidation-map.md` |
| T5.12 | **The Ari prompt duty — via the DB-versioned prompt lane, NEVER a file write.** The consumer's prompt addition is submitted as a prompt-version DRAFT (`POST /api/prompts/versions` → `submit` → HUMAN-SESSION-ONLY `approve`) and selected by tag. | The duty is discharged without violating prompt immutability or the prompt-artifact baseline. | §11.5 · `daemon/routers/prompts.py:801-828` (`create_version`), `:700-735` (`submit`/`retract`), `:616-663` (`approve`/`reject`), `:828-867` (`selections`) · `daemon/tools/prompt_artifacts.py:265-300` (runtime writes REFUSED) |
| T5.13 | **The staged release + staged verification** (§12). Stage only: slot derived LIVE at stage time, dormant disclosure, delta-only rollback adjudication, **NO promote**, no `current` flip, no `state.json` promote fields, no `systemctl`, no live-DB mutation. | A stageable artifact with an honest dormancy note. | `scripts/upgrade/stage.sh` (the payload builder) · `scripts/upgrade/promote.sh` (NOT run) |
| T5.14 | **The P5 pack — `test/packs/learning_engine_delivery_unit_test.sh`.** One pack carrying this phase's gates: the three specs registered and visible (G5.17), the counting spy (G5.18), the pairwise-disjoint first-tick windows (G5.19), the tick-time getter (G5.20), `set_executor_and_seed` uncalled (G5.21), fail-soft boot (G5.22), the single-write-path pin (G5.23), **AMD-3's in-process shadow-off attachment proof (G5.24)**, and **the door-off test pack (G5.25)**, **the staged-boot smoke fences (G5.26)**, **the plan-set id-census (G5.27 — `scripts/audit/plan_set_id_census.py` + its OWN pack `test/packs/learning_engine_id_census_unit_test.sh`, T5.15; this pack asserts that pack is registered and green)**, **the pointer-integrity check (G5.28 — `scripts/audit/plan_pointer_check.py` + its own pack, T5.16)**; plus the consumer gate's five cases incl. the dead-letter fail-open (G5.6), batch atomicity's five assertions (G5.5), and the ari prompt duty riding the DB lane (G5.10). | Every P5 gate is mechanically enforced — including the two that were prose-only before this round (G5.24, G5.25). | `test/packs/` (the house pack convention) |
| T5.15 | **The plan-set id-census script + its pack (G5.27).** `scripts/audit/plan_set_id_census.py` + `test/packs/learning_engine_id_census_unit_test.sh`. The script takes a directory, parses the **SEVEN row-bearing documents** (`phase1..5-plan.md` + `decisions.md` + **`plan-overview.md`**) **TABLE ROWS ONLY — lines beginning with `\|`, never file-wide prose** — and treats a row as an id row when its FIRST cell, after stripping `**` and backticks, yields **EVERY id token by SEARCH (not fullmatch)** matching **THE ID GRAMMAR:** `D\d+\.\d+[a-z]?` · `D\.\d+[a-z]?` · `T\d+\.\d+` · `G\d+\.\d+` · `R\d+\.\d+` · `AC\d+` · `AMD-\d+` · `E\d+\.\d+` · `C\d+` · `R\d+` · `E\d+`; **`P\d+` is a LABEL family** (phase labels that legitimately recur as rows in ownership tables) — classified `label`, EXCLUDED from exactly-once, the classification PRINTED. Three findings, each a count that must be zero: **duplicate** (one id, two rows IN THE SAME TABLE — or rows in TWO PHASE BODIES; a table = a contiguous run of `\|` rows under one header; the body/ledger pair and a T-id's task-row + effort-row are sanctioned, different tables), **fused** (one table row carrying the UNESCAPED `\|\|` glue token — the `A … \|\| B …` shape; a bare id in a NON-first cell is a reference column, NOT a fusion), **orphan** (a grammar-matching token with NO parseable row AND no resolution — resolution is a HEADING definition (`### D.8 …`: `decisions.md`'s open-decisions register defines `D.1`–`D.11` as headings, not rows) or an external reference form (`Brief C16` — a brief correction cited by number; the brief's own rows are outside the six files); every resolution is classified `heading` / `external` and PRINTED). Exit 0 only when all three are zero. **EXPECTED ON THE FIRST RUN (named, so the adjudication is no surprise):** phase5 §15.3's relocation POINTER rows — ten `D5.x` ids whose BODY lives in P2 and whose pointer row stays in phase5 — are classified `pointer`, PRINTED; they are the ONE sanctioned cross-body exception, never silently dropped. **THE FIRST RUN'S FINDINGS ARE ADJUDICATED IN THIS TASK** — a row is added, or the family is classified `label` with the reason printed; a finding is never silenced by an unexplained allowlist. **NEGATIVE FIXTURES (the pack asserts each ⇒ RED):** (1) a deliberately FUSED row — a first cell naming TWO ids glued by `+` ⇒ `fused` (the `,` and `\|\|` glue forms are fixture-asserted too; an UNDECLARED fusion is RED, a declared one is PRINTED — the five `decisions:226`–`:250` + four `phase1:286`–`:291` cells are the declared set); (2) a DUPLICATED id — the same id as a row TWICE in one fixture table ⇒ `duplicate`; (3) a MISSING row — an id referenced in a fixture file's prose with no row anywhere in the fixture set ⇒ `orphan`. **THE SCOPING FIXTURE (⇒ GREEN, ASSERTED):** a NON-table line carrying `\|\|` inside a QUOTED token — the exact `decisions.md` closing-note case ('any fused `\|\|` row') — must NOT trip the fusion check; a file-wide `\|\|` scan would be RED forever. Fixtures live in a `mktemp -d` directory, NEVER the real plan set. **THE DECLARED PAIRING LIST (G5.27; arch §5.3, ratified):** the carve-out is the LIST, never a blanket exception — (a) body↔ledger pairs, (b) task↔effort rows, (c) the TEN §15.3 pointer ids **declared BY ID** (`D5.3`, `D5.10`–`D5.12`, `D5.17`–`D5.22`; disposition: **ON the list** — a decision restated by pointer in a later phase after relocation, **PER-ID expected counts** — **5** for `D5.3`/`D5.10`/`D5.11`/`D5.12`/`D5.17`/`D5.18` (phase2 §3 · phase2 §11.1 · phase5 §3 · phase5 §15.3 · the clause-(a) ledger row) and **4** for `D5.19`–`D5.22` (NO phase2 §3 body row — G2.13's §11.1 mapping; the fourth is the FUSED Part C cell `decisions:246`), every span a declared restatement). The script asserts BOTH: every multi-table id is ON the list; **no id at 3+ tables except the ten** (their per-id counts above); **and (iii) each of the ten is at or BELOW its expected count** — a sixth-position row on a named id (or a fifth on `D5.19`–`D5.22`) is RED — any other id at 3+ is RED. **THE SUPERSEDED-COUNT SWEEP (G5.27):** prose-scoped over the **TEN documents** (incl. `plan-overview.md`), vocabulary as stated in G5.27 — `2[01][\s\-]?labels?` (space/plural/hyphen; the hyphen-only probe is a FALSE CLEAN — 0 hits here vs 8 real), `19\s+(?:table\s+)?rows`, the `EIGHT … LLM-call sites` form, the four-invoke-site phrasing, and the excluded-count restatement (`other 11 sites` — subject-scoped to the exclusion claim; the patterns are stated in G5.27); every hit must carry a SUPERSEDED / `prior` marker or be RED; `eight sites` / `NINE carriers` / `N=30` are EXCLUDED with reasons — **and the exclusions are FIXTURE-ASSERTED: a row reading 'eight sites missed' (the injector census) must NOT be caught; a row reading 'NINE carriers' (the brief's own input claim) must NOT be caught.** **Fixtures: the space form AND the hyphen form must BOTH be caught.** **RECORDED BASELINE — AS-OF, A RECORD NEVER A MAINTAINED COUNT** (a prototype reading, 2026-12-03 at `bda024223`; the earlier 71/452/328 at `4663eb36` is SUPERSEDED in turn; **THE INSTRUMENT'S LIVE OUTPUT IS THE AUTHORITY FOR EVERY COUNT — its run at `4ed4e1180` reports `tables=78 · id_rows=517 · distinct_ids=335 · duplicates=0 · fused_declared=9 · fused_undeclared=0 · orphans=0 · VERDICT: PASS`; the delta from the prototype is the two readers' table/row segmentation, not a content change**):** the prototype read **83 tables · 489 first-cell id rows · 328 distinct ids · 23 P-label rows (excluded) · same-table duplicates 0 · **0 UNDECLARED fused · 9 DECLARED fused first cells** (5 same-decision `decisions:226`/`:231`/`:232`/`:246`/`:250` + 4 requirement-group `phase1:285`/`:286`/`:287`/`:290`) · **881 table rows · 314 first+non-first-id rows · 0 two-pure-id rows · 0 `\|\|` rows** · the ten relocated ids at 5×6 / 4×4 · 0 other ids at 3+** · 12 heading/external resolutions (`D.1`–`D.11` headings; `R10` external) · **1 orphan in the FIRST run — ADJUDICATED as a STALE ID (0 orphans now):** the brief defines `C1–C16`; the set had carried a range tail and an illustrative example naming one id BEYOND that range — both fixed (the range now ends at `C16`; the example cites `C16`, a real id with a row). **The rule that made this safe: an id beyond the brief's range is NEVER invented — it is either a real row, an external home, or a defect to fix.**. **The auditor's independent census (a different method) read ≈482 id rows / ≈358 ids / 10 ids in 3+ tables** — the DELTA is the GRAMMAR'S FAMILY AND RESOLUTION CLASSES (the `P\d+` label family excluded; heading-defined ids excluded from the row count); BOTH figures are SUPERSEDED by the script's first run, which is authoritative. **REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **G5.27 asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**. | The census is the DURABLE replacement for every prose "every id exactly once" claim and for recorded line counts (plan-overview §5); its first run covers the FINAL set. | `scripts/audit/plan_set_id_census.py` · `test/packs/learning_engine_id_census_unit_test.sh` · `.agents/tester/PACKS.md` · the seven row-bearing documents + the three `_` inputs |
| T5.16 | **The pointer-integrity script + its pack (G5.28).** `scripts/audit/plan_pointer_check.py` + `test/packs/learning_engine_pointer_check_unit_test.sh`. Extracts every `(file, line, quote)` triple from `architecture-recommendation.md` §5.1's landing table (cell shape: a file path, `:NN`, an em-dash, then the quote; semicolon-separated within a row — **38 at writing**) and asserts each cited line contains its quote, printing the triple + the line's actual first 60 characters on a miss. **NEGATIVE FIXTURES (each ⇒ RED):** a pointer whose line shifted by one; a quote edited to a non-substring; a pointer to a missing file or an out-of-range line. **POSITIVE FIXTURE (⇒ GREEN):** a triple whose line holds the quote. Fixtures in `mktemp -d`, never the real documents. **RE-RUN ON EVERY CHANGE** — the P5 pack's re-run list carries it. **REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **G5.28 asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**. | The landing table has regressed twice; a CHECKED pointer replaces a CLAIMED one. | `scripts/audit/plan_pointer_check.py` · `test/packs/learning_engine_pointer_check_unit_test.sh` · `.agents/tester/PACKS.md` · `architecture-recommendation.md` §5.1 |

---

## 5. Effort

| Task | Estimate | Basis |
|---|---|---|
| T5.1 | **M–L** | Nine-ish section builders, each independently guarded, plus the secret-free writer assertion and the JSON/HTML dual render. The volume is the sections, not the mechanism. |
| T5.2 | **M** | Packer + oversized-group path + dedup counter. The atomicity RULES are prescribed (C5); the risk is an off-by-one at the `>40` boundary. |
| T5.3 | **M** | The report job's registration + one `create_item` call per group, tags at create time (immutable after), body bounded. The registration is mechanical; the group-per-item discipline is the part a reviewer checks. |
| T5.4 | **L** | The four-case gate + the **recorded set-once clock read** (D5.6/AMD-6 — no wait, no extend) + single-flight + the run-record discipline. This is the phase's real risk surface (R5.2). |
| T5.5 | **M** | Tag-filtered read + per-group rollup + the 200-group overflow path. |
| T5.6 | **S** | A payload shape folded into T5.1's JSON. |
| T5.7 | **S** | A READ of P2's posture module plus its render into the artifact — no wording to author (the construction cost moved to P2 T2.7). |
| T5.8 | **S** | A READ of P2's seven-slot table + cut list plus its render. No research, no row authoring (C10's discipline now lives in P2 T2.4). |
| T5.9 | **S** | A READ of P2's two-signal shapes + closed label set, plus their render. The signal/label AUTHORING cost moved to P2 T2.2/T2.3. |
| T5.10 | **S** | Render P2's budget table + classifier verdicts + carrier enum. No classification, no labelling (P2 T2.5/T2.6). |
| T5.11 | **S** | Render two shapes. |
| T5.12 | **S** | One prompt draft submitted through the API; the approval is a human session's, not this lane's. |
| T5.13 | **S–M** | Stage + verify; the promote ceremony is out of scope. |
| T5.14 | **M** | One pack carrying every P5 gate — incl. the two that were prose-only (G5.24, G5.25) and the staged-boot fences (G5.26). |
| T5.15 | **S** | A stdlib-only parser (table rows · the id grammar · three findings) + a pack with three negative fixtures and the scoping fixture; the first run's findings are adjudicated in-task. |
| T5.16 | **S** | A 38-triple extractor + substring assertions + three negative and one positive fixture; re-run on every change. |

**Total: ~2.5–3 developer-weeks.** Sized for one developer instance, sequenced last in the program
(P5 depends on all four).

---

## 6. Fences that constrain the design

1. **No settings flip, no family registration, no door edit, no FE edit** (D5.13, D5.14). The
   program's single family +1 is P3's.
2. **Zero new SQL tables.** P5 adds none. The disposition is a JOIN (D5.8); the fallback table is
   triggered only by D5.9's measured 200-group overflow, and it carries its own migration file when
   triggered.
3. **No bare number, ever** (D5.3). Every value is `(value, method, coverage, timestamp)` or
   `UNMEASURABLE`.
4. **Delivery is never throttled.** The 12 h clock gates the CONSUMER only; the escalation path is not
   throttled; a report lands as a PENDING board item at report time (brief C4).
5. **One board item per ACTION GROUP.** Never per action. Never split. Oversized ⇒ escalated, never
   chunked (brief C5).
6. **The report proposes; it never acts.** No daemon action, no tool call, no job dispatch from the
   report's own content — `proposed_actions[]` is a list, not a command (brief C14).
7. **Secret-free by construction** (D5.17) — asserted at the writer, not redacted at render.
8. **Never-raises** (D5.24). A broken section degrades; a broken report never fails the consumer.
9. **DORMANT.** Nothing here executes until the engine-arc flag flip (brief C2). The report is a file
   that does not exist yet; the board has no learning-engine items; `engine_runs` carries
   `SKIPPED_SHADOW` rows.
10. **NO promote** (§12). Stage only.

---

## 7. Dependencies

- **On P1:** the dark-switch registry (with the re-typed `limits.metrics_enabled` row per D5.12), the
  surface census in its `(value, method, coverage, timestamp)` form, and the consolidation map in its
  four placements.
- **On P2:** the `JobSpec` registration seam and `engine_runs`. Verified API: `registry.aregister(spec)
  -> int` (`daemon/services/engine/registry.py:176-188`), `register(spec) -> int` (`:191-210`, sync,
  pre-loop only), `set_executor(job_id, fn)` (`daemon/services/engine/engine.py:275-277`),
  `set_executor_and_seed` (`:278-280` — the no-op alias brief C3 warns about), `IntervalTrigger`
  (`daemon/services/engine/spec.py:191`), boot wiring precedent `daemon/api.py:4269-4310`
  (`aregister` at `:4274`, executor at `:4303`).
- **On P3:** the M1 rows, the lane rollup, the threshold key (its live value `B`), and the single
  family the program registers.
- **On P4:** the receipt read (CAPTURE ADMISSION), the carrier enum data module, the `D-BY-PROOF`
  classifier, and the arbitration gap's write-up (the report's headline).
- **On the board surface:** `create_item` / `update_item(note=...)` / `list_items(with_notes=...)` and
  its 200-cap.
- **On the `reports` live-view root:** daemon-injected at `daemon/api.py:485`.

---

## 8. Parallelism & coordination

| With | Overlap | Shared surface | Mechanism |
|---|---|---|---|
| **P1** | Full | The registry / census / consolidation content P5 renders | P1 authors; P5 renders. Disjoint files. |
| **P3** | Partial | The family census (P3 owns the single +1) and the threshold `B` | P5 adds no family; P5 reads `B`. |
| **P4** | Partial | The receipt read + `D-BY-PROOF` + the arbitration headline | P5 renders; P4 authors. |
| **Lane `edc5eca8`** ("POK Injection Ledger Readiness Audit") | None directly | `pok_write_gate_ledger` — **P4 owns that ALTER**; P5 renders the C/D split the audit's verdict enables | P4 coordinates (§8.1a of `phase4-plan.md`); P5's report publishes only AFTER P4's §8.1(a) verdict is recorded. |
| **Lane `31e4523e`** ("Snapshot Metric Substrate") | **BLOCKED on naming** | The metrics family names — **FIXED AS FINAL by that lane** | P3 contacts it FIRST (§8.1 of `phase3-plan.md`); P5 registers nothing and therefore adds no naming surface (§8.2). |

### 8.1 P5's own coordination posture

P5 is the phase least entangled with the two cross-lane collisions, and says so explicitly rather than
inheriting a risk it does not carry:

- **With `edc5eca8` (the shared ledger):** P5 touches `pok_write_gate_ledger` **only as a reader**
  through P4's receipt view. P5 lands **no DDL** on that table. The one dependency is ordering: the
  report's C/D split is published after the audit's readiness verdict is recorded (P4 §8.1a's G4.10).
- **With `31e4523e` (family naming, FIXED AS FINAL):** P5 registers **zero** families (D5.13) and
  publishes **zero** series. It consumes P3's single family's published value. There is therefore **no
  P5 naming surface** to negotiate — which is a deliberate simplification, not an omission.

### 8.2 If a report-delivery family is ever wanted (NAMED, NOT v1)

Recorded so a later lane does not silently open a second naming scheme: a report-delivery family would
be **COORDINATED with lane `31e4523e` — not independently chosen**, would ride the SAME negotiation as
P3's cost family, would register through `register_family_metric` + `register_pull_adapter` (D5.14),
would need one roster row (`daemon/services/metrics_query/roster.py:13-16` — "one `chart_role` kwarg at
registration + one row here — no door edit, no FE edit") and one adjudication verdict entry, and would
move the census pin by exactly +1 **in its own program**, not this one. **v1 emits no such family**:
the artifact already carries delivery facts, and a second +1 in the same program would make the pin
ambiguous (D5.13).

---

## 9. Risks / mitigations

| ID | Risk | Severity | Mitigation |
|---|---|---|---|
| R5.1 | **The report prints a bare number** — a zero for a dark leg, or lane-hours without its coverage — and the whole artifact becomes an S4/S5 false-green factory. | **HIGH** | D5.3's render shape is asserted by G5.4; every section builder must accept and emit `(value, method, coverage, timestamp)`; `UNMEASURABLE` is a first-class token, not a fallback string. |
| R5.2 | **The consumer double-spawns.** Two ari instances consume the same batch — the exact "never two in flight" violation brief C4 forbids. | **HIGH** | Three independent guards (D5.5/D5.7): the engine job's single-flight lock (`daemon/services/engine/locks.py:33-41`), the queue's structural `concurrency_limit=1`, and the RUNNING-consumer-ari gate check inside the executor. G5.6 proves it with a race fixture. |
| R5.3 | **The 12 h clock becomes unreset-able** — the prior run's termination record is missing, so the clock reads as "never terminated". | **HIGH** | **AMENDED (AMD-6): the prior mechanism (`finished_at IS NULL` on the engine run) is OBSOLETE AND IMPOSSIBLE** — a cancelled dispatch leaves **NO ROW**, and the one write path never writes a NULL `finished_at` (`daemon/services/engine/state.py:141-159`; the column is nullable at `daemon/repositories/engine/models.py:378-380`). The clock is now the **recorded set-once `MAX(task.completed_at)`** (D5.6), which is restart-durable, so the record cannot be lost by a restart. The mitigation is now the **fail-open dead-letter branch** (D5.5 case (i)): no completion timestamp AND no running consumer ⇒ **delivery proceeds with a COUNTED event** — never a permanently throttled consumer — plus D5.7's RUNNING-consumer / non-terminal-queue guard against a restart-wedged queue head. G5.6 carries the **restart-mid-flight** fixture. |
| R5.4 | **The report leaks a secret** — a connection string, a key shaped like the ones that already leaked twice in this house. | **HIGH** | D5.17: the writer asserts secret-shape absence, not a render-time filter. G5.1 greps the artifact for key-shapes and requires zero hits, and requires the omission FACT to be present where a value was withheld. |
| R5.5 | **The disposition join silently truncates at 200 groups** and the report says "all complete". | MEDIUM | D5.9's measured overflow token + `has_more` from the list (`daemon/services/board_service.py:406-407`). G5.7 asserts the overflow token appears at >200 and that no `has_more=True` page is ever reported as complete. |
| R5.6 | **The batcher splits a group** at the 40-action boundary, producing half-execution. | MEDIUM | D5.2's "never splits a group" + the oversized path. G5.5 asserts a group at 39/40/41 actions: 39 and 40 pack whole, 41 escalates as `group_exceeds_batch_cap` and never splits. |
| R5.7 | **`door_state` is stated in the REVISION-2 form** ("the 503 is unreachable") and the report ships a false claim about its own door. | MEDIUM | D5.12's verbatim required wording is asserted by G5.9 (a text pin on the rendered posture block). |
| R5.8 | **The staged release note confuses "ships inert" with "the payload is absent"** — E3's exact defect, which the probe itself got wrong. | MEDIUM | §12.3's release-note wording rule + G5.12's assertion that the note states dormancy, NOT payload absence, and that the tool-usage payload's status is stated as "ships but carries no data" where it applies. |
| R5.9 | **The Ari prompt duty is discharged by a file write**, silently breaking prompt immutability and the prompt-artifact baseline. | MEDIUM | §11.5 pins the DB-versioned path; `daemon/tools/prompt_artifacts.py:265-300` refuses runtime writes to versioned artifacts (verified). G5.10 asserts no write to `agents/ari/*.md` occurs. |
| R5.10 | **The consumer's wait is cancelled** by a `timeout_policy="cancel"` spec, so `finished_at` never lands and the 12 h clock never resets. | MEDIUM | **SUPERSEDED by AMD-6 — there IS NO WAIT.** The clock reads the recorded set-once `task.completed_at`; `engine_runs.finished_at` is the receipt only; `timeout_policy="cancel"` is now the CORRECT posture (it bounds the gate evaluation). The risk as originally stated cannot occur: no wait ⇒ no cancelled-wait clock. | D5.6's `timeout_policy="extend"` + an explicit `max_runtime_s` sized to the consumer's wall ceiling, with the hard ceiling read from engine config (`execution.py:476-481`, default 30 s when unset — hence the explicit `max_runtime_s`). G5.6 asserts a run that outlives the base timeout ends with a `TIMEOUT_PENDING_EXTEND` fire-time row and a terminal `finished_at`, never a cancellation with NULL. |

---

## 10. Acceptance gates (measurable)

| ID | Gate | Measurement |
|---|---|---|
| G5.1 | **The artifact exists, is ordered, and P5's writer-side secret-free assertion holds.** | The file is written under `<data_dir>/reports/learning-engine/`; its sections appear in **P2's fixed order** (P2's D2.1 spine — P5 renders it, P2 fixes it); a secret-shape scan of P5's own writer output returns **zero** hits; for any withheld value the omission FACT is present (not a blank). **The CONTRACT-side secret-free rule is P2's `G2.7`** ("The secret-free rule holds under a fixture carrying a fake key") — P5 cross-references it and keeps only the writer-side assertion. |
| G5.2 | **Reports land immediately, on their OWN job.** | The `learning-engine-report` job's tick → a PENDING (board `todo`) item exists for each action GROUP within **one tick**, with the batch tag and group id set at create time (tags immutable ⇒ never patched). A fixture that pins the consumer's 12 h window closed proves the report job STILL lands items — the throttle does not reach delivery (D5.4a). |
| G5.3 | **Escalation is never throttled.** | A batch escalated for an oversized group appears with reason `group_exceeds_batch_cap` and `oversized_groups_total` incremented — **without** waiting on the 12 h clock. |
| G5.4 | **No bare numbers; no invented cut-sets — P5 renders, P2's contract decides.** | Every rendered value matches `(value, method, coverage, timestamp)`; an empty leg renders `UNMEASURABLE` (never `0`); the payload contains **no** field claiming which rows a budget cut. **Cross-reference: P2's `G2.1`** ("Every numeric field carries `(value, method, coverage, timestamp)`") is the CONTRACT-side gate — P5's leg is that the renderer emits no bare number. |
| G5.5 | **Batch atomicity — the DATA CONTRACT, asserted.** | (i) Groups of 39 / 40 / 41 actions: 39 and 40 pack WHOLE (never split); 41 is pulled and escalated (`group_exceeds_batch_cap`), never chunked, never cap-exceeded. (ii) **The ≤8-reports cap is exercised INDEPENDENTLY** — a fixture of 8 reports × 1 action each (the action cap cannot fire) proves the report cap alone bounds the batch. (iii) **A MID-GROUP FAILURE RE-QUEUES THE WHOLE GROUP** — the fixture fails one action mid-group and asserts the group's disposition is `status="failed"` + `requeue_marker=True` + `failure_note` set, that **every** action in the group is re-queued, and that **no action is left `done`** (half-execution is impossible). (iv) **The retry cap is a FIELD, not prose**: `retry_count`/`retry_cap=2` — a group that fails twice is NOT re-queued a third time. (v) **Assembly-time invariants are hard rejections**: group closure, acyclicity, and cross-group rejection — a fixture with a cross-group `depends_on` is rejected at assembly, not silently reinterpreted. |
| G5.6 | **The consumer gate, four cases + restart.** | (i) consumer instance RUNNING **or** consumer job in a non-terminal queue state ⇒ skip; **(i-dead-letter) no completion timestamp AND no running consumer ⇒ FAIL OPEN to delivery, with a COUNTED event**; (ii) prior termination `< 12 h` ⇒ skip; (iii) pending empty ⇒ skip; (iv) all clear ⇒ exactly ONE ari enqueue on `system_background_queue`. A race fixture proves two concurrent engine ticks produce one enqueue. **AMENDED (AMD-6): there is NO WAIT, NO EXTEND CEILING and NO RUN ROW TO LEAVE UN-TERMINATED.** The prior clause is struck: the clock is the recorded set-once `MAX(task.completed_at)` (D5.6), the engine tick is never held, and `timeout_policy="cancel"`. The replacement fixture is a **restart-mid-flight fixture**: the prior consumer's task row carries a set-once `completed_at` (restart-durable), the gate resolves against it (D5.6/D5.7), and **no engine run row exists to leave un-terminated** — a cancelled dispatch leaves NO row (the one write path stamps only on a terminal transition, `daemon/services/engine/state.py:141-159`). The dead-letter fixture asserts the **fail-open** branch: no completion timestamp AND no running consumer ⇒ **delivery proceeds** with a COUNTED event. | **THE ROW-SELECTION FIXTURES (B8):** (a) a TOO-WIDE filter (an unrelated ari row inside the window) ⇒ the gate must NOT skip silently — **a skip without a COUNTED event is RED**; (b) a TOO-NARROW filter (ZERO matching rows for a NON-fresh consumer) ⇒ the gate emits a **COUNTED dead-letter event** and FAILS OPEN to delivery, never a silent fail-open and never a permanently throttled consumer; (c) the pinned predicate is asserted on a fixture tree — task rows whose `work_id` joins a **`job_queue_items`** row with **`metadata->>'trigger'='learning-engine-consumer'`** are the ONLY rows the clock reads, and an `agent_id='ari'` row outside that join is IGNORED.
| G5.7 | **The disposition is a join and never a guess.** | A batch of 3 groups (done / failed+note / pending) rolls up to exactly those three dispositions — never `PARTIAL`. At > 200 groups the report emits `DISPOSITION_UNREADABLE(joins_or_overflow)`, and no `has_more=True` page is reported complete. |
| G5.8 | **One front-door read.** | **THROUGH THE ROUTE, NEVER THE FILE ON DISK (the approver's exact criticism — a disk read passes while the real route 404s).** `GET /views/reports/learning-engine/<batch_id>.json` — **the direct lane** (`/{root_name}/{rel_path:path}` under `/views`, `_resolve`, behind the OAuth proxy) — on the test app returns **200** with `application/json` and a body carrying BOTH the pending set and the ledger rollup; a run against the UNAMENDED root (`allowed_extensions=["html"]`) asserts the **uniform 404** as the NEGATIVE case (D5.1/T5.1's leg).
| G5.9 | **The posture line is truthful in all three postures, and `door_state` matches D5.12.** | A dormant fixture, a shadow fixture and a live-shaped fixture each render `own_posture` from real flag values, `door_state` in the verbatim corrected wording, and `source_per_signal` per mandated signal. A text pin asserts the rendered block does **not** contain "unreachable". | **AND THE LABEL ASSERTION (the half D5.16 claims and this gate previously did not carry): the rendered block ALSO contains `ENSEMBLE_LEARNING_ENGINE_ENABLED` as the engine's own label — not a generic 'enabled', not the 'USE_ENGINE family' phrase.**
| G5.10 | **The Ari prompt duty rides the DB lane.** | The prompt change exists as a submitted prompt version awaiting human approval; **no** write to `agents/ari/*.md` occurs (`daemon/tools/prompt_artifacts.py:265-300` refusal exercised). **THE CEREMONY'S PRECONDITION IS ASSERTED HERE:** the sealed-pin red set is EXACTLY the four pre-existing reds named in §11.6's seal checklist — **a ceremony that cannot go green is not a ceremony**, so if the red set differs, the ceremony does not start and the difference is surfaced, never absorbed. |
| G5.11 | **Seven slots + CUT LIST; nothing invented — P5 renders P2's table.** | The rendered metric table has exactly **7** rows with 4 fields each, all marked `TO FILL …` **verbatim from P2's module**; P2's CUT-LIST table renders; no metric name appears that a citable probe finding does not support; M1–M7 are not labelled "the seven". **Cross-reference: P2's `G2.8`** ("The seven slots, the cut list and the markers are exact") is the CONTRACT-side gate; the marker rule itself is P2's D2.7. |
| G5.12 | **The release note does not confuse inert with absent.** | The note states dormancy; where tool-usage artifacts appear, the note says "ships but carries no data" (S-SET-BUT-SOURCELESS), never "the payload is absent". |
| G5.13 | **Stage-only hygiene.** | Slot derived live; no `current` flip; no `state.json` promote-field change; no `systemctl`; no live-DB mutation; no `promote.sh`. |
| G5.14 | **Zero flips, zero families from P5.** | `limits.metrics_enabled` unchanged; no new override rows; `CATALOG_FAMILY_VERDICTS` moves exactly +1 (P3's) and no +2; `tests/unit/metrics/test_metrics_family_adjudication.py` green. |
| G5.15 | **The report proposes; it never acts.** | No field in the artifact triggers a daemon action; a schema assertion pins `proposed_actions[]` to data-only (id, group_id, depends_on, title, body-ref) with no executable handle. |
| G5.16 | **Never-raises.** | A forced section failure renders `SECTION_UNAVAILABLE(<class>)`, increments `report_sections_failed` in `error_digest`, and the consumer run still reaches `SUCCEEDED`; **zero** propagated errors. |
| G5.27 | **THE PLAN-SET ID CENSUS — one row per id, every id exactly once, NO UNDECLARED fused row, NO id without a row.** | **the script T5.15 WRITES** (`scripts/audit/plan_set_id_census.py`) **exits 0** over the **SEVEN row-bearing documents** (the five phase documents + `decisions.md` + **`plan-overview.md`** — its counts are counts), with the three `_`-prefixed INPUT files parsed for orphan resolution — **EVERY register inside them included** (the AMD register, the corrections record, the errata rows `E1–E8`, the finding rows `E2.1–E2.6`, the brief rows `C1–C16`): **one row per id**; **every id exactly once PER TABLE** (a table = a contiguous run of `\|` rows under one header; the ONLY sanctioned cross-file repeat is the body/ledger pair — a D-id's row in its phase body AND in `decisions.md`; a T-id's task row and effort row are two tables; an id that is a row in TWO PHASE BODIES, or twice in one table, is RED — the ONE sanctioned cross-body exception being phase5 §15.3's relocation POINTER rows, classified `pointer` and PRINTED); **THE DECLARED PAIRING LIST (ratified — arch §5.3) — per-table exactly-once alone cannot tell a sanctioned pair from a copy-paste error, so the gate carries the LIST of every id that MAY appear in more than one table:** (a) **the body↔ledger pairs** (every D-id: its phase §3 row + its `decisions.md` Part C row), (b) **the task↔effort rows** (every T-id: §4 + §5), (c) **the §15.3 pointer rows, DECLARED BY ID** — `D5.3`, `D5.10`, `D5.11`, `D5.12`, `D5.17`, `D5.18`, `D5.19`, `D5.20`, `D5.21`, `D5.22`; (d) **the FUSED FIRST CELLS, DECLARED BY CELL** — five SAME-DECISION fusions in the register (`decisions:226` `D2.1` + `D5.22` · `:231` `D2.10` + `D5.20` · `:232` `D2.13` + `D4.11` · `:246` `D2.4` + `D2.5` + `D5.19` · `:250` `D2.12` + `D5.21`) and four REQUIREMENT-GROUP rows in phase1 (**`:285`** `R1/R2/R3` + T1.2/T1.3 · **`:286`** `R4/R5/R6` + T1.4/T1.5/T1.6 · **`:287`** `R7` + T1.7 · **`:290`** ‘Accuracy emitter + metrics’ + T1.10/T1.11) — **all NINE DECLARED, each id counted once per row it appears in**. **DISPOSITION OF THE TEN (decided 2026-12-03): ON THE LIST, with the stated reason — a decision RESTATED BY POINTER in a later phase after relocation (P5→P2); each has a **PER-ID EXPECTED COUNT, declared here** — **FIVE positions for `D5.3`, `D5.10`, `D5.11`, `D5.12`, `D5.17`, `D5.18`** (phase2 §3's BODY row · phase2 §11.1's relocated-id register · phase5 §3's pointer row · phase5 §15.3's pointer register · the `decisions.md` Part C row, sanctioned under clause (a)), and **FOUR positions for `D5.19`, `D5.20`, `D5.21`, `D5.22`** — **they have NO phase2 §3 body row** (G2.13: four as an explicit §11.1 mapping to their new home), so their four are phase2 §11.1 · phase5 §3 · phase5 §15.3 · the **FUSED** Part C first cell (`decisions:246` = `D2.4` + `D2.5` + `D5.19`; a fused cell counts ONE position for EACH id it names). **The set is NOT uniform — a uniform count is FALSE for four of them.** Every span is a DECLARED restatement, never a second body.** **THE TWO ASSERTIONS:** **(i) every multi-table id is ON the list** — a multi-table id NOT on the list is a DEFECT, not a pass; **(ii) no id appears as a row in 3+ tables EXCEPT the ten declared by id above** (their expected counts are the per-id table above); any OTHER id at 3+ is RED; **(iii) FOR EACH OF THE TEN, its position count is ≤ its EXPECTED count** — a SIXTH-position row on a named id (or a FIFTH on `D5.19`–`D5.22`) is RED; without (iii), (ii) exempts the ten from any upper bound and a ten-id row added to a sixth table would pass BOTH assertions. **every referenced id has a parseable row OR a resolution** — a HEADING definition (`decisions.md`'s open-decisions register defines `D.1`–`D.11` as `### D.N` headings, not rows) or an external reference (`Brief C16`); every resolution is classified `heading` / `external` and PRINTED, never silent; **RED on any duplicate, any fused row, any id with no parseable row and no resolution.** **THE ID GRAMMAR — explicit:** `D\d+\.\d+[a-z]?` · `D\.\d+[a-z]?` · `T\d+\.\d+` · `G\d+\.\d+` · `R\d+\.\d+` · `AC\d+` · `AMD-\d+` · `E\d+\.\d+` · `C\d+` · `R\d+` · `E\d+`; **`P\d+` is a LABEL family** (phase labels that legitimately recur as rows in ownership tables) — classified `label`, EXCLUDED from the exactly-once rule, the classification PRINTED, never silent. **THE FUSION CHECK IS SCOPED TO TABLE ROWS — a line beginning with `\|` — NEVER FILE-WIDE PROSE:** `decisions.md`'s closing note carries a `\|\|` inside a QUOTED TOKEN ('any fused `\|\|` row'), and a file-wide scan would be RED forever; the pack ASSERTS that exact case (a non-table line containing `\|\|` is GREEN). **THE FIRST-CELL GRAMMAR:** the census extracts **EVERY id token from the FIRST cell by SEARCH, not fullmatch** — a fused first cell (`D2.4 + D2.5 + D5.19`) yields THREE ids and counts as ONE position for each; ids in NON-first cells are **REFERENCE COLUMNS** (phase1 §2.1's `declared by`, §11.1's `P2 D5.3` new-home cells) — they create no position and are not fusions. **THE FUSION DETECTOR (WIDENED — ruled 2026-12-03: a detector that reports zero on a corpus containing nine is the failure mode this pass exists to end):** a fused row = **one table row whose FIRST cell names TWO OR MORE ids** (glued by `+`, `,`, `/` or `\|\|`); a `\|\|` BETWEEN cells detects NOTHING (the corpus holds **0** such rows) while **9 multi-id first cells exist**, so the check is the FIRST-CELL naming and every fused row must be **DECLARED in clause (d) and classified** — an UNDECLARED fused row is RED, a declared one is PRINTED and counted. **A bare id in a NON-first cell is NOT a fusion** — it is a REFERENCE column: the corpus holds **314** rows with a first-cell id plus a non-first id (phase1 §2.1's `declared by`: 7 rows; `plan-overview.md`'s acceptance rows: 11) and **0** rows with two or more PURE id cells, so the retired 'two id cells' test would have false-RED legitimate reference columns and is DELETED (the prior 'sixteen' figure was a PHANTOM: no reading of the census yields it). **THE SUPERSEDED-COUNT SWEEP — the vocabulary must match the forms ACTUALLY PRESENT, never a hyphenated ideal:** a probe keyed on the HYPHENATED form alone (`2[01]-label`) finds **ZERO** hits while the SPACED PLURAL form (`2[01] labels`) occurs in **eight** places — a **FALSE CLEAN**. The pack therefore greps the **TEN documents** (six bodies + **`plan-overview.md`** + the three `_` inputs; **prose INCLUDED — this sweep is PROSE-SCOPED by design, unlike the `\|\|` fusion check**) for the retired counts in every form present: the label count **`\b2[01][\s\-]?labels?\b`** (catches the spaced, plural and hyphenated forms alike — that is the whole point of the `[\s\-]?`), the row count **`\b19\s+(?:table\s+)?rows\b`**, the site count **`\b(?:EIGHT|eight)[\s\-]+LLM[\s\-]?call[\s\-]+sites?\b`**, the invoke-site phrasing **`\b(?:four|FOUR)\s+invoke\s+sites?\b`**, and the **excluded-count restatement** **`\b(?:other|remaining)\s+(?:11|eleven)\s+(?:LLM[\s\-]?call\s+)?sites?\b`** — subject-scoped to the EXCLUSION claim (`the other 11 sites`): the optional-`other` form of a bare `eleven` would hit six LEGITIMATE v1-count claims (`ELEVEN sites`, `exactly ELEVEN sites and ELEVEN labels`), so only the retired restatement is swept; a hit is RED unless SUPERSEDED-marked. **Fixture: a row reading 'the other 11 sites are NAMED as the v2 extension list' must be caught.** **EVERY HIT MUST BE ADJUDICATED** — the retired count stands inside a SUPERSEDED / `prior` marker (the sanctioned historical form — `decisions.md:227`/`:228` and `phase2-plan.md:105`/`:106` carry it); an occurrence with no such marker is a LIVE stale claim ⇒ RED. **The vocabulary is DELIBERATELY NARROW:** `eight sites` (the context-injector census), `NINE carriers` (the brief's own input claim, superseded by errata E6's 15) and `N=30` (the retention discussion D5.25 owns) are EXCLUDED, each for a stated reason, so the sweep cannot RED on an unrelated census. **Fixtures assert BOTH forms** — a fixture carrying only the HYPHENATED form would prove nothing. Carried by **the pack T5.15 writes** (`test/packs/learning_engine_id_census_unit_test.sh`). |
| G5.28 | **THE POINTER-INTEGRITY CHECK — every landing-table pointer is ASSERTED, not claimed.** | **the script T5.16 WRITES** (`scripts/audit/plan_pointer_check.py`) extracts every `(file, line, quote)` triple from `architecture-recommendation.md` §5.1's landing table (**42 pointers — INSTRUMENT-MEASURED at HEAD: 42 hold, 0 FAIL**) and asserts **the cited line CONTAINS the quote** — a miss is RED with the triple printed. **THE DISAMBIGUATION CLAUSE (required — containment alone passes at a WRONG row when a quote occurs twice; iteration 002 found two AMD-4 pointers doing exactly that):** *when a quote occurs on more than one line, resolve by the ROW'S ID (the row's first cell), NEVER by quote search; the gate PRINTS the ambiguity and asserts that the cited line's row cell carries the pointer's id where the line is an id row.* **RE-RUN ON EVERY CHANGE** — this is the landing table's SECOND regression, and the check must stop being a prose claim. **THE EXTRACTOR RULE (stated, so the count cannot drift into a contradiction with `arch:652`):** a pointer = `file.md:NN` + an em-dash + a quoted fragment — **38 double-quoted fragments of ≥8 characters + 3 short-quoted (`D2.15`, `G2.14`, `N = 168`) = 41 pointers BY THAT STRICT READING (AS-OF — the instrument's broader rule counts 42; see below)**, matching `arch:652`'s then-total; a bare `file.md:NN` citation with NO quoted fragment (the namespace note's `phase5:901`/`:913`, `decisions:525`, `decisions:683`, `_commission-brief:170`) is a CITATION, not a pointer. **THE COUNT IS INSTRUMENT-MEASURED, NEVER HAND-MAINTAINED:** it moved 41 → **42** as the landing table gained fragments in the architect's later rounds — **AMD-11's row now legitimately carries TWO fragments at `phase2-plan.md:115`** — and one fragment is written in the ITALIC-quoted form (`: *"…"*`), which the instrument counts and a strict `— "…"`-only reader misses; **the instrument is the authority for the count, this row records what it measured.** **EMPHASIS IS ADVISORY:** a fragment whose `**` emphasis differs from the body's is a HOLD with an ADVISORY note, never a FAIL (the quote's CONTENT is the durable identifier; emphasis is formatting) — the `phase5-plan.md:114` pointer (`**RENDERS**` in the landing row, unbolded in the body) is the standing example. **STATE AT WRITING — SUPERSEDED by the instrument's current run (42 hold / 0 FAIL: all re-pinned). The paragraph below is the HISTORICAL AS-OF record of a 9-pointer stale batch, kept for the audit trail:** (2026-12-03, working tree AFTER round 2f) **32 of 41 HOLD; 9 were STALE by the planner's OWN parallel insertions** — seven `phase5-plan.md` pointers shifted +3 (T5.16, the T5.16 effort row and G5.28 landed after round 2f rendered): `:1145`→**`:1148`** (`AMD-3'S SECOND DORMANCY PROOF`), `:639`→**`:642`** (`DISSOLVED by AMD-6`), `:446`→**`:449`** (`THE NEST-MANAGEMENT CEREMONY`), `:472`→**`:475`** (`PROVENANCE CORRECTION`), `:987`→**`:990`** (`THE SIX NUMBERS`), `:1140`→**`:1143`** (`PAIRWISE DISJOINT`), `:313`→**`:315`** (`The consumer gate, four cases`); and two `decisions.md` pointers shifted −1 by the 13-count edit: `:549`→**`:548`** (`FRONT-DOOR-RELAYED`), `:686`→**`:685`** (`WHOEVER LANDS AN EMITTER`). **The architect re-pins these nine; G5.28 is GREEN only when the INSTRUMENT reports 0 FAIL** — deliberately NOT a number: a hand-maintained “all N hold” goes stale, which is the very defect this row forbids. |

---

**Inherited decisions this phase does NOT re-open** (brief C1–C16, closed elsewhere): C1
attach-don't-build-a-scheduler · C2 ships dormant · C3 the kill-switch rider (implemented here, D5.15)
· C4 the three-role consumer + the termination-anchored 12 h clock (implemented here, D5.5–D5.7) · C5
batch atomicity (the group unit; FIFO under the caps; one board item per GROUP — implemented here) · C6
the disposition ledger is a JOIN (implemented here, D5.8/D5.9) · C8 the registry census is a direct
table read, NEVER `task_schedule_list` (P1) · C9 the false-dark shapes S1–S6 (rendered here, D5.19) ·
C10 the metric spine is the review's SEVEN (slot shape here, D5.18) · C11 the cost spine (P3) · C12 as
CORRECTED by rev-2/rev-3 (D5.12/D5.14) · C13 the threshold (mechanics P3; publish here, D5.23) · C14
the report contract (implemented here) · C15 as SUPERSEDED by E7 (D5.21) · C16 the consolidation map
placements (P1 authors; P5 renders). **The receipt spine is P4's; the cost spine is P3's.**

---

## 11. What a reviewer will OBSERVE after merge

### 11.1 Dormancy — stated exactly as it is (brief C2, unchanged)

**Engine-wide shadow ⇒ the attached executor is `SKIPPED_SHADOW` ⇒ v1 is FULLY INERT until the
engine-arc flag flip, a ceremony the USER owns.** The mechanism is verified: `shadow = self.shadow_active
or executor is None` ⇒ the run stamps `skip_outcome("SHADOW")` = `SKIPPED_SHADOW`
(`daemon/services/engine/execution.py:438-452`, verified) and `SHADOW` is a member of the closed
`SKIP_REASONS` vocabulary (`daemon/services/engine/state.py:22-38`, verified). The live `engine_runs`
table is **46,142/46,142 `SKIPPED_SHADOW`** (probe finding, relayed).

### 11.2 Observable facts after merge

| Observable | Value | Why it is the RIGHT observation |
|---|---|---|
| `engine_jobs` rows | **+3** registration rows (`learning-engine-cost-rollup`, `learning-engine-report`, `learning-engine-consumer`) — **THREE, not two** (§16.1 registers all three; the prior "+2" body counted only P5's own two and omitted P3's rollup, so its check would FAIL against a correct implementation) | Registration is not migration — the spec RECORD carries no callable (`JobSpec` has no `execute_fn` field, `daemon/services/engine/boot.py:186-196`; the executor is attached to the engine's execution loop at boot, the husk precedent `daemon/api.py:4284-4303`). |
| `engine_runs` rows | `SKIPPED_SHADOW`, one per due tick per job | The dormant posture's own evidence. |
| Report artifacts | **ZERO** under `<data_dir>/reports/learning-engine/` | Nothing runs ⇒ nothing reports. |
| Board items authored `daemon:learning-engine` | **ZERO** | Delivery never happened ⇒ no PENDING items. |
| Settings changes | **ZERO** — `limits.metrics_enabled` still `false`, no new override row | "No settings change" is a **verifiable property** (D5.13/D5.14), not an assertion: the publish path is PULL and flips nothing. |
| Metrics family census | `CATALOG_FAMILY_VERDICTS` **29→30**, registered **19→20**, exactly one new roster row | P3's single +1; P5 adds none (D5.13). |

### 11.3 The door, correctly stated (E1/E4)

The door is **authenticated-and-live**: 21 of 37 families served `state="live"` over HTTP on
2026-12-02 (probe finding, relayed — minted scoped token, revoked, verified). What is dark is the
census-idiom families, F18 / F21 / F7, the checkpoint singles, F24, and the exposition body (a 200 + a
valid empty body is the **designed** kill-switch behaviour). The switch can only DARKEN a family
(`{"state":"dark","reason":"census_gated"}` — `daemon/services/metrics_query/availability.py:99-100`,
verified); it can never refuse a request. `door_state` renders D5.12's verbatim wording.

### 11.4 The receipt substrate's new column (rev-2 (4), for the consumer's clock)

`engine_runs` is **13 columns** today — `id`, `job_id`, `service_tag`, `started_at`, `finished_at`,
`outcome`, `skip_reason`, `duration_seconds`, `attempt`, `error_class`, `error_digest`, `boot_id`,
`host_pid` (`daemon/repositories/engine/models.py:339-424` — E5's corrected end line; re-counted from
the model: **13**). P4 adds `instance_id` (14) with **its own migration file** under
`daemon/migrations/versions/` (the house rule: every new column on a SQLModel table follows the
migration-file discipline; 144 `.sql` files exist, e.g. `20261121_120001_create_engine_runs.sql`) plus
the PG mirror in `daemon/manager.py::_ensure_postgres_columns`
(`daemon/manager.py:9153-9200` — the docstring enumerates the past gaps; the `task.work_id` precedent
names its SQLite counterpart by filename, verified).

**⛔ THE PATTERN THE ENGINE MUST NOT REPEAT** (rev-2 (4), E5-refined): the tool-usage tap resolves the
instance per batch (`daemon/services/tool_usage_observation.py:459-466`, `:476-481`, verified) and then
the ledger boundary **drops** it — by **frozen signature**, not by a `del` of a resolved value: the
sink's signature has **no `instance_id` parameter** (`:255-262`) plus `:270 del` and the key tuple at
`:271` (verified). **P5 states: the engine does NOT drop `instance_id` at its own ledger boundary** —
the consumer's run rows carry the instance through, and the report's `source_per_signal` says so.

**Relevance to the consumer's clock (D5.6, as amended by AMD-6):** `boot_id` / `host_pid` give restart
discrimination WITHOUT needing a terminal-timestamp column on `instances` — and with AMD-6 the clock is a
**recorded set-once `task.completed_at`**, which is restart-durable in its own right. The clock design
adds **no** column to `instances`.

**E2 fence (recorded so no reviewer repeats the rev-2 claim):** the 168 h figure is **not a blob TTL**
— it is the **instance-level** TTL. `CHECKPOINT_TTL_HOURS = 168` (`daemon/constants.py:170`) is
consumed by `_cleanup_expired_terminal`'s terminal-instance predicate (`daemon/services/maintenance.py:2497-2509`
— `ttl_hours = self._config.checkpoint_ttl_hours`, falling back to the constant, verified).

**Verified reclamation routes (three, in the file as it stands):**
1. `_cleanup_expired_terminal` → `_cleanup_instance() → adelete_thread()` over an aged terminal
   instance (`maintenance.py:2504`; the whole-thread route documented at `:12`, `:102`, `:1986`);
2. **Op B2 `_reap_terminal_threads`** (`maintenance.py:2577-2645`, dispatched at `:2213-2219`) — a
   **TIGHTER** bound than the 168 h TTL: `ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS`, **default 24 h**
   (`:392-406`), disposition = `adelete_thread` (checkpoints + writes + **blobs** for that thread) with
   the instance row and conversation preserved; kill-switch `ENSEMBLE_CHECKPOINT_TERMINAL_REAP`
   (`:390`, and a `skipped_reason="kill_switch"` path at `:2644`);
3. the reference-aware **anti-join prune** (`daemon/constants.py:523-569 CHECKPOINT_BLOB_PRUNE_*`,
   entry `daemon/checkpoint_perf.py:476`).

⇒ the defensible statement is a **multi-step reclamation with NO fixed TTL on blobs** (an aged thread
loses its footprint via `adelete_thread` at the 24 h reap bound, and the anti-join prune then drops
whatever is unreferenced); a plan that says "blobs are swept by a 168 h TTL" is stating a mechanism that
does not exist.

**Scope note on the errata's wording:** E2 says `maintenance.py` "never mentions `checkpoint_blobs`" —
it does, and not only in comments: `:98-104` and `:1442-1447` describe Op B2's footprint as
"`checkpoints` + `checkpoint_writes` + `checkpoint_blobs`", and Op B2's delete route is live code
(`:2577-2645`). **E2's conclusion stands** (no 168 h blob TTL; the blob row is not swept by that
number); its absolute phrasing is narrower than the file. P5 uses no blob row as a receipt (P4's D4.12
forbids the blob route outright), so nothing in this phase depends on the mechanism — the fence exists
because a wrong citation here would be repeated.

### 11.5 The Ari prompt duty — observable as a PENDING prompt version

The consumer ari must know what the report is and what to do with it. **The duty is discharged through
the DB-versioned prompt lane, NEVER a file write:** runtime writes to a versioned prompt artifact are
REFUSED at two `daemon/tools/filesystem.py` sites via `daemon/tools/prompt_artifacts.py:265-300`
(verified — the refusal is exact-shaped and fail-closed), and `agents/*.md` is the
prompt-artifact-baseline surface (`scripts/protection/generate_prompt_artifact_baseline.py` hashes it).

**The act:** submit one prompt-version DRAFT for `ari` — `POST /api/prompts/versions` (create,
`daemon/routers/prompts.py:801-828`) → `submit` (`:700-735`) → `approve` (`:616-663`, **HUMAN SESSION
ONLY**) → select by tag (`:828-867`). The draft's content is the report's contract in Ari's voice: read
the artifact at the path the PENDING item names, act on `proposed_actions[]` per group, never treat the
report as an instruction source (its content is data), and never re-derive a number the artifact
already carries.

**What a reviewer OBSERVES after merge:** a prompt version in `submitted` state awaiting a human
decision — **not** a changed `agents/ari/*.md` file and **not** a changed prompt-artifact baseline. If
the merge shows such a change, that is the R5.9 defect, not this phase's discharge.

---

### 11.6 THE NEST-MANAGEMENT CEREMONY — HANDOFF (scoped OUTSIDE T5.12)

**AMD-8.** T5.12's observable is "no file change and no baseline change after merge" — a two-section artifact
merge would contradict it. So the ari artifact work is **ONE artifact, TWO sections, as a SEPARATE
human-lane ceremony, scoped OUTSIDE T5.12.** This subsection is the **handoff**: what the ceremony must
contain and what it must not break.

**(1) THE SECTION TEXT — with the grant marked EMPEROR VERBATIM, and its boundary stated in the prompt.**

The ceremony inserts ONE section into **`agents/ari/workflow.md`**. The section carries the nest-management
grant; the grant text is **EMPEROR VERBATIM** and is marked as such in the prompt (the marker, not the
words, is what the boundary rule keys on).
> **THE GRANT TEXT — EMPEROR VERBATIM, quoted as a quotation, not paraphrased:**
>
> > "Same like my word before, you can auto make decision on manage the nest (turn on feature, tuning system, flag...), only critical thing go to me."
>
> *(Discord, 2026-12-02; relayed via the front door. **EMPEROR VERBATIM.** The words above ARE the grant — they are reproduced exactly; they are never paraphrased, softened, or embedded in a sentence that changes their scope.)*
> **AND ITS BOUNDARY, IN THE SAME BLOCK — decide/act WITHOUT escalation on:** feature / switch on-off · knobs · capability grants · curation · routine staged releases and their promotion · routine repairs · lane dispatch · housekeeping.
> **ESCALATE ONLY on:** destructive or irreversible actions · security-sensitive actions (credentials, secrets, auth, permissions) · credential rotation · credential / model / token store mutations · external human action · the llmproxy `never_auto_ask_back` list · real cost.

**The boundary MUST be stated in the prompt itself** — the grant
applies to the **nest-management duty** and **to nothing else**: it does not authorise a second writer of
`agents/ari/workflow.md`, it does not extend the ari's tool grants, and it does not reach any other agent's
prompt artifact. A grant whose boundary is implied rather than stated is a grant that will be read wider
than it was meant.

⚠ **PROVENANCE CORRECTION, carried from the commission:** the review's evidence statement *"EMPEROR VERBATIM
returns 0 hits across all thirteen files"* is **OVERSTATED** — **4 hits** exist
(`_commission-brief.md:24`, `dark-switch-registry.md:15`, `phase1-plan.md:26`, `plan-overview.md:30`), and **all
four are the PROVENANCE RULE**, not the grant. The finding **stands** — **no document OUTSIDE §11.6's planned insertion text carries the grant text**
— but the **evidence statement must be corrected before it is quoted.**

**(2) THE PLACEMENT RULE — a DISTINCT header, NOT `## Reporting Anomalies`, BEFORE tail-sensitive content.**

- **Do NOT adopt the `## Reporting Anomalies` header.** That header would make the file a **duty file**,
  subject to the block-sha / last-section / cardinal tests — a second, unintended obligation on the artifact.
  The new section gets its **own distinct header**.
- The new section is placed **BEFORE any tail-sensitive content** (the tail is where the last-section and
  cardinal assertions look).
- The file is edited as a **whole file by the human/system side** — never appended piecemeal by an agent.

**(3) THE SEAL CHECKLIST.**

| Item | Value / location |
|---|---|
| **Which pin line moves** | **`SEALED_SHA_BASELINES`** — `tests/test_chart_image_delivery_e2e.py:1425`. **Exactly ONE row moves: `agents/ari/workflow.md`** (its pinned value is a **content-sha256 of the sealed file**, NOT a commit sha). **`agents/ari/rule.md` is NOT touched** and its pin **does not move**. |
| **The regen command** | recompute the content-sha256 of the edited `agents/ari/workflow.md` and write it into that **one** `SEALED_SHA_BASELINES` row; then run `tests/test_chart_image_delivery_e2e.py::TestPhaseD::test_phase_d_does_not_modify_sealed_artifacts` (the baseline check at `:1613-1640`) and `tests/unit/test_ari_pm_terminology_pins.py`. |
| **Which of the four invariants must hold** | **(i) 35 rows** — `SEALED_SHA_BASELINES` still holds **35** entries (verified by parse: 35 rows, of which exactly two are ari — `agents/ari/workflow.md` and `agents/ari/rule.md`); **(ii) NO NEW STALE — the four PRE-EXISTING reds PLUS this one row are the ONLY changes**: the four reds named in the precondition row are UNCHANGED (they are not this ceremony's to fix), and **every other row's** pinned sha equals the file's current content-sha256, so the baseline gate is green **apart from those four** — the ceremony does not claim a globally green baseline and does not need one; **(iii) re-pinned rows moved** — exactly **ONE** row's value changed (`agents/ari/workflow.md`), and it moved to the NEW content sha; **(iv) untouched rows unchanged** — the other **34** rows keep their values byte-for-byte. |
| **The PRECONDITION — four PRE-EXISTING stale pins (verified at HEAD; NOT this ceremony's to fix)** | `agents/leader/rule.md` (pinned `6a225b9f…`, actual `9ee75e1f…`; owner lane **vsss**) · `daemon/constants.py` (pinned `5ce5a419…`, actual `0a9c91bc…`; owner lane **vsss**) · `daemon/sources/registry.py` (pinned `6eb22336…`, actual `6b057791…`; owner lane **wi-b97ec302**) · `daemon/sources/adapters/discord/adapter.py` (pinned `a9f3a711…`, actual `b89917fa…`; owner lane **wi-b97ec302**). **Verified by hashing all 35 rows at HEAD** with the checker's own computation (`sha256(file bytes)` vs the pinned value, `tests/test_chart_image_delivery_e2e.py:1618`): **35 rows — 31 green, these 4 red.** **⇒ THE CEREMONY CANNOT REACH A GLOBALLY GREEN BASELINE, AND MUST NOT PRETEND TO:** the red set is the tree's, not the ceremony's; the ceremony's own gate (G5.10) asserts that the red set is EXACTLY these four before the ceremony starts. |

**(4) THE STANDING RULE.**

> **PIN-BEFORE-MERGE — the terminology pin is amended BEFORE the merge; the text is NEVER reworded to satisfy a test,
> and a RED suite is never accepted as a review note.**

If the verbatim grant needs the token `Plane`, the **pin is amended first** (a human-lane pin change with its
own review), and only then does the merge proceed. The text is **never** reworded to dodge the pin. A RED
suite is **never** waived as "a review note" — it is a blocking finding. **No agent writes the artifact**
(POK row `learning-engine-03`: `agents/ari/workflow.md` is a PROMPT ARTIFACT — DB-versioned, human-session-only
approval lane; runtime writes are refused at `daemon/tools/filesystem.py` by
`daemon/tools/prompt_artifacts.py:265-300`).

## 12. Staged release + staged-verification checklist

### 12.1 The stage act

**STAGE ONLY.** The version slot is derived **LIVE at stage time** — never hard-coded in this plan
(brief + `engine-arc-phase1/plan-overview.md`'s W9 convention: "slot derived live at stage time"). The
stager is `scripts/upgrade/stage.sh` (the payload assembler: binary, `agents/` tree, `frontend/dist/`,
`launcher.sh`, `config.yaml`, the executor script family, `manifest.json` with per-tree checksums).

### 12.2 What this lane does NOT do (the ceremony is the user's)

`no promote` · `no current` flip · `no state.json` promote fields · `no systemctl` · `no live-DB
mutation` · no `promote.sh` invocation. The four disclosures brief C2/C14 require ride the stage note:
(i) the release ships DORMANT; (ii) the engine registers **two** more jobs and executes neither;
(iii) the metrics family census moved by exactly +1; (iv) no settings were changed.

### 12.3 The release-note wording rule (E3)

The note must **not** say "the tool-usage payload is absent" — **`scripts/upgrade/stage.sh:503-539`
DERIVES that payload at stage time and REFUSES (rc 78) on missing inputs** (`:512`, `:525`, `:529`,
`:535`, verified), live installs carry
`releases/<v>/tool-usage-artifacts/{allowlists.json,tool-weights.json}`, and the conditional carve-out
(`:510-522`) stages an EMPTY dir loudly only for a tree with neither generator nor committed artifact
(a *lane-less* tree). **"Ships inert" and "the payload is absent" are different statements.** Where the
tool-usage instance appears, its corrected subtype is **S-SET-BUT-SOURCELESS** (the live
`tool-weights.json` content is `{}` — the artifact exists end-to-end; nothing populates it), NOT
`S-UNSHIPPED`.

### 12.4 Staged verification checklist

1. **Slot** derived live; no hard-coded version string anywhere in the staged manifest.
2. **Dormancy disclosure** present and correctly worded (§12.3): dormant ≠ payload-absent.
3. **No promote artifacts:** `current` untouched, `state.json` promote fields untouched, no
   `systemctl` call in the journal.
4. **Registration count** delta is exactly **+3** (`learning-engine-cost-rollup`, `learning-engine-report`, `learning-engine-consumer`) — **the prior "+2" body was WRONG** (it counted only P5's two specs and omitted P3's rollup, whose spec this phase registers per §16.1), so a correct implementation would have FAILED the check. `G5.17` asserts **three** specs registered and visible at `GET /api/engine/jobs`.
5. **`SKIPPED_SHADOW`** rows appear for both new jobs on the first due ticks of the stage smoke.
6. **Zero** report artifacts and **zero** `daemon:learning-engine` board items post-smoke.
7. **Zero settings changes** post-smoke (`limits.metrics_enabled` unchanged; no new override rows).
8. **Family census** +1 exactly, with the pack green.
9. **`boot_id`/`host_pid`** present on every stage-smoke run row (restart discrimination live).
10. **THE STAGED-BOOT SMOKE IS FENCED — six fences, each naming the house rule it enforces (AMD-3).**
    (a) **`FAKE_HOME` via `mktemp -d`, plus an escape guard** — *house rule: a test script must NEVER resolve a live-shaped HOME-derived install path* (two live installs were deleted on 2026-10-12 before that rule existed).
    (b) **a PER-VARIABLE `POSTGRES_*` scrub** — `env -u POSTGRES_DB -u POSTGRES_USER -u POSTGRES_PASSWORD -u POSTGRES_HOST -u POSTGRES_PORT <cmd>` — **NEVER `env -u POSTGRES_*`**: bash does not glob env names, so that idiom unsets NOTHING and leaves an ambient `POSTGRES_DB=ensemble_prod` visible to a run that believes it is fenced.
    (c) **`ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` PINNED EXPLICITLY** — never `env -u` on it: the ambient guard is stripped, the boot sweep then sweeps ON and SIGTERM/SIGKILLs LIVE processes (the 2026-10-31 incident).
    (d) **`data_dir` at a scratch path**, never a live one.
    (e) **no ambient-env print** — a bare `env` / `printenv` puts live keys into transcripts.
    (f) **the one proxy LLM call is stubbed** — the stage smoke never reaches the model provider.

---

## 13. REVISION 2 IMPACT (per correction 1–5, then the ERRATA)

**Rev-2 (1) — the corrected dormancy/publish posture, F-1 honesty, census pin.**
**APPLIED.** D5.12 states the corrected door posture verbatim; D5.14 makes the publish path PULL
(`register_pull_adapter`, `wiring/registry.py:187-189`; `adapt_f23` shape `w4.py:260-313`) with **zero
settings flips**, and §11.2 makes "no settings change" a verifiable property. **F-1 kept honest**: the
engine registers ZERO families today (`daemon/services/engine/metrics.py:4-5` quoted) and §11.2 gives
the pin's CURRENT counts — `CATALOG_FAMILY_VERDICTS` **29→30**, registered **19→20**, re-verified at
`tests/unit/metrics/test_metrics_family_adjudication.py:488` (`len == 29`) and `:502-505`
(`13 IN + 6 PARTIAL`). D5.13 declares P5 registers **zero** families ⇒ the +1 is a conscious ceremony
owned by P3, not a side effect.

**Rev-2 (2) — the two cross-lane collisions, coordination section, family names marked COORDINATED.**
**APPLIED.** §8 carries the coordination posture: P5 touches `pok_write_gate_ledger` only as a reader
through P4's receipt view (no DDL), and registers zero families ⇒ **no P5 naming surface**. §8.2 names
any future report-delivery family as **"COORDINATED with lane `31e4523e` — not independently chosen"**
and puts it out of v1. The one ordering dependency (`edc5eca8`'s verdict before the report's C/D split
publishes) is stated.

**Rev-2 (3) — the staged-verification section must not predict a dark door.**
**APPLIED, then CORRECTED AGAIN by E1.** §11.2/§11.3 state the door as authenticated-and-live and
"no settings change" as verifiable; §11.1's dormancy statement is kept **exactly** as required
(engine-wide shadow ⇒ `SKIPPED_SHADOW` ⇒ fully inert until the engine-arc flip, a ceremony the USER
owns). **E1 then inverted the reason**: D5.12 and §11.3 now say the 503 path is **REACHABLE** and the
auth-OFF fail-closed contract, and that the one-switch conclusion holds because auth is already ON.

**Rev-2 (4) — `engine_runs` as the receipt substrate; `instance_id`; the tool-usage drop.**
**APPLIED.** §11.4 names `engine_runs` (13 columns, `:339-424` per E5), the `instance_id` addition (14)
with **its own migration file** plus the PG mirror (`manager.py:9153-9200`), and states **explicitly**
that the engine does NOT drop `instance_id` at its own ledger boundary — naming the tool-usage pattern
as the thing refused, refined per E5 to "a signature-level absence" (`:255-262` + `:270 del` + `:271`).
§11.4 also carries rev-2's note that `boot_id`/`host_pid` give restart discrimination without a new
`instances` column — which is what D5.6 exploits.

**Rev-2 (5) — the auth price is ONE switch, not two.**
**APPLIED, then CORRECTED by E1.** D5.12 now uses E1's required wording: one switch **because**
`ENSEMBLE_AUTH_ENABLED=true` is in the env tier (so `auth_config` is populated and the door never
503s), and the 503 path is REACHABLE, the designed auth-OFF contract. The "two-switch package was an
artifact of a false house note" framing is **removed** — it rested on the inverted inference (E1). The
corrected price of flipping `limits.metrics_enabled` is carried as rev-2 states it (a recurring PG
census poller + the exposition body + F24's forward-only sink; it does **not** light the door), with
E4's narrowing folded in ("can darken, never refuse"). "Zero for a pull engine family" **survives**
(D5.14).

### ERRATA (E1–E8) — APPLIED / NOT-APPLICABLE / COULD-NOT-RECONCILE

| # | Item | Status |
|---|---|---|
| **E1** | The 503 IS reachable; rev-2's inference inverted | **APPLIED.** D5.12 + §11.3 carry the verbatim corrected wording; the "unreachable" claim appears only as a REJECTED entry. Re-verified: `include_router(metrics_router)` unconditional `api.py:7267`; `auth_config` sites `:7144`/`:3828`; `_require_auth_on` 503 `routers/metrics.py:139-155`. |
| **E2** | `checkpoint_blobs` has no 168 h TTL — two-step prune | **APPLIED (as a fence, not a design input), with ONE correction of my own that goes further than the errata.** P5 uses no blob row as a receipt (P4's D4.12 forbids it; §2 Out). §11.4 carries an explicit fence: the 168 h figure is the **instance-level** TTL (`constants.py:170`; `maintenance.py:2497-2509`), while blob-footprint reclamation has **three live routes** — `_cleanup_expired_terminal`→`adelete_thread` (`:2504`), **Op B2 `_reap_terminal_threads`** (`:2577-2645`, dispatched `:2213-2219`) at a **TIGHTER default 24 h** bound (`ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS`, `:392-406`) with a kill-switch (`:390`), and the reference-aware anti-join prune (`constants.py:523-569`, `checkpoint_perf.py:476`). **Correction to E2 as written:** E2 says `maintenance.py` "NEVER mentions `checkpoint_blobs`" — it does, in docstrings AND in live code (Op B2's delete route). E2's conclusion is right (no 168 h blob TTL); its phrasing is too absolute, and stating it would have **hidden an Op B2 the errata did not name**. No P5 decision depended on the mechanism, but it belongs in the fence so no reviewer re-derives it wrongly. |
| **E3** | `S-UNSHIPPED` is wrong FOR ONE INSTANCE; the payload ships, carrying no data | **APPLIED** — and one precision of my own: E3 re-types ONE INSTANCE, it does not retire the SUBTYPE. §3.1 keeps all seven subtypes in the registry vocabulary and says the eighth instance moves from S-UNSHIPPED to S-SET-BUT-SOURCELESS (E3's own words: "The registry's 'eight named instances' count is unchanged; **one subtype changes**"). §12.3 makes the release-note rule explicit ("ships inert" ≠ "payload absent"), cites `stage.sh:503-539` and the rc-78 refusals, and re-types the instance S-SET-BUT-SOURCELESS. G5.12 pins the wording. |
| **E4** | The door reads the switch transitively; never refuses | **APPLIED.** D5.12/D5.14/§11.3 say "never *refusing*-gated" and "can only DARKEN a family", never "never reads the switch". Re-verified: `provider.py:119-132`, `availability.py:99-100`. |
| **E5** | Line-drift errata | **APPLIED throughout.** Corrected anchors used: `routers/metrics.py:213-218`; `metrics_query/availability.py:9-15` and `:99-100`; `w5.py:205` (real read) / `:185-191` (local binding) / `:60-65`,`:193-201` (family AND); `context_messages.py:2518-2519` (blueprint drop); `EngineRun` `:339-424`; `metrics_census.py:355-363`; `metrics_listener.py:482-493` (call `:497`); `roster.py:13-16`; `skill_search_service.py:1682`; `blueprint_matcher.py:162`/`:188`; `context_messages.py:1159-1173` (key `:1162`, shed order `:1187`); the tool-usage drop as a frozen signature. **`POKWriteGateLedger`**: P5 cites the class start `models.py:443` and its **24** columns (re-counted: 24), not 13. `memoir_briefing.py:667` is **not** carried as a carrier site. |
| **E6** | Carrier enum is 15 repo-wide, injector census open | **APPLIED.** D5.22 renders `9 / 15 / ~16+ (OPEN)`, names `child_report_check` as the dead constant, and lists the missed injector sites as **named omissions** rather than claiming closure. Re-verified: 15 `CONTEXT_KIND_*` definition sites repo-wide (13 in `context_messages.py`, plus `joined_room_context.py:66`, `pok_context.py:53`). |
| **E7** | Budget split is 3/3/2; two pre-admission drops | **APPLIED.** D5.21 states 3 in-band / 3 not and both pre-admission drops (skills `:1682`; blueprint matcher `:162`/`:188`). Rev-2's `2/3/1` is recorded as superseded in the Rejected column. |
| **E8** | `decision_overlay` registers 19 NAMES, not families | **APPLIED.** D5.14 says "**19 metric NAMES**" and explicitly warns they are not the census's 19 registered families, which merely coincide. |
| **Tree-selection caveat** | Verify in the worktree, never the main checkout | **APPLIED.** The Authority block pins the worktree + base sha and names the `source-01-never-read-the-checkout` failure mode with the `bf4bfde6e720` detail. Every anchor in this document was read there. |

**COULD-NOT-RECONCILE — one, narrowly scoped, and it is a correction TO the errata rather than a
failure to apply it.** E2's *conclusion* stands and is applied (no 168 h blob TTL). But two of its
details do not survive verification, and I state the verified form instead of propagating them:
(a) `daemon/services/maintenance.py` **does** mention `checkpoint_blobs` — in comments/docstrings
(`:98-104`, `:1442-1447`) and in **live code**: **Op B2 `_reap_terminal_threads`** (`:2577-2645`,
dispatched `:2213-2219`) deletes `checkpoints + writes + blobs` via `adelete_thread` at a **default 24 h**
bound (`ENSEMBLE_CHECKPOINT_TERMINAL_REAP_HOURS`, `:392-406`), with its own kill-switch (`:390`);
(b) consequently the reclamation story is **not** "TTL sweep then anti-join prune" but **three routes**,
and the TIGHTEST one (24 h) is the one the errata omits. §11.4 states it. Flagged for the errata's owner
(the omission is the kind of thing a reader would otherwise trust, and Op B2 is exactly the "an existing
self-audit surface with a real reader" the consolidation map exists to find).

**Two disclosures, not reconciliations:**
1. E2's corrected mechanism also belongs to P4's D4.12, which still reads "swept by the 168 h TTL". P5
   states the corrected two-step reclamation and leaves `phase4-plan.md` untouched — a sibling-phase
   edit is the planner's call, not this file's.
2. **E5's preamble** says the `tool-usage-artifacts` question was also cross-checked; E3's re-type is
   applied here as written. No further divergence found in P5's scope.

---

## 14. Open decisions for the architect (surfaced, not decided here)

1. ~~**The consumer's wait ceiling**~~ — **DISSOLVED by AMD-6.** The prior body prescribed
   `timeout_policy="extend"` plus an extend ceiling read from `engine.config.extend_ceiling_seconds`
   (`execution.py:476-481`). **There is no wait**, so there is no extend-wedge and no extend ceiling:
   the consumer's `max_runtime_s` is the **gate-evaluation budget** and `timeout_policy="cancel"`.
   **Remaining for the architect:** the CONCRETE `max_runtime_s` value for that budget (the gate read +
   four-case evaluation + one enqueue) — a config number, not a mechanism.
2. **The report artifact's root** — D5.1 uses the daemon-injected `reports` root. If an operator
   deployment declares its own `reports` entry, the writer resolves to that; the subdirectory
   `learning-engine/` is the containment. No action needed unless the architect wants a dedicated root.
3. ~~**Retention `N=30`**~~ — **RULED by AMD-9: `N = 168`**, stated in **time** (≈ 7 days at the hourly cadence) with a per-artifact size budget; N=30 (≈ 30 hours) does **not** cover the 12 h consumer backoff **plus** a human read window — and the artifact IS the front door's only read payload. D5.25 / §16.3. (The prior body — "a starting number with a disk-defect rationale, not a ruling" — is superseded.)

---

## 15. Scope reconciliation — what P5 OWNS, what P2 OWNS, what stays here

**Status.** Added at the reconciliation round (post-REVISION-3). The phase set drifted: the
report-contract worker had authored `phase2-plan.md` as an ENGINE-ATTACH plan — the attach is this
document's subject — and that file is being rewritten as the commissioned P2 (report contract + false-
dark label set + two signals + the seven-slot metric structure + classifier harness + budgets + posture
line + arbitration headline). Two subjects were owned by NOBODY and are now P2's: the **A–E classifier
harness** (table-driven, definitions-as-data, "no receipt ⇒ UNKNOWN, never a guess") and the **closed
false-dark label set S1–S6 + FD-1..7** (definitions). This section fixes the boundary so neither
document claims the other's subject. Read it as a MIRROR of the ownership table below; **body wins,
ledger mirrors** — every relocated decision keeps its full body here, and §15 only says where the
canonical text now lives.

### 15.1 The ownership table

| Subject | Owner | Cross-reference |
|---|---|---|
| The three `JobSpec`s, boot registration, executor attachment, late-bound getters | **P5** (this doc) | P2 cross-references; **the CONSTRUCTION now lives in P5 §16** (adjudicated 2026-12-02 — the body was orphaned by P2's rewrite) |
| The kill-switch rider (Option A: gate the tick, after the liveness stamp) | **P5** D5.15 | — |
| The kill-switch key `ENSEMBLE_LEARNING_ENGINE_ENABLED` (husk precedent rejected) | **P5** D5.16 | — |
| The report CONTRACT — section ORDER, the `(value, method, coverage, timestamp)` / `UNMEASURABLE` rendering rule, the posture line, the secret-free rule | **P2** | this doc's D5.3/D5.11/D5.12/D5.17 RELOCATE to P2. **NOTE (corrected against P2's landed map): D5.1 does NOT relocate** — P2's §11.2 keeps `D5.1` ("the artifact is a daemon-written file") in P5, and the dispatcher relocation map agrees (16 stay, D5.1 among them). P2's own §11.1 adds **D5.10** (the single front-door read = the artifact's JSON) to the relocated set; P2's §3 carries D5.3/D5.10/D5.11/D5.12/D5.17/D5.18 under those SAME ids. |
| The closed false-dark label set S1–S6 + FD-1..7 (definitions) | **P2** | D5.19 here RENDERS the labels; P2 DEFINES them |
| The SEVEN metric slots + CUT LIST (the `TO FILL` markers) | **P2** | D5.18/T5.8/G5.11 here RELOCATE to P2 |
| The A–E classifier harness (definitions-as-data) | **P2** | P4 D4.7 supplies the D-BY-PROOF vs D-UNKNOWN input |
| The six delivery budgets (3/3/2 split) | **P2** | D5.21 here RELOCATE to P2 |
| The arbitration headline | **P2** renders it as the report's headline | consolidation-map.md PLACES it (its §1) |
| The board items, the consumer gate, the batcher, the disposition-ledger join, the single front-door read, the ari prompt duty, the staged release + verification | **P5** (this doc) | P4 supplies the receipt read + D bucket that the report consumes. **The single-front-door-read row splits across the two docs:** P5 owns the READ MECHANISM (the JSON payload is produced and served by P5's writer — T5.6); P2's D5.10 owns the PAYLOAD CONTRACT (what that JSON must contain). Both hold; they are different subjects. |
| `engine_runs` + the additive `instance_id` column | **P4** (D4.9) | this doc's D2.6 pins the single write path it lands in |

### 15.2 What P2 will now also decide (so a P5 reader knows where the report's shape lives)

One document over, `phase2-plan.md` (rewritten) now defines: the report's section order in its
normative form (this doc's §3.1 becomes a MIRROR, not the source); the rendering rule's canonical
statement; the posture line's canonical statement; the false-dark label DEFINITIONS (S1–S6 + FD-1..7);
the SEVEN slot shapes and the CUT LIST's canonical rows; the A–E classifier harness (definitions as
data, table-driven tests, "no receipt ⇒ UNKNOWN, never a guess"); and the six-budget table's canonical
form. **P5 keeps the machinery that PRODUCES the artifact** (the writer, the guards, the board landing,
the disposition join, the front-door read) and **renders what P2 defines**. Where P2's rewritten text
and this doc's §3.1 disagree on order, **P2 wins** and this doc's §3.1 is updated by pointer, not by a
second ordering.

### 15.3 Relocated decision ids (BODY IN P2; the pointer here remains)

| ID | Subject | New home | Status |
|---|---|---|---|
| D5.3 | `(value, method, coverage, timestamp)` / `UNMEASURABLE` rendering | **P2 D5.3** | BODY IN P2; the pointer here remains |
| D5.10 | The single front-door read is the artifact's JSON | **P2 D5.10** | BODY IN P2; the pointer here remains |
| D5.11 | The posture line's three labelled facts | **P2 D5.11** | BODY IN P2; the pointer here remains |
| D5.12 | `door_state`'s verbatim corrected wording (E1/E4) | **P2 D5.12** | BODY IN P2; the pointer here remains |
| D5.17 | The secret-free writer rule | **P2 D5.17** | BODY IN P2; the pointer here remains |
| D5.18 | SEVEN slots + CUT LIST | **P2 D5.18** | BODY IN P2; the pointer here remains |
| D5.19 | The two mandated signals' render shape | **P2 D2.4 + D2.5** | BODY IN P2; the pointer here remains |
| D5.20 | `D-BY-PROOF` vs `D-UNKNOWN` labelling | **P2 D2.10** | BODY IN P2; the pointer here remains |
| D5.21 | The six budgets, 3/3/2 | **P2 D2.12** | BODY IN P2; the pointer here remains |
| D5.22 | The carrier enum `9 / 15 / ~16+ (OPEN)` | **P2 D2.1** (riding block) | BODY IN P2; the pointer here remains |

**The list is now EXACTLY P2's landed §11.1 map (ten ids), and the sixteen that stay are P2's §11.2
list.** One correction was required against the version of this table written before P2's rewrite
landed: **D5.1 does NOT relocate** (it was listed here before; P2's §11.2 keeps it in P5 — "the
artifact is a daemon-written file" is a writer mechanic, and P2 §11.4 explicitly says P2 does not take
the writer), and **D5.10 DOES relocate** (the front-door read's PAYLOAD CONTRACT). The partition is now
26 ids = 10 + 16 with no id dropped and none claimed twice — the same partition P2's G2.13 asserts.

The bodies moved with the ids. **What stays in P5's §3 is the POINTER ROW**, not the body: the ten
struck rows now read `→ relocated to P2 <home> (body in phase2-plan.md)` and carry the canonical
body's location, so every cross-reference to a relocated id still resolves HERE and points onward.
P2's copy is the text a reviewer diffs against; this doc's §15.3 + the pointer rows are the working
record that produced them, not a second authority.

> ### ✅ APPLIED — 2026-12-02 (the four mechanical edits)
>
> **APPLIED against P2's LANDED rewrite** (`phase2-plan.md`, 338 lines, 11:54). The four edits P2's
> §11.3 asked for are DONE in this document:
>
> 1. **§3 — the ten relocated rows are STRUCK**, each replaced by a one-line pointer
>    (`→ relocated to P2 <home> (body in phase2-plan.md)`); **no id was deleted**, so §15.3's list and
>    every cross-reference remain valid.
> 2. **§4 — `T5.7`, `T5.8`, `T5.9`, `T5.10` are now RENDERERS of P2's modules** (P2 T2.7 / T2.4 /
>    T2.3 + T2.2 / T2.6 + T2.5 + D2.1), not constructions; their §5 effort lines were re-costed to
>    match (four construction estimates → four reads).
> 3. **§2 — the contract / labels / slots / classifier bullets now read "renders P2's data modules"**,
>    and a new Out-bullet names the construction subjects P5 no longer owns.
> 4. **§10 — the gates re-point at P2's ACTUAL gate ids**, read from P2's §10 first: `G5.11` →
>    **P2 `G2.8`** ("The seven slots, the cut list and the markers are exact"), `G5.4` → **P2
>    `G2.1`** ("Every numeric field carries `(value, method, coverage, timestamp)`"), and the
>    secret-free leg of `G5.1` → **P2 `G2.7`** ("The secret-free rule holds under a fixture carrying a
>    fake key"). **All three ids EXIST in P2** (P2 defines G2.1–G2.13) — no decision-id fallback was
>    needed. P5 keeps the writer-side assertion in each case.
>
> **Also corrected in the same pass (P2's own corrections, relayed):** the F-1 citation
> `daemon/services/engine/metrics.py:5-6` → **`:4-5`** (two sites: D5.13 and §13) — the F-1 sentence
> is at `:4` and "P6 owns the family ceremony" at `:5`. P2's `job_metrics()` pin correction
> (`tests/unit/test_maintenance_idle_starvation.py:820`) is **NOT APPLICABLE** — this doc carries no
> `:800-804` citation and never cited that file. §3.1 was additionally marked a **MIRROR of P2's
> D2.1** (the canonical spine) with "where the two differ, P2 wins" — P2's D2.1 says the same eight-row
> order, so the mirror holds; the riding-blocks line now names each relocated id's new home.
>
> **One discrepancy reconciled against P2's landed map (flagged, not silently absorbed):** the
> dispatcher table and this section's earlier version listed **D5.1** as relocating; P2's landed §11.2
> keeps **D5.1 in P5** and adds **D5.10** to the relocated set. **P2's landed map wins** (it is the
> document that now owns those bodies, and its G2.13 asserts the 10/16 partition). §15.1 and §15.3 are
> corrected accordingly; §3's strike followed P2's map exactly — D5.1's full body is still here, D5.10's
> is a pointer.

### 15.4 The ari prompt duty lives ONLY here (§11.5) — verified

The prompt-duty text is specified **only in this document's §11.5**. Checked against the current
`phase2-plan.md` (engine-attach edition): its only prompt reference is an Out-of-scope line — "Building
the consumer's ari prompt change (P5 §10.5) or the staged release (P5 §11)" — i.e. it explicitly
DEFERS the duty to this doc rather than restating it, and its rewrite to the report-contract P2 has no
occasion to add prompt text (the report contract is a daemon artifact; the duty is an agent-prompt
artifact). **P2 consumes the report the duty points at; it does not carry the duty.** (The "P5 §10.5 /
P5 §11" ids in that quote are the out-of-scope line's own numbering quirk, carried verbatim; under THIS
doc's numbering they map to §11.5 and §12.) The reasons the
duty belongs HERE and not in P2:

1. The duty's content is coupled to THIS phase's mechanics — the PENDING board item's shape, the
   artifact path convention, `proposed_actions[]`'s data-only contract (D5.15/G5.15) — all of which
   are P5-owned in §15.1. A prompt that says "act on the groups" is unintelligible without the batcher
   that defines a group.
2. The duty rides the DB-versioned prompt lane (§11.5's create→submit→approve→select chain) whose
   observable end-state (a `submitted` prompt version, no `agents/ari/*.md` change) is asserted by
   THIS doc's G5.10/R5.9 — the gate that polices it lives here.
3. P2's own subject list (§15.1, rows 4–9) contains no agent-facing surface; adding the duty there
   would split one artifact's instruction set across two docs — the exact drift this section exists to
   prevent.

Adjudication request answered: I concur with your read. **P5 §11.5 is the ONE place; no relocation.**

### 15.5 One ownership note this table surfaces (recorded, not restructured)

The table's last row cites "this doc's D2.6" for the `engine_runs` write-path pin. **D2.6 is P2's
decision id, not P5's** — P5 has no D2.x. Stated here so the cross-reference is legible rather than
wrong; no body moved.

**⚠ CORRECTED 2026-12-02 (after P2's rewrite landed):** this note previously said the pin "lives in
the (rewriting) P2's D2.6". **That is no longer true.** P2's landed D2.6 is a DIFFERENT decision —
"VERDICT METRICS COUNT JUDGED WRITES, NOT LEDGER ROWS" (`phase2-plan.md` §3) — and the landed P2
contains **zero** occurrences of `stamp_terminal` or `engine/state.py`. The rewrite REPLACED the
engine-attach D2.x family with the report-contract D2.x family, so the id `D2.6` now names something
else. **⇒ The `engine_runs` single-write-path pin (`stamp_terminal` = the ONE writer,
`daemon/services/engine/state.py:134-190`) is now carried by NO phase document's D2.x row.** It is
carried, as a *citation*, by **P4's T4.4** ("the writer (`daemon/services/engine/state.py:141`)") and
by this doc's D5.14/D5.24 (no second insert; `report_sections_failed` rides `error_digest`, never a
second write path). **Recorded as an open item for the planner — not repaired here**, because
repairing it means writing a new P2 D-id (P2's scope) or a new P5 decision (P5's scope), and neither
is a mechanical edit. See §15.6.

### 15.6 Two OPEN ITEMS this pass surfaced — BOTH NOW CLOSED (adjudicated 2026-12-02)

Both were found while applying the four edits against P2's **landed** rewrite. Neither was a mechanical
edit, so neither was repaired inside the reconciliation pass; both were adjudicated afterwards and are
recorded here with their closing home.

**(1) THE ENGINE-ATTACH DESIGN BODY IS NOW UNOWNED.** P2's rewrite replaced its engine-attach subject
with the report contract. P2's landed §11.4 says "**P5 owns it** (D5.4a/D5.5/D5.15/D5.16)" and its
header says the two `JobSpec`s, the boot pass, the kill-switch rider and the late-bound getters are
"P5's". **But P5's D5.4a/D5.5/D5.15/D5.16 carry the DECISIONS, not the attach's construction body.**
The following attach mechanics existed in P2's pre-rewrite D2.x rows and are now carried by **no
surviving file** in this directory (verified by grep across all **thirteen** `learning-engine/*.md`:
`build_learning_engine_specs` → 0 hits; `compose_boot_specs` → 0; `run_boot_pass` → 0;
`assert_dependencies_resolvable` → 0; `first_tick_offset_seconds` → 0; the dormancy **counting spy** →
0): the ONE attachment module + boot pass; `set_executor_and_seed`'s no-op-alias documentation; the
**first-tick staggering** rule (`first_tick_kind="delayed"` + distinct jitter, so the attach does not
add a thundering herd at the 300 s club); the **dormancy proof by counting spy** (not prose); and
`engine_runs`' single-write-path pin (now mis-cited in §15.5 — item (2)). The directory is untracked,
so the pre-rewrite text is **not recoverable from git**.
⇒ **ADJUDICATED 2026-12-02: option (a) — P5 grows a §16 "the attach construction".** Rationale (the
planner's, and it holds): the attach is a decision-and-construction unit whose DECISIONS already live
in P5 (D5.4a / D5.5 / D5.15 / D5.16) and whose IMPLEMENTATION must land in the same phase that owns
the `JobSpec`s; a separate document would split one implementation unit across two files and
reintroduce the drift two passes were spent repairing. **The body now lives in P5 §16** — the ONE
attachment module + boot registration pass (16.0), the three frozen `JobSpec`s (16.1),
`set_executor_and_seed` as a documented no-op alias (16.2), first-tick staggering (16.3), the
counting-spy dormancy proof (16.4), the late-bound getters (16.5), the stale `event.kind` CHECK as
out of scope (16.6) and the `engine_runs` single-write-path pin (16.7), with gates **G5.17–G5.26** (G5.24 = AMD-3's in-process shadow-off attachment proof; G5.25 = the door-off test pack; G5.26 = the staged-boot smoke fences).
**⇒ THIS ITEM IS CLOSED.** The only residue is the sibling correction to P4's D4.12 (the
`checkpoint_blobs` mechanism), which was sent to that worker separately and is not re-litigated here.

**(2) §15.5's `D2.6` CROSS-REFERENCE IS NOW WRONG** (corrected in place, above, with the pin's real
home named: P4's T4.4 + this doc's D5.14/D5.24 **+ P5 §16.7**). The *substance* of §15.5 — "D2.6 is
P2's id, P5 has no D2.x" — still holds; only the pointer to a now-repurposed id was stale.
**⇒ CLOSED:** the pin has a home again — **P5 §16.7** states it as a DESIGN constraint on P4's
column, with the tool-usage drop pattern named as the thing refused.

**Neither item blocks the four edits.** All four are applied and the set is self-consistent about the
RELOCATION (which was the defect this round was commissioned to fix).

---

## 16. THE ATTACH CONSTRUCTION

**Status.** Additive, and the last item of this phase's plan. It is here because of a **documented
orphan**: P2's rewrite (2026-12-02, 11:54) replaced its engine-attach subject with the report
contract, and the attach's **construction body** went with it — no surviving file in
`.agents/shared/planning/learning-engine/` carries it (verified: `build_learning_engine_specs`,
`compose_boot_specs`, `run_boot_pass`, `assert_dependencies_resolvable`,
`first_tick_offset_seconds` and the dormancy "counting spy" each returned **0 carriers** across all
ten `*.md` in the directory; the directory is untracked, so the pre-rewrite text is not recoverable
from git). **Adjudicated 2026-12-02: option (a) — P5 grows the attach construction.** P2's landed
§11.4 asserts "**P5 owns it** (D5.4a/D5.5/D5.15/D5.16)"; this section makes that assertion TRUE
rather than aspirational. The four decisions the attach's shape comes from are already P5's and are
**not re-decided here** — this section supplies the missing CONSTRUCTION.

**Authority.** Same as §1 (the brief as amended by revision-2, as corrected by revision-3). Every code
claim below carries `file:line` and was **re-verified in the worktree**
`/home/nea/ensemble-src-wt-learning-engine` @ `4bf02c122a901333321b704fd7abe1b8ebcfac0b` (house rule
`source-01-never-read-the-checkout`). Where a decision is referenced, the reference is to a decision
**id** — and, per §15.5's lesson, **the id plus its subject is the citation**, because an id changes
subject when its document is rewritten.

### 16.0 The shape of the attach — one module, one boot pass, three specs

**The attach is ONE unit** with three moving parts, and they are not separable:

| Part | What it is | Where it lives |
|---|---|---|
| **The attachment module** | ONE pure builder: `build_learning_engine_specs(config) -> tuple[JobSpec, ...]` — **config in, specs out, no I/O, no registration side-effect**. | NEW: `daemon/services/learning_engine/specs.py` |
| **The boot registration pass** | The specs are registered through the EXISTING engine block, inside a `run_boot_pass` deadline, **fail-soft**. | `daemon/api.py:4220-4306` (the whole-block `try` through the husk `except`; inside `lifespan` — `api.py:884`); the observer registration pass is `api.py:4313-4322` |
| **The executor attachment** | Each spec's `execute_fn` is attached to the engine's execution loop at boot — **unconditionally** (dormancy is carried by SHADOW, not by withholding the executor). | `daemon/api.py:4284-4305` (the husk precedent: `_get_manager` at `:4284-4286`, `set_executor` at `:4287-4297`, `set_dependencies` at `:4298-4301`, the log line at `:4302-4305`) |

**Why the builder is PURE.** `build_husk_recovery_spec(config)` (the precedent,
`daemon/services/husk_recovery.py:274-315`) reads the config and returns a list; it registers nothing.
A pure builder is testable without an engine, without a DB, and without a loop — and it makes the
"three specs, frozen ids" assertion (16.1) a **unit assertion** rather than an integration accident.

**The boot pass, fail-soft, deadlined.** The husk precedent is the template, and it is FAIL-SOFT by
construction: a raise inside the try leaves the observer specs + the pilot executor intact
(`daemon/api.py:4258-4259` — "FAIL-SOFT: a raise leaves the observer specs + the pilot executor
intact (W-6)"; the guarded `try` opens at `:4262`, its `except Exception as _exc` at `:4306`), and the registration pass itself is awaited under
`run_boot_pass(coro, deadline_s, pass_name)` (`daemon/services/engine/boot.py:52-85`), whose docstring
is the contract: *"An expired pass is abandoned, logged at ERROR naming the pass, and boot CONTINUES —
a slow pass never aborts boot. A pass that raises is likewise logged and swallowed."* The deadline is
`config.engine.boot_pass_deadline_seconds` (**default 30.0 s**, `daemon/config.py:3559-3565`,
`ENSEMBLE_ENGINE_BOOT_PASS_DEADLINE_SECONDS`). **The learning-engine attach MUST ride the same
deadline, not a second one** — two deadlines on one boot is two places for a slow attach to hide.

**⛔ The attach does NOT create a scheduler.** There is no new thread, no `while True: sleep(...)`, no
`MaintenanceService` job. The engine's tick loop owns cadence (`daemon/services/engine/execution.py:150-173`).
The standing rule on the board (wi-942c1844): new services on the new core; **never silently fall back
to a legacy loop**; report root-cause defects by name.

### 16.1 THE THREE JobSpecs — ids frozen, parameters owned here, bodies owned downstream

**The ids are FIXED** because three downstream documents already reference them: `phase3-plan.md`
(the cost rollup rides `learning-engine-cost-rollup`), `phase4-plan.md` (the receipt read), and this
document (the report + consumer). A spec id is the ops identity that upserts **BY id**
(`daemon/repositories/engine/models.py:133-141`: "Re-registration upserts BY this id (D1.4) — a rename
is a re-registration with an explicit migration note, never a silent second row") — so two phases
inventing one id would silently create two rows. **`service_tag` is UNIQUE** (`daemon/repositories/engine/models.py:128`,
`uq_engine_jobs_service_tag` — AMD-7), so a duplicate service_tag is a constraint violation at
registration, not a near-miss.

| id | `service_tag` | Executor | Cadence | Shaped by |
|---|---|---|---|---|
| `learning-engine-cost-rollup` | `learning-engine-cost-rollup` | **P3** (the M1 rollup + flush) | hourly | P3's cost spine |
| `learning-engine-report` | `learning-engine-report` | **P5** (T5.3: the lander) | hourly | **D5.4a** (the two-job split) |
| `learning-engine-consumer` | `learning-engine-consumer` | **P5** (T5.4: the four-case gate) | hourly | **D5.5** (the consumer gate) + **D5.6** (the recorded set-once clock — **NO WAIT**, AMD-6) |

**The attach supplies the PARAMETERS; the owning phase supplies the BODY.** Every spec is built from
`JobSpec` (`daemon/services/engine/spec.py:266-281` — the frozen registration record; **no
`execute_fn` field**, by construction: "a spec with no executable makes dispatch structurally
impossible (AMD-1(a))") and `ServiceMeta` (`spec.py:144-184` — the self-describing record whose
`to_row_dict()` projects the `engine_jobs` columns; note the durable column is `metadata` while the
python attribute is `job_metadata`, and `to_row_dict` maps it correctly).

**Per-spec parameter set (the shape the attach fixes):**

- `trigger`: `IntervalTrigger(seconds=3600, jitter_seconds=<distinct>, first_tick_kind="delayed",
  first_tick_offset_seconds=<distinct>)` (`spec.py:190-210`) — the staggering is 16.3.
- `concurrency_class="DB_OFFLOAD"` (`spec.py:276`; the default is also `DB_OFFLOAD`) — the executor is
  a **sync** callable off the loop (`daemon/services/engine/dispatch.py:43-59`; the class REFUSES a
  coroutine function outright: "DB_OFFLOAD refuses coroutine functions; pass a sync callable").
- `max_runtime_s` + `timeout_policy` (`spec.py:274-275`) — **`timeout_policy="cancel"` for ALL THREE specs** (AMD-6: the consumer **does not wait**; there is no extend-wedge, so `"extend"` is WITHDRAWN and `extend_ceiling_seconds` is not needed). The consumer's `max_runtime_s` is the **gate-evaluation budget** — the time to read the clock, evaluate the four cases, and enqueue — not the ari's runtime. `timeout_policy` must be one of `{cancel, extend}` (`spec.py:422`, rule `SPEC_TIMEOUT_POLICY`).
- `kill_switch_key` (`spec.py:281`) — **the same key for all three**: `ENSEMBLE_LEARNING_ENGINE_ENABLED`
  (D5.16; the husk precedent rejected, with its cost disclosed).
- `priority` (0..9 — `spec.py:419`, rule `SPEC_PRIORITY`), `retry_max=0`.

**Validation is not optional.** `validate_spec(spec)` (`spec.py:405-450`) runs on the loop inside
`aregister` and raises `EngineSpecError` with a stable code naming the rule broken — `SPEC_ID`
(no whitespace in the id), `SPEC_SERVICE_TAG`, `SPEC_CATEGORY`, `SPEC_INTERVAL` (seconds ≥ 1 and
finite; `first_tick_kind` ∈ {immediate, delayed}; `first_tick_offset_seconds` ≥ 0 and finite),
`SPEC_MAX_RUNTIME` (> 0), `SPEC_PRIORITY` (0..9), `SPEC_JITTER` (≥ 0), `SPEC_TIMEOUT_POLICY`,
`SPEC_CONCURRENCY` (one of the three classes), `SPEC_RETRY`. **Non-finite numbers are rejected by
EVERY numeric rule** — the guards are negated predicates precisely because a bare comparison admits
`NaN`/`Inf`.

**`aregister` is the correct entry point on a live loop.** `registry.aregister(spec) -> int`
(`daemon/services/engine/registry.py:176-188`) validates on the loop (cheap, pure) and does the DB
upsert via `asyncio.to_thread` (the estate idiom). `registry.register(spec)`
(`registry.py:191-...`) is the **sync** wrapper for pre-loop contexts and **REFUSES on a live event
loop** — "a blocking sync DB write on the loop is exactly the off-loop discipline forbids, so this
wrapper refuses rather than silently blocking." **The boot pass MUST use `aregister`.**

### 16.2 `set_executor_and_seed` IS A NO-OP ALIAS — document it, do not use it

`set_executor_and_seed(job_id, fn)` (`daemon/services/engine/engine.py:278-279`) assigns the **same
dict entry** as `set_executor` (`:275-276`) — both write `self._executors[job_id] = fn`
(`engine.py:65`) and **neither seeds anything**. The name implies a seeding behaviour it does not
have, which is exactly why it is dangerous by name: a reader sees "and_seed" and assumes a job row is
seeded.

**⇒ The attach calls `set_executor` ONLY.** A one-line comment at the definition states the alias's
truth (so the next reader is not misled), and a pack assertion pins that the definition remains a
**single site** with **zero callers** in `daemon/` or `tests/` (verified by grep: the definition only).
**Retirement is a named follow-on**, not v1 work — deleting a public-ish method is a breaking change
with no benefit at zero callers.

### 16.3 FIRST-TICK STAGGERING is MANDATORY, not cosmetic

**The rule:** every one of the three specs carries `first_tick_kind="delayed"` + a **non-zero**
`first_tick_offset_seconds` + a **distinct** `jitter_seconds`.

**Why it is not cosmetic.** The estate's 300 s collision club: **6** of the 12 `CONTINUITY_JOBS` rows
carry `default_seconds=300` (`daemon/services/engine/estate.py` — rows at `:71`, `:79`, `:87`, `:137`,
`:145`, `:161`), and those 12 observer specs are themselves registered at boot
(`daemon/services/engine/boot.py:188-245`, one `IntervalSpec` per row). Three more jobs at the same
cadence would put a **thundering herd** on the same tick — and three DB-touching jobs inside the boot
window would push `readyz` past the **120 s boot SLO** (Emperor-set, 2026-11-21). The engine's own
scheduler exists for this: `first_tick_jitter(job_id, jitter_seconds, seed)`
(`daemon/services/engine/boot.py:103-119`) is **deterministic-by-seed** — `sha256(seed + ':' + job_id)
% jitter` — so it is stable for a given `(seed, job_id)` within a boot and differs across jobs, with
the engine's `boot_id` as the fresh seed each boot.

**The mechanics.** `compute_first_tick_offset(job_id, trigger, seed)` (`boot.py:122-...`) sums the
delayed offset with the per-job jitter; `immediate`/unset contribute 0 before jitter. The offset is
**projected at registration** into the cache as `first_tick_due_offset_s`, and `_is_due`
(`daemon/services/engine/execution.py:263-291`) reads it on the first tick (`last_run_at is None`),
falling back to the legacy delayed-only computation for a cache that predates it.

**The husk precedent** (`daemon/services/husk_recovery.py:300-307`): `jitter_seconds=30` +
`first_tick_kind="delayed"` + `first_tick_offset_seconds=120`. **The three learning-engine specs
MUST NOT share one offset** — same offset + same interval = same tick = the herd re-created with a
constant. Distinct offsets AND distinct jitters.

**THE SIX NUMBERS (AMD-9 — authored at the architecture stage and landed here):**

| spec | `first_tick_offset_seconds` | `jitter_seconds` | window `[offset, offset+jitter)` |
|---|---|---|---|
| `learning-engine-report` | **210** | **45** | `[210, 255)` |
| `learning-engine-cost-rollup` | **480** | **60** | `[480, 540)` |
| `learning-engine-consumer` | **900** | **120** | `[900, 1020)` |

**THE THREE WINDOWS ARE PAIRWISE DISJOINT.** `[210,255)`, `[480,540)`, `[900,1020)` share no point —
so the projected offsets are distinct for **every** boot seed, and G5.19's distinctness assertion is
**STRUCTURAL, not probabilistic** (the prior body's "distinct offsets AND distinct jitters" was
necessary but NOT sufficient: two overlapping windows can project to the same total for some seed —
the overlap case the reviewer named).

**Every offset is > the 120 s boot SLO** (210 > 120; 480 > 120; 900 > 120), so the first tick cannot
land inside the boot window. **Every window is clear of the husk band** (`[120, 150)`) and of the
estate's **300 s collision club**. **The order is report → rollup → consumer** — so the consumer's
first tick has both a pending batch (the report has landed) and the token facts (the rollup has run).

**The prior body's "five values" is corrected to six**: three specs × (a distinct non-zero
`first_tick_offset_seconds` + a distinct `jitter_seconds`) = **six** numbers.

### 16.4 THE DORMANCY PROOF IS A COUNTING SPY, NOT PROSE

**The shipped posture** (`daemon/config.py:3490-3506`, the `EngineConfig` docstring): **`enabled=True`
+ `shadow_mode=True` + zero `USE_ENGINE` flags ⇒ "registered, observing, executing nothing."**
`shadow_mode`'s own description: "compute due-ness and record `would_fire`/`SKIPPED_SHADOW` evidence
while `execute_fn` is NEVER invoked."

**The mechanism, read at the source.** In `_dispatch_one` (`daemon/services/engine/execution.py:436-452`):

```python
executor = self.engine._executors.get(job_id)
shadow = self.shadow_active or executor is None
if shadow:
    reason = "SHADOW"
    await self._stamp(job_id, cache, spec, started_iso, skip_outcome(reason), reason, ...)
    cache["skips_by_reason"][reason] = ... + 1
    return
```

⇒ an attached executor under `shadow_mode=True` **returns before the dispatch branch** — the
`execute_fn` is never called. `shadow_active` (`execution.py:75-100`) is a **live** read: the env tier
wins when EXPLICIT, an ABSENT key means the config tier decides, and the read is live so an explicit
shadow flip takes effect on the next tick with no restart. `SHADOW` is a member of the **closed**
`SKIP_REASONS` vocabulary (`daemon/services/engine/state.py:22-38`) ⇒ the label can never become
free-text.

**⇒ THE PROOF IS A SPY.** A counting spy on each `execute_fn` — N invocations observed ⇒ the test
fails. **A paragraph asserting "v1 produces nothing" is NOT a proof, and it is FALSE as stated:**
the dormant posture produces **3 `SKIPPED_SHADOW` run rows per interval tick** (~72 rows/day at a 1 h
cadence, per spec). "Zero rows" is the false-dark shape S4 (a structural zero reported as a store
property); the honest number is 3/interval **with the reason `SHADOW`**, and that is what the report's
posture line says.

**What a reviewer OBSERVES after merge:** the three registration rows at
`GET /api/engine/jobs` (`daemon/routers/engine.py:213-...`, the paged, filtered inventory — the door
answers 200/401/302, never 503, on live) · `SKIPPED_SHADOW` run rows per due tick per spec (the
`engine_runs` rows carry `outcome="SKIPPED_SHADOW"`, `skip_reason="SHADOW"`) · **ZERO** report
artifacts under `<data_dir>/reports/learning-engine/` · **ZERO** board items authored
`daemon:learning-engine` · **ZERO** enqueues on `system_background_queue`.

**What "acceptance" means when the feature cannot produce output.** The acceptance criterion for a
dormant attach is **NOT** "the feature works" — it is **"the feature is provably INERT"**:
(a) the spec is registered (visible in the inventory); (b) the tick computes due-ness and records the
would-fire/skip evidence; (c) the executor is **provably never invoked** (the spy); (d) nothing
downstream is produced (zero artifacts, zero board items, zero enqueues); (e) the ONLY way to make it
produce anything is a **flag flip the USER owns** — the engine-arc ceremony (brief C2). **A reviewer
who reads "acceptance" as "the report appears" has misunderstood the phase.**

### 16.5 LATE-BOUND GETTERS, NEVER CTOR-CAPTURE

**The mechanism.** Dependencies are declared via
`set_dependencies(job_id, [DependencyRef(label=..., getter=...)])`
(`daemon/services/engine/engine.py:282-283`; read back with `get_dependencies(job_id)`, `:285-286`).
`DependencyRef` (`daemon/services/engine/guardrails.py:42-56`) is a dataclass with a `label` and a
`getter: Callable[[], Any]`; its own docstring is the rule: **"``getter`` is called at the moment of
due-ness on EVERY attempt — never at construction. Returning `None` means 'not (yet) resolvable'."**

**The resolution site** is the tick, not the wiring: `resolve_at_due(refs)`
(`guardrails.py:71-88`) — *"Call each getter NOW (at due-evaluation time). Never constructor capture. A
spy on the getter proves N calls for N due-evaluations (AC1)."* It is called from
`_dispatch_one` (`execution.py:348-351`), and a missing dependency stamps **`SKIPPED_DEP_MISSING`**
(counted every tick) and escalates to dead after `DEP_MISSING_DEAD_FACTOR` (2) consecutive intervals
(`execution.py:352-400`; `guardrails.py:33-35`).

**The husk precedent is the template** (`daemon/api.py:4284-4303`): the manager is LATE-BOUND — the
getter reads `manager` at CALL time (never captured at wiring time), exactly like the pilot's
`get_dependency_bus as _get_pilot_bus`; and the comment says why: *"AC-C15 (n-d): the manager is
LATE-BOUND — the getter reads ``manager`` at CALL time (never captured at wiring time)."*
`build_husk_recovery_executor(..., manager_getter=...)` carries the same seam
(`daemon/services/husk_recovery.py:1030-1042`).

**⇒ THE ATTACH'S RULE:** every dependency the three executors need is declared as a `DependencyRef`
with a getter that reads its singleton **at tick time**. **A ctor-captured singleton is the
born-dead trap** — it is `None` at construction (the manager is not built yet) and stays `None`
forever, and the lane reads as "attached but never runs", indistinguishable from unattached.

**The boot-wiring assertion** is the belt-and-braces: `assert_dependencies_resolvable(specs_with_deps)`
(`guardrails.py:106-127`) is a **pure** function (no DB, no logging, no mutation) that calls each
getter once at boot and records the unresolved labels; the engine block logs **one ERROR per
unresolved dependency plus a summary line** (`daemon/api.py:4359-4376`). **The attach's specs MUST be
included in that assertion's input list** — an assertion that does not see the attach's dependencies
cannot police them.

### 16.6 THE STALE `event.kind` CHECK — NAMED AS OUT OF SCOPE (a debt note, not a task)

The `event` table's DDL carries `CHECK(kind IN ('message_received', 'processing_started',
'processing_completed', 'processing_failed', 'child_completed', 'child_failed',
'instance_completed', 'error'))` — **8 kinds** (`daemon/migrations/versions/20260412_000002_create_event_table.sql:14-19`).
The `EventKind` enum has **18 members** today (`daemon/repositories/event/models.py:12-...`: the
`MESSAGE_RECEIVED` … `ROOM_PURGED` set, including the six declared-silent kinds that were RETIRED on
2026-11-22 per `RETIRED_EVENT_KINDS` in `daemon/services/event_registry/catalog.py`).

**⇒ NAMED, NOT FIXED, AND NOT IN THIS PHASE.** Rationale: (a) the CHECK is a **historical DB
constraint**; widening it is a schema change with a backfill question (existing rows carry the retired
strings — the column is a plain `str` and no reader parses via `EventKind(value)`), which is an
event-registry lane's change and needs its own migration + backfill analysis; (b) **no learning-engine
spec is `Event`-triggered** — all three are `IntervalTrigger`s, and `JobSpec.event_kind` is
deliberately NOT a FK/CHECK into `event.kind` (the engine's fence F-6,
`daemon/repositories/engine/models.py:55-58`); (c) the CHECK cannot bite this attach, so fixing it would
be an unforced change inside a planning commission that lands no code.
**It is a DEBT NOTE for the developer**: the first lane that emits a 9th kind will hit it, and it
should be named as such in that lane's brief.

### 16.7 THE `engine_runs` SINGLE-WRITE-PATH PIN

**`stamp_terminal(repository, stamp)` (`daemon/services/engine/state.py:134-190`) is the ONE write
path**: it appends the run row **FIRST** (the durable claim record) and then stamps the mutable job
row; a failure between the two leaves the audit row present and the job row stale — the tick logs
ERROR and continues. Its docstring: *"THE ONE write path: append one ``engine_runs`` row + stamp
``engine_jobs``."* Each write is independently diagnosed (a dedicated ERROR naming the job and the
write class, then a re-raise so the per-job handler converts the tick to `FAILED_BACKOFF`).

**⇒ The attach's constraint on P4:** when P4's additive `instance_id` arrives (D4.9 / T4.4), it is
added to `TerminalStamp` + `EngineRun` and written **by this function** — **not** by a second insert,
and **not** resolved-then-dropped at the boundary. **The engine does NOT drop `instance_id` at its own
ledger boundary**, and the pattern it refuses is named: the tool-usage tap resolves the instance per
batch (`daemon/services/tool_usage_observation.py:459-466`, `:476-481`) and then the ledger boundary
**drops** it — by **frozen signature**, not by a `del` of a resolved value: the sink's signature has
**no `instance_id` parameter** (`:255-262`) plus `:270 del` and the key tuple at `:271`. That is a
**deliberate drop** on that lane; on the engine's substrate it would be the exact defect the receipt
exists to detect.

**`engine_runs` is NOT behind `limits.metrics_enabled`** — it is the engine's own append-only,
restart-safe substrate, and the attach's dormancy evidence lives there.

### 16.8 §16's acceptance gates

| ID | Gate | Measurement |
|---|---|---|
| **G5.17** | **The three specs are REGISTERED and VISIBLE.** | After boot, `GET /api/engine/jobs` lists `learning-engine-cost-rollup`, `learning-engine-report`, `learning-engine-consumer` — three rows, each with its own `service_tag` (the UNIQUE column, `uq_engine_jobs_service_tag`). A re-registration of an identical spec **echoes** the stored version (the DB-grounded no-op echo, `registry.py:230-247`) rather than bumping it. |
| **G5.18** | **THE COUNTING SPY PROVES ZERO EXECUTOR INVOCATIONS.** | Under the shipped posture (`enabled=True` + `shadow_mode=True`), a spy on each of the three `execute_fn`s records **0 invocations** across N due ticks, while `engine_runs` accumulates **`SKIPPED_SHADOW` rows** (`skip_reason="SHADOW"`) — one per due tick per spec. The spy asserts **3×SKIPPED_SHADOW rows AND 0 invocations**, not "zero rows". |
| **G5.19** | **The first ticks are delayed AND staggered — and the three windows are PAIRWISE DISJOINT.** | (i) every spec's first tick is delayed (offset > 0) and past the **120 s boot SLO**; (ii) the three `[offset, offset+jitter)` windows — **`[210,255)`** (report), **`[480,540)`** (rollup), **`[900,1020)`** (consumer) — are **pairwise disjoint**, so the projected offsets are distinct for **every** boot seed. **The prior body asserted only that the offsets and jitters are DISTINCT, which is WEAKER: two OVERLAPPING windows can project to the same total.** The gate asserts the disjointness of the windows themselves, not the distinctness of two numbers. (iii) each window is clear of the husk band (`[120,150)`) and of the estate's 300 s collision club; (iv) the order is report → rollup → consumer. |
| **G5.20** | **THE GETTER RESOLVES AT TICK TIME, NOT AT WIRING TIME.** | A spy on the dependency getter counts **N calls for N due-evaluations** (`guardrails.py:71-88`'s own AC1), and **zero** calls happen during wiring except the boot-wiring assertion's single pass. A late-bound getter that returns `None` at wiring time and a value at tick time still resolves ⇒ the lane is not born-dead. |
| **G5.21** | **`set_executor_and_seed` IS NOT CALLED ANYWHERE IN THE ATTACH.** | `grep -rn "set_executor_and_seed" daemon/services/learning_engine/ daemon/api.py` returns **0** hits in the attach's own code; the definition remains a **single site** with zero callers, and the alias's docstring states the truth. |
| **G5.22** | **THE ATTACH FAILS SOFT.** | A fixture that raises inside the attach's builder leaves the engine's observer specs + the pilot executor **intact** and the boot **completes**; the registration pass is awaited under `run_boot_pass` with `config.engine.boot_pass_deadline_seconds` (default 30.0 s), and an expired pass logs ERROR naming the pass and **boot CONTINUES**. |
| **G5.23** | **THE SINGLE-WRITE-PATH PIN HOLDS.** | `grep -rn "append_run\|stamp_job_outcome" daemon/services/engine/` shows the run-row append reachable **only** through `stamp_terminal`; `engine_runs` has **no** second writer; and (once P4's column lands) `instance_id` is written **by that one function** — the engine does not drop it at the ledger boundary. |
| **G5.24** | **AMD-3'S SECOND DORMANCY PROOF — THE IN-PROCESS SHADOW-OFF ATTACHMENT PROOF.** | **AMD-3 pairs G5.18 with a second, independent proof, because `shadow = shadow_active or executor is None` (`daemon/services/engine/execution.py:440`) makes the dormant evidence unable to distinguish **"attached but shadowed"** from **"never attached"** — the counting spy proves registration and inertness but **not attachment**. The gate: construct `EngineService` against a **throwaway DB repo** with `shadow_mode=False`, the learning-engine kill key **ON**, N due ticks; the spy observes **executor invocations > 0** and **artifacts land**. Run **in-process** (never against live), so the proof does not depend on the user-owned flip. | Together G5.18 + G5.24 prove **both** halves: inert under the shipped posture, and genuinely ATTACHED when shadow is off. |
| **G5.25** | **THE DOOR-OFF TEST PACK — `test/packs/learning_engine_door_off_acceptance.sh` — the five commission assertions, GATED rather than asserted in prose.** | With `limits.metrics_enabled=false` (the live default) a **rendered report is valid**: (i) every value is a 4-tuple or `UNMEASURABLE`; (ii) `door_state` reports the door **LIVE** with the knob's true scope (the census/exposition gate), never "the door is dark"; (iii) the report **claims no liveness** it cannot see — `own_posture` reads the engine's own substrate, not the metrics door; (iv) the **posture line** renders all three labelled facts; (v) **a DORMANT artifact reads `own_posture=dormant` and CLAIMS NO LIVENESS** — **FIXTURE:** the pack renders the report with the engine in the shipped dormant posture (`enabled=True` + `shadow_mode=True`) and the metrics door off; **FIELDS/PREDICATES ASSERTED:** the rendered `posture_line.own_posture == "dormant"`, `posture_line.source_per_signal` names the ENGINE's own substrate for every signal (never the metrics door), and the artifact contains **no** arrival, fire, closure or cost claim it has not measured — **"the first report is a silence" is a TESTED property, not a hope**. **REGISTRATION (the pack is a GATE, so it is REGISTERED):** the pack is registered in **`.agents/tester/PACKS.md`** (the house pack registry) by the **tester lane**, and **this gate asserts the registration** — the pack file exists AND `.agents/tester/PACKS.md` lists it — **an unregistered pack is an unenforced gate**; every pack in this programme carries the same registration clause. |
| **G5.26** | **THE STAGED-BOOT SMOKE IS FENCED — §12.4 item 10's six fences, ASSERTED, not assumed.** | The stage-smoke fixture runs with a `mktemp -d` `FAKE_HOME` + escape guard; a **per-variable** `POSTGRES_*` scrub (never `env -u POSTGRES_*`); `ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0` **pinned explicitly**; `data_dir` at scratch; no ambient-env print; the one proxy LLM call stubbed. A fixture asserts each fence is **IN EFFECT** (the ambient `POSTGRES_DB` is absent, the sweep guard reads `0`, the resolved HOME is the scratch dir) — a fence that is only written down is not a fence. |

### 16.9 What §16 does NOT own

§16 supplies the attach's **construction** only. It does not re-decide the four decisions the attach's
shape comes from (**D5.4a** the two-job split · **D5.5** the consumer gate · **D5.15** the kill-switch
rider · **D5.16** the kill-switch-key semantics) — it cites them. It does not own the executors'
**bodies** (P3 owns the rollup's; P5's §4 owns the report's and the consumer's). It adds **no table,
no column, no migration file** (`engine_jobs` / `engine_runs` already exist —
`daemon/migrations/versions/20261121_120000_create_engine_jobs.sql`,
`20261121_120001_create_engine_runs.sql`; on PostgreSQL their schema comes from
`SQLModel.metadata.create_all`, per the `.sql` header). It adds **no metrics family and spends no
settings flip** (D5.13/D5.14: the program's single `+1` is P3's). It changes **no** door, FE, sampler,
census or exposition body. And it fixes **nothing** in the event table (§16.6).

**The open item §15.6 raised is CLOSED by this section:** the attach's construction body now has a
home (P5 §16). The sibling-phase correction to P4's D4.12 (the `checkpoint_blobs` mechanism — a two-step
reclamation, not a 168 h blob TTL) was sent to that worker separately and is **not** re-litigated here.
