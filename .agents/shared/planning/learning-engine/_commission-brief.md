# Learning Engine — commission brief (INPUT ONLY, not a deliverable)

**Status:** dispatch input for the planning workers. This file restates the commission as relayed
to the planning lane. It is NOT a plan document and carries no plan content of its own. Where this
file and a worker's inference disagree, this file wins for *content*; the worker wins for *structure*.

**Tree:** `/home/nea/ensemble-src-wt-learning-engine` · branch `feature/learning-engine` · base
`4bf02c122a901333321b704fd7abe1b8ebcfac0b`.

**Sibling doc conventions to match:** `../central-polling-engine-study/` (decision-report,
phase2-design, census-periodic) and `../engine-arc-phase1/` (plan-overview + phaseN-plan + decisions).
Phase docs use: header (`Depends on:` / `Feeds:`), `1. Objective`, `2. Scope` (In/Out),
`3. Decisions` (table: ID · Decision · Rationale (anchor) · Rejected), `4. Task decomposition`
(ID · Task · Outcome · Files/anchors), `5. Effort` (low/high + basis), `6. Fences that constrain the
design`, `7. Dependencies`, `8. Parallelism`, `9. Risks / mitigations`, `10. Acceptance gates
(measurable)`.

---

## AUTHORITY AND PROVENANCE (binding for every doc)

The commission came from the FRONT DOOR (Ari) on the Emperor's STATED GOAL. The Emperor's words are
credited ONLY where an in-tree artifact attributes them (e.g. `engine-arc-phase1/plan-overview.md:3`
"BUILD (Emperor overrode gate-hold ...)") or where a passage is explicitly marked EMPEROR VERBATIM.
Everything else is a front-door instruction or a probe finding; quoted lines reach this lane via the
front door and are credited as QUOTED BY THE FRONT DOOR. Cite board items / POK rows / plan docs with
their OWN stated provenance; never upgrade them. Every plan doc carries an "Authority" section stating
this.

Goal as relayed: the ensemble runs a self-audit over its own knowledge/experience machinery; every
change to a memory mechanism keeps that census truthful; report→action closure is MEASURED, not
asserted. Two mandated signals: CAPTURE ADMISSION and STALENESS ("can it still be true — how would
anyone know?" — quoted via the front door). Quoted principle: "an honest gap beats a fabricated
number." Quoted commission line (via the front door): "work efficient for the task we already did
once."

---

## THE OPENING: TWO PARAGRAPHS, IN THIS ORDER (plan-overview only, but every doc inherits the facts)

**P1 — THE DARK-SWITCH REGISTRY IS THE REPORT'S FIRST SECTION** (the review's strongest conclusion,
relayed): THE REVIEW WAS ALREADY DONE ONCE — the PM's POK audit (job f86519a0) produced a semantic
gate that LANDED and was never switched on (`pok_gate.semantic_enforcement=false`; OFF for the entire
ledger history). The house has built a great deal of machinery with its SWITCHES OFF; the most
expensive repeat is RE-DOING a remediation already built and left dark. The registry: for every
managed key / feature flag / enable-guard / install-artifact governing a working mechanism — live
value (from the REAL surface, per-type read method cited, never from a listing), what it would enable
if on, what it costs to turn on, what depends on it. Metrics: `switches_off_count`;
`gated_mechanisms_disabled_fraction` (denominator = mechanisms that HAVE a gate). SEVEN SUBTYPES with
different fixes — S-OFF (flip a key) · S-UNREACHABLE (grant a capability) · S-UNCALLED (wire a caller
or retire) · S-DEGENERATE (real input, not a switch) · S-UNSHIPPED (release-payload change) ·
S-SET-BUT-SOURCELESS (fix producers) · S-UNPERSISTED (add a column). Eight named instances, PROVISIONAL
until verified at their read sites: `pok_gate.semantic_enforcement` (S-OFF) · `limits.metrics_enabled`
(S-OFF; auth-OFF is a second switch) · skill-keeper lacks `skill_injection` so the A/B strategy is
unreachable and no winner was EVER selected (S-UNREACHABLE) · POK embedding mint hook zero callers,
embeddings table 0 rows (S-UNCALLED) · `last_verified` refreshed by a no-op echo, "verification as
decoration" (S-DEGENERATE) · tool-usage allow-list artifacts never shipped into the release payload
(S-UNSHIPPED) · `snapshot_create_enabled` set but the granting families cannot produce
(S-SET-BUT-SOURCELESS) · warm/cold receipt not persisted per instance (S-UNPERSISTED). Only a quarter
of the dark machinery is actually switched off — a registry that says "switch off" for all eight
mis-prescribes the fix for six. Read sources per type: MANAGED_KEYS (26 entries,
`settings_service.py:253`; values via the FULL dotted path — a prefix-dropped key reads as absent),
DB-only keys (`pok_gate.*` via `read_gate_switches`), env knobs (`ENSEMBLE_ENGINE_ENABLED` /
`ENSEMBLE_ENGINE_SHADOW_MODE`, `SERVICES_*_USE_ENGINE`, `ENSEMBLE_HUSK_RECOVERY_MODE` — daemon env or
the engine "boot posture" log line), install artifacts (`releases/current/tool-usage-artifacts/*.json`),
capability grants (`agents/<agent>/meta.json` `tools.allow`), code call-site counts. A switch whose
READ SITE is dark is DARK, not OFF.

**P2 — THE REFRAME:** this house ALREADY contains self-audit surfaces that find real defects (the
hourly disk surface `disk-threshold-maintenance-90` independently rediscovered a classifier defect the
review also found). The failure is that they are INVISIBLE, UNCOORDINATED and UNSUMMARISED. THE
ENGINE'S CASE IS VISIBILITY AND CONSOLIDATION, NOT INVENTION.

---

## EVIDENCE BASE (project history entries; every probe finding with file:line)

`cf16e7db` (dark-switch registry + subtypes; instance-attribution split; metrics-knob provisional
answer) · `a04f36cc` (door decisions M1–M6: own-substrate signals; priced knob proposal; threshold key;
ENSEMBLE-35 call; receipt join key; atomicity) · `a1729f28` (delivery accounting; FOUR censuses
disagreeing by method) · `69bb6a1c` (review substance relayed; disk surface = COORDINATED) · `76240a89`
(attribution corrections; `limits.metrics_enabled` EXISTS = false/default; atomicity decision) ·
`da6a26ad` (surface census: ~123 surfaces — 65 schedule rows/45 daemon loops/13 engine jobs; each fire
= 2 job rows; "stopped" means DISPATCHED; the listing hides armed alarms by design; standing rule on
board wi-942c1844) · `d70d0db6` (POK cap: enforced 2048 vs stored daily snapshot; tightening headline
FALSE-DARK; verify_count structurally 0 while last_verified live 983/1057; false-dark shapes S1–S5) ·
`ba20195e` (cost: NO token/USD surface; usage_metadata captured at `graph.py:3890` then DROPPED; M1
ledger = root-gap fix; lane wall-clock measurable; managed key = 1 entry + 1 field + pin 26→27,
fail-soft) · `c09f5741` (engine core EXISTS: `daemon/services/engine`, 16 modules, wired at boot,
DORMANT in live; event registry is a catalog NOT a bus; kill-switch half-fixed; 26 legacy loops named) ·
`f9ec7548` (consumer path: bg-ari consumer and 12h backoff DO NOT EXIST — all build items; background
queue = the only single-flight primitive, idle-gated, no clock; `shared_meta_kv` is PER-TREE;
`releases/<v>/` evictable) · `7dcd2fd4` (`task_schedule_list` is agent-scoped + unpaginable).

POK rows: `self-audit-01/02/03`, `staleness-01`, `admission-01`, `nest-control-01` (consumer model —
DOCTRINE, created by leader from the brief; not code).
`nest-control-01` body verbatim: "Background ari = the routine consumer: ONE spawn per 12h, each
consumes the WHOLE accumulated batch; clock runs from the prior instance's TERMINATION; never two in
flight; escalation NEVER throttled; ledger keyed by batch id."

---

## HARD CONSTRAINTS (decisions already made — do not re-litigate; cite them)

**C1 ATTACH, DON'T BUILD A SCHEDULER.** All recurring learning-engine work attaches to the EXISTING
`daemon/services/engine/` as JobSpecs via `registry.aregister(spec)` + `set_executor(job_id, fn)`;
template `husk_recovery.py:272-315`; boot wiring `api.py:4269-4310`. `register(spec: JobSpec) -> int`
one positional frozen dataclass; `IntervalTrigger`; `concurrency_class="DB_OFFLOAD"`; `kill_switch_key`.
Standing rule on the board (wi-942c1844, provenance unstated): new services on the new core; NEVER
silently fall back to a legacy loop; report root-cause defects by name.

**C2 SHIPS DORMANT.** Engine-wide shadow ⇒ an attached executor is SKIPPED_SHADOW and observer-only
produces nothing ⇒ v1 is FULLY INERT until the engine-arc flag flip (a pending ceremony the user owns).
v1 accepts this. State it in the overview's first paragraph. A per-job shadow override is the NAMED
UPGRADE PATH (architect's call), not v1.

**C3 KILL-SWITCH RIDER.** `EngineService.start()` ticks unconditionally; with `ENSEMBLE_ENGINE_ENABLED=0`
it still writes `engine_runs` + `engine_jobs` per due job. Gate the tick on enabled. Also note for the
developer: `set_executor_and_seed` is a no-op alias; the event table `CHECK(8 kinds)` is stale vs the
18-member enum.

**C4 CONSUMER (three-role model per the brief).** 12h backoff throttles the CONSUMER, never the report;
reports land IMMEDIATELY as PENDING board items; the escalation path is NOT throttled; each call
consumes the WHOLE pending batch (chunked-FIFO, ≤8 reports/≤40 actions); single-flight lease per
deployment keyed on the prior consumer's TERMINATION (clock starts on termination, not spawn).
Mechanism: an engine JobSpec (hourly) whose executor evaluates the gate — ≥12h since the prior
consumer-ari's termination AND pending batch non-empty — then enqueues an ari job on
`system_background_queue` (concurrency_limit=1; `blueprint_job_helper.py:77-99` precedent). Clock: the
engine job WAITS for the ari instance so `engine_runs.finished_at` IS the termination (`instances` has
NO terminal timestamp column); on restart mid-wait the run is cancelled, so the gate ALSO skips if a
RUNNING consumer ari exists. Ari never spawns instances ("background" is a queue alias); the consumer is
an ari instance (board is ari-only).

**C5 BATCH ATOMICITY.** Unit = ACTION GROUP (`group_id` + `depends_on` per action, same-group only;
default each action its own group). Batcher packs WHOLE groups FIFO under the caps, never splits a
group. One report's INDEPENDENT actions may split across batches. WORST CASE one group > 40 actions:
pulled at assembly and ESCALATED (reason `group_exceeds_batch_cap`, dedup per report, counted
`oversized_groups_total`) — never chunked, never cap-exceeded, never head-blocking. Starvation
impossible (head always dispatchable). Half-execution impossible (disposition DONE or FAILED never
PARTIAL; mid-group failure re-queues the whole group, retry cap 2; validate phase = idempotency guard).
ONE board item per GROUP. Cross-report dependencies by re-audit, never chaining.

**C6 DISPOSITION LEDGER = A JOIN, NOT A TABLE:** the join over board items by batch tag, rolled up per
group. Fallback ONLY if the board cannot carry per-group rows: one new table + its migration file
(blueprint rule). Name the decision. Limits: `board_list` caps at 200, no offset; notes not exposed in
list.

**C7 RECEIPT-AS-A-JOIN.** Join key shape `(instance_id, slug, injected_at)`; NO ROW carries both today
(`report_injection` lacks slug; the POK injection leg lacks instance_id). Fix = ALTER ONE primitive +
its migration file, NOT a new table; the plan carries both alter candidates; the doorjoin probe names
the cheaper. The C/D split: a mechanism WITH instance attribution can have a receipt (skills YES via
`skill_usage_records.instance_id`; reports YES via `report_injection.instance_id`); one WITHOUT cannot
(POK NO) ⇒ UNKNOWN, never a guess. "C-or-D unresolved" = ONE bucket; B-vs-D and A-vs-E carried;
recurrence undercount is structural. Review answers to encode: critical notes are LEADER-MEDIATED
(76/76 by leader) ⇒ a note-lesson is a B for a family that did not write it; the warm/cold receipt is
NOT in a queryable per-instance column.

**C8 REGISTRY CENSUS — DIRECT TABLE READ, NEVER `task_schedule_list`** (agent-scoped; cap 100
newest-first; hides armed alarms behind stopped ones). Sources: schedules TABLE across EVERY agent +
job queue (fires carry `dispatch_intent{kind:"schedule-fire"}`) + `engine_jobs` (13) + code-derived
daemon loops (14 MaintenanceService + 13 sweep lanes + standalone, named in c09f5741/da6a26ad) + board
output homes + DB views (`dump_lane_heartbeat`: missing = RED). DEDUP KEY `(source_kind, source_id)` +
ALIAS table (`CONTINUITY_JOBS` maps legacy loop → engine observer spec); each fire = 2 job rows.
"stopped" ≠ dead. Named class: ARMED ONE-SHOT. The registry reports ON ITS OWN ACCURACY. FOUR censuses
disagree by method (58 tool/3 agents vs 65 table/all agents; 8 vs 9 armed —
`central-maintenance-weekly-v2` agent_id unresolved; 20 stack-dump instant lower bound vs 45
code-derived upper bound): EVERY count is emitted as `(value, method, coverage, timestamp)` — never a
bare number; the review's stack-dump census is a SEED cross-checked against the table read.

**C9 EMISSION VOCABULARY = false-dark shapes S1–S6:** S1 two-ceilings/two-populations · S2
stale-snapshot-survives-restart · S3 headline-describes-dark-behavior · S4 structural-zero-reported-as-
store-property · S5 denominator-wrong-by-construction · S6 key-queried-by-wrong-name-reads-as-absent;
plus census FD-1..7. Mandated signals with concrete form: STALENESS = two labelled legs
(`last_verified` coverage LIVE; gate `verify_count` DARK until `semantic_enforcement` ON — never report
dark as never-verified); CAPTURE ADMISSION = reachability denominator + ineligible bucket
(`pok_family_full` cannot fire for 332 no-family-key rows). Verdict metrics count JUDGED WRITES, not
ledger rows.

**C10 METRIC SPINE = THE REVIEW'S SEVEN, NOT A PARALLEL SET.** The front door states the review
specified SEVEN implementable metrics (name · surface · computation · EXISTS|CREATE: EXISTS =
computable today = READ scope; CREATE = must instrument = BUILD scope) plus a CUT LIST (anything cut is
NOT built, even if an earlier brief proposed it). The CONTENT has NOT reached this lane. Define exactly
SEVEN SLOTS with those four fields + a CUT-LIST table; mark every slot "TO FILL FROM THE REVIEW'S SPEC
— reconcile on relay"; populate only from a citable probe finding, labelled PROVISIONAL; do NOT treat
the cost probe's M1–M7 as "the seven". On relay, any provisional metric outside the seven moves to the
cut list with evidence, and the report names which earlier proposals did not survive. The classifier
(A–E buckets) likewise: a TABLE-DRIVEN TEST HARNESS (definitions as data) with the ONE known rule
wired — "no receipt ⇒ UNKNOWN, never a guess" — and A–E marked "TO FILL FROM THE REVIEW'S TESTS —
reconcile on relay"; if review tests and implementation disagree on any shape, reconcile explicitly.

**C11 COST SPINE.** Lane-hours = per-lane wall-clock sum (`task.started_at`→`completed_at`), ROUGH with
the coverage caveat (320 task rows / 6,457 instances). TOKENS not USD. M1 = per-LLM-call token ledger —
THE ONE NEW TABLE the cost spine requires: written at `graph.py:9842/:9900/:10311/:10340`
(`instance_id` in scope `:9646`) from `usage_metadata` (`:3890-3944`) as a NEVER-RAISES NON-BLOCKING
sink; HOT-PATH RISK named for the reviewer. Rollup = recursive CTE over `instances.parent_id` (NOT
`instance_hierarchy`). Tiny rider: fix the stale MANAGED_KEYS prose census (`settings_service.py`
`:80/:91/:226`).

**C12 THE ENGINE'S SIGNALS DO NOT DEPEND ON THE METRICS DOOR.** `limits.metrics_enabled = false`
(default, no override). All five signals are WRITTEN to the engine's OWN substrate: liveness →
`engine_runs` (freshness + posture outcome; `GET /api/engine/jobs/{id}`); arrival → board items by batch
tag + the report artifact's write; per-mechanism fires → the receipt join over each primitive's own
table; `report_action_closure` → the disposition-ledger join + `engine_runs` for the consumer; cost →
task timestamps + M1. The door is an OPTIONAL publish path; the report carries a posture line
(own-posture, door-state, source-per-signal). NAMED FINDING `METRICS-DOOR-DARK-BY-DEFAULT` with TWO
switches (the knob; auth-OFF ⇒ `/api/metrics/*` 503 via `_require_auth_on`) and a PRICED proposal for
the user: restart not required for the knob; resource cost unknown (publication-only ⇒ negligible —
collection already runs in-RAM at 15s/10s; collection-gated ⇒ read `resource_instance_sample`);
security cost evidence-backed (knob ON in auth-OFF exposes internals ⇒ a PACKAGE with auth); token cost
none. Provisional answer to "blinds the door or only the exposition": EXPOSITION-ONLY — state as
provisional.

**C13 THRESHOLD — NAMED AND KEPT.** KEY `limits.learning_engine_token_budget_per_batch`; int tokens;
default 0 = UNARMED (measure and publish only); `requires_restart=FALSE`, read LIVE at every consumer
gate (`read_gate_switches` precedent) so a DB override tightens it without rebuild or restart; who:
`settings:write` (the user's decision line). Semantics: B=0 → implements, never asks. B>0, predicted <
B → implements, never asks. B>0, predicted ≥ B → STOPS auto-implementing that batch and ESCALATES the
whole batch (unthrottled; leaves the FIFO; queue not blocked). Overrun (actual ≥ B, predicted < B) →
the batch COMPLETES, overrun published, next gate uses the actual. Autonomy throttled, delivery never.
Publish per report: B, per-batch actual (last N), rolling 7-day sum, B/7-day ratio. Mechanics: 1
registry entry + 1 LimitsConfig field + pin 26→27.

**C14 REPORT CONTRACT.** Portable; secret-free (names + sha256 prefixes); NO daemon action — proposed
actions only; carries (in order) the DARK-SWITCH REGISTRY, the census with its accuracy statement, the
two mandated signals, lane-hours (rough) and tokens (M1, or "UNMEASURABLE" honestly if M1 is judged out
of v1), the false-dark labels emitted, the consolidation map, the posture line, and `proposed_actions[]`
with `group_id`/`depends_on`. The engine provides the SINGLE front-door read (pending + ledger in one
call).

**C15 DELIVERY BUDGETS — "unified and shown":** the review found FOUR silent budgets (POK 8 rows/2,900
chars; skills 1–2; blueprint 16-of-35 sections; metadata 16,384 chars). Unify into ONE stated budget
per carrier and SHOW each in the report (delivered vs exists). Posture-agnosticism: the report is valid
in dormant/shadow/live and states its own posture.

**C16 CONSOLIDATION MAP** with four placements per surface (ABSORBED / COORDINATED / UNTOUCHED /
RETIRE): `disk-threshold-maintenance-90` = COORDINATED (hourly, real reader, confirmed independent
finding; same-conclusion detection raises confidence and collapses the duplicate; cadence left alone;
TEMPLATE for "existing self-audit surface with a real reader"). ENSEMBLE-35 / central maintenance
(`central-maintenance-weekly-v2`, Sunday 03:30 ICT) = DECISIVE: BUILD the production spine on the
engine; COORDINATE the weekly maintenancer as reader + contributor; NOT absorb (the census/report must
be deterministic and daemon-attached; the maintenancer's run is an LLM lane that ACTS on findings; it
consumes the report and contributes its RESULTS to the registry; RESULTS-ingest format = open item). The
26 legacy loops + 13 engine jobs = COORDINATED via census (the engine-arc owns their migration; the
learning engine SEES them). Derive the NINE carriers from code and place each; derive the FOUR places
the one doctrine lives and name the arbitration point; derive your own remediation ordering (the
review's R1–R10 is an increment).

---

## REVIEW SUBSTANCE (relayed by the front door; cite as "review finding, relayed")

Skills 941 rows; injection serving DEACTIVATED bodies 43/43; A/B never selects a winner; workers in NO
POK audience set while writing 237 of the by-author census. Snapshots: tester 72.7%, developer 0/95,
sonic 0/11 and 0/9; llmproxy probe snapshot search 0 hits; NO usefulness instrument. NINE carriers; ONE
doctrine in FOUR places, no arbitration; FOUR silent budgets. Acceptance table: metadata+blueprint+
critical notes DELIVER; POK fires with the WRONG PAYLOAD; snapshot fires with 0 hits; RAG + context dir
have NO call and NO receipt. Part C: D=3, B=1–2, A=1, E=2, C=0 — stops at D because the JOIN does not
exist. False greens: write gate dark; verify_count=0; POK BM25-only with 0 embedding rows and a
zero-caller mint hook; permanently-empty allow-list column; `limits.metrics_enabled=false`; wedge
surface 100% performance/0% knowledge. HEADLINE: the prior remediation LANDED AS DOCTRINE, NOT
BEHAVIOUR.

---

## DELIVERABLES

Under `.agents/shared/planning/learning-engine/` in the worktree:
`plan-overview.md` (Authority section; the two opening paragraphs; scope = BUILD items stated honestly;
phases with dependencies; risks; the dormant-until-flip statement; open decisions for the architect) ·
phase plans P1..P5 · `decisions.md` (every decision with its evidence pointer) ·
`consolidation-map.md` (every surface with its placement and reason) · `dark-switch-registry.md` (the
seed: the eight instances with provisional subtype, read source, fix class; to be verified).

Markdown only; no code; no commits; no promote. Design the WHAT and the phases; implementation details
belong to the developer. Phases sized for one developer instance each, sequenced within a 3-instance
budget. The plan ends with a staged-release + staged-verification item (NO live promote; the ceremony
is the user's).
