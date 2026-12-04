# Consolidation map — every self-audit surface, every carrier, and the arbitration gap

**Status:** deliverable of the learning-engine planning lane. Companion to `phase2-plan.md` (this
lane's phase doc) and to the sister lanes' `phase3-plan.md` / `phase4-plan.md` / `phase5-plan.md`.
**Authority:** the commission brief (`_commission-brief.md`, C16 in particular) **as amended by**
`_revision-2-addendum.md`, **as corrected by** `_revision-3-errata.md`. Where they disagree the later
file wins. Every probe finding is cited as "probe finding, relayed"; every code claim carries
`file:line` and was **re-verified in the WORKTREE** `/home/nea/ensemble-src-wt-learning-engine` @
`4bf02c122a901333321b704fd7abe1b8ebcfac0b` (house rule `source-01-never-read-the-checkout`; the main
checkout is detached at `bf4bfde6e720` where several cited files do not exist — checking there yields
FALSE CONTRADICTIONS). No Emperor words are quoted: none are attributed in-tree for this surface.

**What this file is.** Brief C16 asks for a map in which **every surface gets ONE of four placements**
(ABSORBED / COORDINATED / UNTOUCHED / RETIRE) with its reason, plus the derivation of the carriers,
the derivation of the four places the one doctrine lives, and the naming of the arbitration point.
It is a **placement document, not a build plan**: nothing here proposes code.

---

## 1. HEADLINE — THE ARBITRATION GAP, NAMED

> **`plane_workspace_discipline` is asserted in FOUR carriers and NOTHING reconciles them — and the
> seam cannot even detect the duplication, because there is no content-hash comparison anywhere in
> `daemon/services/context_messages.py`.**

That is the report's headline (addendum §9, binding) and this map's arbitration point. The evidence:

| # | Carrier | How it reaches the turn | Anchor (verified) |
|---|---|---|---|
| 1 | **The POK store** | a POK row whose slug/body asserts the discipline, admitted per-view through `admit_view` | `daemon/services/pok_injection.py:318-329` (admission), rendered by `build_pok_context_message` (`daemon/services/pok_context.py:71-110`) |
| 2 | **The project-metadata carrier** | it is **literally in `POK_METADATA_ALLOWLIST`** ⇒ the same fact is **DESIGNED to be injected TWICE in the same turn** | `daemon/services/context_messages.py:1159-1173`; the key is a member at **`:1162`**; it also appears in the shed order at `:1187` |
| 3 | **The critical notes** | cn `5c1d9535` asserts the same discipline as a critical note | probe finding, relayed (cn id); carrier path `daemon/services/critical_notes_selection_orchestrator.py:151-158` → `context_messages.py:2874-2882` |
| 4 | **The dispatch system context** | the front door's own dispatch text carries the rule | probe finding, relayed |

**Proof of absence** (re-verified in the worktree, not relayed):

| Check | Result | Anchor |
|---|---|---|
| `grep -rn 'arbitrat\|precedence'` over the five context files (the five files, named per `phase4-plan.md` D4.11: `daemon/services/context_messages.py`, `daemon/services/context_block.py`, `daemon/services/joined_room_context.py`, `daemon/services/pok_context.py`, `daemon/services/pok_injection.py`) | **exactly TWO unrelated hits** — one is a docstring line about truncation precedence (`daemon/services/context_messages.py:963`), the other is `daemon/services/pok_injection.py:501` (fusion ranking within ONE view) | verified |
| `grep -c 'hashlib\|sha256' daemon/services/context_messages.py` | **0** — there is not even a content-hash comparison at the seam to DETECT duplication | verified |
| the only cross-block logic | `_dedupe_turn1_skills` (`daemon/services/context_messages.py:2086`, used at `:2727` and `:3131`) — **within** the skills mechanism only | verified |
| the one generic observation surface | `_make_context_message` (`daemon/services/context_block.py:37-43`) records only what was **INCLUDED**; exclusions are discarded inside each builder (P4 D4.6) | verified |

**A second instance of the same gap** (so this is not a one-off): `source-01-never-read-the-checkout`
is duplicated into skill bodies ⇒ **POK's own admission renders two assertions of the same invariant
adjacently with no merge** (POK text is rendered verbatim per entry, `daemon/services/pok_injection.py:620-628`).

**Why this is the headline and not a footnote:** an arbitration gap makes every downstream number
ambiguous. If the same rule arrives twice, a "captured the doctrine" count double-counts, a staleness
verdict can be true in one carrier and false in another **in the same turn**, and a reader who edits
one carrier has no signal that a second copy still asserts the old value. It is the mechanism-level
twin of the false-dark family: the system reports a state it cannot actually know.

**What this map does about it:** it **places** the gap (§3, the `ARBITRATION` row; scheduled as rank 9 of §7) and **does not build an
arbiter** (P4 D4.11: P4 names it; the map places it; a fix is a separate commission with its own
blast-radius analysis — a dedupe at ONE seam would hide the cross-carrier defect rather than close it).

**The exclusions route is a SHARED ASSUMPTION this map inherits and states** (addendum §5, binding).
There is **no generic receipt decision point**: `assemble_context_messages`
(`daemon/services/context_messages.py:2528`) has **eight per-mechanism seams**, the generic OUTPUT shape
is uniform, and **every EXCLUDED set is discarded inside its own builder** before control returns — POK
discards per-unit cost on rejection (`daemon/services/pok_injection.py:506` region — the overflow computation; the budget-fit predicate `_fits` is at `:409-413`, and the per-unit discard sites are `:451-452` / `:482-483` / `:560-565`; re-synced 2026-12-05 — the prior `:410-414` was the `_fits` predicate), the blueprint's
`ScopeOutcome.detail` is computed then dropped (`daemon/services/context_messages.py:2518-2519`), RAG's
`MatchedFile` scores are dropped (`daemon/services/context_messages.py:2959` region). **Route A — N
per-mechanism receipts — is v1; Route B — a Receipt accumulator threaded through each builder's
admission call — is REJECTED for v1** and priced at P4 D4.6/D4.6a/D4.6b (POK + critical notes + project
metadata IN; blueprint + RAG + snapshot OUT; Route B is the widest-blast-radius refactor in the
program and buys no measurement value until the receipt substrate exists). **This constrains what P5
can promise**, so it is stated here rather than only in P4: the report may show each budget as
**delivered-vs-exists** but must **not claim a cut-set** (§5).

**A structural limit the map records and does NOT try to close** (addendum §8, binding): the USED
stage is closed for **exactly one** mechanism — skills (`skill_usage_records`, per-skill-AT-COMPLETION,
not per-turn). POK's USED stage is **structurally unrepresentable** (`access_count` is query-path only;
the ledger records injection, not use; there is no `pok_feedback` tool), and RAG / snapshot / blueprint
/ project-metadata / critical-notes / memoir have **no usage table, no feedback hook, no per-item access
log**. ⇒ the **D bucket is not computable in principle for most carriers**, which is *why* the
handed-over baseline reads `D=0-BY-PROOF`. It is a **STRUCTURAL LIMIT, not a gap to be closed**; the
one wired rule survives: **"no receipt ⇒ UNKNOWN, never a guess."** (Classifier ownership: **P2**
(`phase2-plan.md` D2.9/D2.10/D2.11) — the bucket table, the evidence refusal and the UNKNOWN rule are
P2's; **P4 D4.7 is the INPUT** that distinguishes `D-BY-PROOF` from `D-UNKNOWN`, and P5 renders the
resulting labels. The map does not re-derive it.)

---

## 2. THE CARRIER ENUM — 9 (spec) / 15 (repo-wide constants) / ~16+ (injectors, OPEN)

Brief C16 says "derive the NINE carriers from code". The review's **NINE is a SPEC number, not a
code-derived count** (addendum §6, binding). Three counts exist at this tree and they are **not the
same set**:

| Count | What it is | Source | Derived or declared? |
|---|---|---|---|
| **9** | the review's carrier population | review substance, relayed | **DECLARED (spec)** — do not present as derived |
| **15** | `CONTEXT_KIND_*` definitions, repo-wide | 13 in `daemon/services/context_messages.py:131-246` **plus** `CONTEXT_KIND_JOINED_ROOM` (`daemon/services/joined_room_context.py:66`) **plus** `CONTEXT_KIND_POK` (`daemon/services/pok_context.py:53`) | **DERIVED** (grep, 15 definition sites) |
| **~16+** | `[SYSTEM CONTEXT: …]` injector SITES | see the table below | **DERIVED BUT OPEN** — the census is not closed |

### 2.1 The 15 `CONTEXT_KIND_*` constants (the enum source — addendum §6 binding)

| # | Constant | Value | Producer/site | Note |
|---|---|---|---|---|
| 1 | `CONTEXT_KIND_PROJECT` | `project` | `context_messages.py:131`; built at `:1454` (`Related Project`) | also carries the allowlisted POK metadata (§3) |
| 2 | `CONTEXT_KIND_SHARED_CONTEXT` | `shared_context` | `:132`; builder `:1709`, injected at `:2959-2966` (`Shared Context`) | RAG / `.md` heuristic matches |
| 3 | `CONTEXT_KIND_AUTO_LOAD_SKILLS` | `auto_load_skills` | `:133`; `:1775` (`Auto-Load Skills`), inline wrapper `:1837` | |
| 4 | `CONTEXT_KIND_SKILLS` | `skills` | `:134`; `:2045` (`Skills`) | the ONLY carrier with a closed USED stage (P4 D4.7) |
| 5 | `CONTEXT_KIND_TASK_CONTEXT` | `task_context` | `:135`; stamped by the messaging path (`daemon/tools/instance.py:130` caps it at 4,000 chars) | |
| 6 | `CONTEXT_KIND_BLUEPRINT` | `blueprint` | `:136` | scope-trimmed; `ScopeOutcome.detail` discarded |
| 7 | `CONTEXT_KIND_PROJECT_SCOPE_GUIDE` | `project_scope_guide` | `:137`; builder `:1593` | |
| 8 | `CONTEXT_KIND_SHARED_META_KV` | `shared_meta_kv` | `:145`; builder `:1620` | |
| 9 | `CONTEXT_KIND_SYMPTOM_REPAIR` | `symptom_repair` | `:191`; stamped `daemon/services/symptom_repair_engine.py:1010` | |
| 10 | **`CONTEXT_KIND_CHILD_REPORT_CHECK`** | `child_report_check` | `:205` — **NO PRODUCER** | **THE NAMED DEAD CONSTANT** (§2.3) |
| 11 | `CONTEXT_KIND_SNAPSHOT_DIGEST` | `snapshot_digest` | `:216`; wrapper `:277` | budget #6 |
| 12 | `CONTEXT_KIND_MEMOIR` | `memoir` | `:226`; `daemon/services/memoir_briefing.py:863` | |
| 13 | `CONTEXT_KIND_MEMOIR_REFRESH` | `memoir_refresh` | `:246` | |
| 14 | `CONTEXT_KIND_JOINED_ROOM` | `joined_room` | `daemon/services/joined_room_context.py:66`; builder `:418` | **outside `context_messages.py`** — the review's 13 undercounts |
| 15 | `CONTEXT_KIND_POK` | `pok` | `daemon/services/pok_context.py:53`; builder `:71`; message `:110` | **outside `context_messages.py`** |

**A 16th-and-17th kind-shaped string live OUTSIDE the `CONTEXT_KIND_*` vocabulary** and are carried
here so the enum's boundary is honest: `compacted_context` (`daemon/compaction.py:1143`,
`COMPACT_NOTE_POST_SWAP_CONTEXT_KIND`) and `compaction_notice` (`daemon/compaction.py:2044`,
`COMPACTION_NOTICE_CONTEXT_KIND`). They are `context_kind` values with **no `CONTEXT_KIND_*`
constant** — a naming split, not a missing carrier. `"compaction_request"` is a third
(`daemon/graph.py:13760`), also constant-less.

### 2.2 The injector sites — DERIVED, and the census is **OPEN** (E6, binding)

Twelve `[SYSTEM CONTEXT:]` sites were known; **eight more were missed by the probe** (E6). All are
listed here rather than folded into a count: (rows 14–16 re-synced +66 at `856e9944` on 2026-12-05; the original probe lines were `graph.py:5191`/`:5265`/`:5277`)

| # | Site | Title | Verified |
|---|---|---|---|
| 1 | `daemon/services/context_messages.py:1454` | Related Project | ✓ |
| 2 | `daemon/services/context_messages.py:1593` | Project Scope Guide | ✓ |
| 3 | `daemon/services/context_messages.py:1620` | Shared Meta KV | ✓ |
| 4 | `daemon/services/context_messages.py:1709/1712` | Shared Context | ✓ |
| 5 | `daemon/services/context_messages.py:1775` | Auto-Load Skills | ✓ |
| 6 | `daemon/services/context_messages.py:2045` | Skills | ✓ |
| 7 | `daemon/services/context_messages.py:277` | Agent Snapshot Digest (wrapper) | **MISSED by the probe** ✓ |
| 8 | `daemon/services/context_messages.py:1837` | Auto-Load Skills (inline wrapper) | **MISSED** ✓ |
| 9 | `daemon/services/pok_context.py:71/110` | Project Operating Knowledge | ✓ |
| 10 | `daemon/services/memoir_briefing.py:863` | Memoir | ✓ (**`:667` is NOT a carrier** — E5: it is `return capture_provenance_class_name(...)`) |
| 11 | `daemon/services/joined_room_context.py:418` | Team Room | ✓ |
| 12 | `daemon/compaction.py:1154` | Compacted Context | **MISSED** ✓ |
| 13 | `daemon/compaction.py:2054` | Compaction Notice | **MISSED** ✓ |
| 14 | `daemon/graph.py:5257` | Completion Check Nudge | **MISSED** ✓ |
| 15 | `daemon/graph.py:5331` | Final Report Reminder | **MISSED** ✓ |
| 16 | `daemon/graph.py:5343` | Final Report Reminder (second site) | **MISSED** ✓ |
| 17 | `daemon/services/room_nudge.py:373` | Team Room Nudge | **MISSED** ✓ |

**Plus six non-`[SYSTEM CONTEXT:]` injectors** (they carry a `context_kind` or ride a different
envelope): task context (`daemon/tools/instance.py:130` → `instance_messaging.py:5058` region),
symptom repair (`symptom_repair_engine.py:1010`), the attestation pair
(`daemon/services/attestation_resolver_activation.py:193` — the `[SYSTEM CONTEXT: Child Report Check]`
**string twin** of the dead constant), the RAM `set_injection` lane
(`daemon/manager.py:5406-5425`), and the persona system prompt
(`daemon/loader.py:989` `compose_system_prompt`, assembled `:1027-1083` — a system prompt, not a
`HumanMessage`).

**⇒ The injector count is OPEN. Do not print "16".** Print `~16+ (open, 8 sites added 2026-12-02)` and
carry the table. A closed count here would be an S5 shape (denominator wrong by construction) — and an
injector appended tomorrow would silently invalidate it.

### 2.3 The dead constant — named, with its mechanism

`CONTEXT_KIND_CHILD_REPORT_CHECK` (`daemon/services/context_messages.py:205`) has **NO PRODUCER**.
Verified exhaustively: every hit outside the definition is a **READ** —

- `daemon/services/attestation_resolver_activation.py:94` (import), `:551` and `:804`
  (`kwargs.get("context_kind") == CONTEXT_KIND_CHILD_REPORT_CHECK`);
- its **string twin** `_CHILD_REPORT_CHECK_PREFIX = "[SYSTEM CONTEXT: Child Report Check]"`
  (`attestation_resolver_activation.py:193`), plus the note-shaped detector `_is_child_report_check_note`
  (`:529`);
- the predicate-side source prefix `CHILD_REPORT_CHECK_SOURCE_PREFIX`
  (`daemon/repositories/message_queue/predicates.py:76`) — a queue-source string, not a context kind.

The mint site is gone and the file says so (`daemon/services/context_messages.py:192-205`; the
retirement note is `daemon/services/context_block.py:134-143`, D-CTD-7, 2026-09-18). **The constant is
RETAINED on purpose** so the resolver still recognises note-shaped messages older agents preserved
through compaction. **Placement: UNTOUCHED (with a documented reason)** — retiring it would break a
live read path.

---

## 3. THE ONE DOCTRINE IN FOUR PLACES — the duplication inventory

Beyond `plane_workspace_discipline` (§1), the map records **what each carrier is allowed to say** and
**what nothing enforces**:

| Carrier | Placement | Reason |
|---|---|---|
| POK store (`plane_workspace_discipline` row) | **COORDINATED** | it is the canonical home; it must keep asserting the rule |
| Project metadata (`POK_METADATA_ALLOWLIST` member, `context_messages.py:1162`) | **COORDINATED — WITH THE DUPLICATION DISCLOSED** | the allowlist is `frozenset` of 11 exact names + the `plugin_*` prefix (`:1159-1173`); removing this key would be a deliberate one-line data change and is **not** this plan's call — but the double-injection must be STATED, not discovered |
| Critical notes (cn `5c1d9535`) | **COORDINATED** | critical notes are LEADER-MEDIATED (76/76 by leader — brief C7) ⇒ the note is a *decision record*, not a second source of the rule |
| Dispatch system context (front-door text) | **UNTOUCHED** | it is the operator's own words; a plan must not rewrite a dispatch preamble |

**The missing fifth placement — `ARBITRATION` — is the gap.** It is not one of the four placements;
it is the *absence* of a fifth role. Recording it this way keeps C16's four-value contract intact while
naming what C16 does not contain.

**What an arbiter would have to own** (priced here so a future commission can size it): (a) a
content-hash per carrier block, computed at the seam (`context_messages.py` has **zero** today); (b) a
precedence rule per fact-family (which carrier wins on conflict); (c) a divergence signal (the same
fact, different content, same turn). P4 D4.6b prices the *receipt* refactor that a hash-per-block would
also need — the two are the same refactor and should be scoped together. **Direction: BUILD LATER, NOT
IN THIS PROGRAM.**

---

## 4. PLACEMENTS — the self-audit surfaces (C16's four values)

Counts are emitted as **(value, method, coverage)** per C8's census discipline — never a bare number.

| Surface | Placement | Reason | Evidence |
|---|---|---|---|
| **`disk-threshold-maintenance-90`** (hourly disk surface) | **COORDINATED** | hourly, has a REAL reader, and **independently rediscovered a classifier defect the review also found** ⇒ same-conclusion detection RAISES confidence and collapses a duplicate. Cadence left alone. It is the TEMPLATE for "an existing self-audit surface with a real reader". | brief C16; probe-relayed identity (the surface is a board/critical-note fixture, not a code module at this tree — no source hit for the slug) |
| **ENSEMBLE-35 / central maintenance** (`central-maintenance-weekly-v2`, Sunday 03:30 ICT = Saturday 20:30 UTC, cron `30 3 * * 0`) | **COORDINATED — as reader + contributor, NOT absorbed** | the production spine must be **deterministic and daemon-attached**; the weekly maintenancer is an **LLM lane that ACTS on findings**. It consumes the report and contributes its RESULTS to the registry. `RESULTS`-ingest format = an OPEN item. | brief C16; the schedule row is probe-relayed (the string appears at this tree only in tests: `tests/test_scheduler_api.py:2102`, `tests/unit/test_maintenance_rearm.py:90`) |
| **The 26 legacy loops** | **COORDINATED via the census — the engine-arc owns their migration** | the learning engine **SEES** them; it does not own their conversion. `SERVICES_<MODULE>_USE_ENGINE` is the per-module ownership flag and every one is unset today (`daemon/services/engine/dualpath.py:1-15`) | brief C16; history `c09f5741` names the 26 loops (relayed) |
| **The `engine_jobs` rows** | **ABSORBED into the census** | **12** `CONTINUITY_JOBS` observer rows (`daemon/services/engine/estate.py:67-…`, verified by parse: 12 `job_id=` entries) + **1** native spec (`husk-recovery`, `daemon/services/husk_recovery.py:300`) = **13** rows today; P2's attach takes it to **16** | verified by parse of `estate.py` + `husk_recovery.py` |
| **`MaintenanceService` registered jobs** | **COORDINATED — visible, not migrated** | **14** `.register(` call sites in `daemon/manager.py` (`:4843`–`:5216`), measured by grep over `manager.py` only (coverage: one process). Each is a maintenance-tier job, not an engine job. The census must NOT count a `MaintenanceService` job and an engine observer of the same module as two surfaces — the **dedup key** is `(source_kind, source_id)` with an alias table (C8) | verified count, single-file coverage |
| **Sweep modules** | **COORDINATED** | **9** files named `*_sweep.py` under `daemon/services/` (`boot_subprocess_sweep`, `eligible_pending_sweep`, `job_lock_sweep`, `maintenance_boot_sweep`, `orphan_watcher_sweep`, `stale_pause_sweep`, `stale_running_sweep`, `upgrade_journal_sweep`, `watch_reconcile_sweep`) — a **lower bound** on the loop population, not a census | verified by `ls`, coverage: filename only |
| **`dump_lane_heartbeat`** (the backup lane's liveness view) | **COORDINATED — the missing-view rule** | the Postgres view is the *only* liveness signal for the dump lane and it lives in the DB, not in code: **missing ⇒ RED**. The census must treat an absent view as a FAILED lane, not as "no data" | `scripts/audit/dump_lane_staleness.py:123-131`; the view DDL appears in `tests/unit/tools/test_upgrade_db_preflight.py:127` (test fixture, as the production DDL is DB-side) — probe-relayed for the live object |
| **The checkpoint-reclamation lanes (THREE routes + a BYTES guard)** | **COORDINATED — an existing self-audit family the map must SEE** | E2 (itself corrected) establishes **three** blob-reclamation routes and a **bytes guard**, and each has a real reader. The map that omitted them would hide the very surfaces it exists to find. (1) **Op B2 terminal-thread reap, default 24 h** — `_reap_terminal_threads` (`daemon/services/maintenance.py:2577-2645`, dispatched `:2213-2219`), `DEFAULT_TERMINAL_REAP_HOURS = 24` (`:403`), one-transaction `adelete_thread` over checkpoints + writes + **blobs** (`:2610-2611`), batch 50 (`:406`), kill-switch `ENSEMBLE_CHECKPOINT_TERMINAL_REAP` (`:390`); (2) **Op B 168 h checkpoint TTL** (`daemon/constants.py:170` → `maintenance.py:2496-2512`); (3) **Op E anti-join prune** (`maintenance.py:2983`, `daemon/checkpoint_adapter.py:1031+`) + the **UN_GATED backstop job** `checkpoint_backstop_prune` (`maintenance.py:328`, `run_backstop_prune` `:3039`, kill-switch `ENSEMBLE_CHECKPOINT_BACKSTOP` `:410`); (4) the **`checkpoint_blobs` BYTES guard** (`maintenance.py:451-465`, `pg_total_relation_size` + TOAST via `reltoastrelid`, default alert threshold **32 GiB** at `:472-477`) — a dead-tuple-BLIND bloat class where `n_dead_tup` reads zero on a relation carrying ~29 MB heap + ~39.1 GiB TOAST. ✔ verified | E2 (corrected edition); the three ops + the guard are all reader-bearing, so none is INVISIBLE — what is missing is a **single summarised view**, which is exactly the engine's case (P2's opening P2 paragraph) |
| **The review's stack-dump census** | **COORDINATED — a SEED cross-check, never the answer** | the table read is authoritative; the stack dump is a second opinion. FOUR censuses disagree by method (58 tool/3 agents vs 65 table/all agents; 8 vs 9 armed; 20 lower bound vs 45 upper bound — relayed) ⇒ every count carries `(value, method, coverage, timestamp)` | brief C8/C16 |
| **`task_schedule_list`** | **RETIRE (as a census source)** | agent-scoped, cap 100, newest-first, hides armed alarms behind stopped ones — **never** a census source. The schedule TABLE is | brief C8 |
| **The metrics door / census / exposition** | **UNTOUCHED** | **the door is LIVE**: 21 of 37 families served `state="live"` over HTTP on 2026-12-02 (scoped token, minted + revoked, verified — probe finding, relayed). What is dark is the census-idiom families (F18/F21/F7), the checkpoint singles, F24, and the exposition body — **not the door** | addendum §1; `grep metrics_gate daemon/routers/metrics.py` = **0** |
| **The engine's zero-family state** | **UNTOUCHED — P6 owns the ceremony** | "no `ensemble_engine_*` family is registered here (F-1). P6 owns the family ceremony." | `daemon/services/engine/metrics.py:5-6` |
| **The 18-member `EventKind` enum** | **COORDINATED — never a boundary** | `EventKind` has **18** members (verified by AST parse of `daemon/repositories/event/models.py:12-120`); the SQLite `CHECK(kind IN (...))` lists **8** (`daemon/migrations/versions/20260412_000002_create_event_table.sql:14-19`) and is stale. The engine's `event_kind` is deliberately NOT a FK/CHECK into it (fence F-6, `daemon/repositories/engine/models.py:55-58`) — so the staleness is a registry-lane concern, not an engine blocker | verified by parse + file read |
| **The nine mechanisms the report counts** | **COORDINATED — the carrier enum is §2** | derived as 15 constants / ~16+ open injectors, not as "nine" | §2 |

---

## 5. THE SIX DELIVERY BUDGETS — observability class per budget

C15's "FOUR silent budgets" is superseded (addendum §7). The tally is **3 / 3 / 2** (E7):

| # | Budget | Where | Count in-band? | Structured receipt field? | What is LOST | Anchor (verified) |
|---|---|---|---|---|---|---|
| 1 | `POK_BLOCK_MAX_CHARS` 2,900 + `POK_BLOCK_MAX_ENTRIES` 8 | POK admission | **YES** — `"(N more entries not shown — use pok_query for the full view)"` | **NO** | **which** budget cut a row; the excluded SLUGS | `daemon/services/pok_service.py:154`, `:156`; hint at `daemon/services/pok_injection.py:621-628` |
| 2 | `max_inject_skills=2` | skill search | **NO** — the drop happens inside the search and never reaches the injector | **NO** | the dropped candidates' ids (the count itself is structural) | `daemon/config.py:6735`; drop at `daemon/services/skill_search_service.py:1682` (`:1691` is the LOW_MATCH window) |
| 3 | `SCOPE_TAU` 0.70 + `BUDGET_TOKENS_CL100K` 2338 + `max_results` 5 | blueprint scope | **NO** — observable only as PROSE | **NO** — `ScopeOutcome.detail` is **computed then discarded** | `retained_trimmable_paragraphs`, `area_paragraphs`, `scoped_chars`, the fired rule | `daemon/services/_blueprint_scope.py:80`, `:105`, `:152-171`; `max_results=5` at `daemon/services/blueprint_matcher.py:162`, `:188`; detail dropped at `daemon/services/context_messages.py:2518-2519` |
| 4 | `POK_METADATA_SECTION_CAP_CHARS` 16,384 (+ key cap 2,000) | project metadata | **YES** — `_omitted_metadata_keys` | **NO** | the shed ORDER | `daemon/services/context_messages.py:1222` (const), `:1223` (tail key), written `:1367`, `:1414`, `:1428` |
| 5 | `_CRITICAL_NOTES_DEFAULT_SECTION_CHAR_CAP` 12,000 + `tail_cap` 6 | critical notes | **YES** — `"(N additional notes not shown — use project_cn_list for the full view)"` | **NO** | which keys | cap at `daemon/services/context_messages.py:868`; `tail_cap` at `daemon/services/critical_notes_selector.py:66`; hint at `context_messages.py:1089`, `:1098` |
| 6 | `SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS` 25,000 | snapshot digest | **NO** — the hint names the CEILING, not a dropped count | **NO** | everything structured (no flag / count / offset) | `daemon/services/context_messages.py:269`, hint `:280-284`, gate `:382-424` |

**Two drops happen BEFORE admission, not one** (E7): the skills slice (`skill_search_service.py:1682`)
**and** the blueprint matcher's `max_results=5` (`blueprint_matcher.py:162`/`:188`). Both are
**search-result caps, NOT delivery budgets** — the skills carrier is **unbounded in bytes** once
selected, and the blueprint block is bounded downstream by the token budget, not by the matcher.

**The binding conclusion is unchanged and must be stated WITH the tally** (E7):
**NO budget cut is observable as a STRUCTURED receipt field at any seam.** An in-band prose count is
not a receipt field: it is rendered text, it carries no machine-readable cut-set, and it is
unreachable from any table. P4 D4.6a prices which carriers v1 surfaces (POK, critical notes,
project-metadata IN; blueprint, RAG, snapshot OUT).

**Naming corrections carried here:** `POK_METADATA_SECTION_CAP_CHARS`'s name is a **historical
artifact** — there is no second 16,384 budget; the "16,384" is one cap, not two.
`SNAPSHOT_DIGEST_INJECTION_CEILING_TOKENS` (25,000) was **unnamed** by both the review and the earlier
lane — it is budget #6.

---

## 6. THE FALSE-DARK LABEL SET — S1–S6, FD-1..7, and ONE NEW LABEL

The brief froze `S1–S6` + census `FD-1..7`. This map adds **one** label and says so explicitly, as a
decision (the brief requires that an extension be declared):

| Label | Shape | Where it bites in this map |
|---|---|---|
| S1 | two ceilings / two populations averaged into one number | a "carrier count" without §2's three-population split |
| S2 | stale snapshot survives a restart | a census read from a boot-time snapshot after a registration changed |
| S3 | headline describes dark behaviour | "the metrics door is dark" (it is **LIVE** — §6) |
| S4 | structural zero reported as a store property | "the engine produces nothing" (it writes 3 `SKIPPED_SHADOW` rows/interval — P2 D2.10) |
| S5 | denominator wrong by construction | a closed injector count (§2.2), an unqualified lane-hours figure |
| S6 | key queried by the wrong name reads as absent | a prefix-dropped managed key; `limits.metrics_enabled` read without its full dotted path |
| \* **S7** | **switch-scope misread** — a switch that reads as "the mechanism is off" while it gates only a FRAGMENT of it | see below |

**\* NEW LABEL S7 — DECLARED EXTENSION (decision D-CM-1).** The brief froze `S1–S6`; adding S7 is a
deliberate extension, not an oversight, and is recorded as a decision so a reviewer can reverse it.

> **S7 — SWITCH-SCOPE MISREAD:** a switch whose OFF state is read as "the mechanism is off" while it
> actually gates only a fragment (one family, one collector, one response body), leaving the rest of
> the mechanism live. The reader's inference is wrong in the *safe-looking* direction, which is why it
> survives review.

**Its instance:** `limits.metrics_enabled = false` (the unoverridden default — `daemon/services/settings_service.py:550-558`)
reads as "metrics are off". It is not a door gate: the door is **LIVE** and answers, and the knob
gates only (a) the census tick (`daemon/services/metrics_census.py:355-363`), (b) the exposition
listener body (`daemon/services/metrics_listener.py:482-493`), and (c) **F24's AND** — the only family
whose sink ANDs the global gate (`daemon/services/metrics_query/wiring/w5.py:60-65` and the real read
at `:205`; `w5.py:55`/`:179` are DOCSTRING lines, E5).

**Two further wording corrections this map enforces** (E1, E4):

1. **"Never switch-GATED" means never REFUSES** — not "never reads the switch". The door reads it
   **transitively**: `provider.census_enabled` → `CensusSampler.gated` → `metrics_census.py:363` →
   `metrics_gate.metrics_enabled()` (`daemon/services/metrics_query/provider.py:119-132`). The switch can
   only **DARKEN a family** with the reason `{"state":"dark","reason":"census_gated"}`
   (`daemon/services/metrics_query/availability.py:99-100`). **It can never refuse a request.**
2. **The 503 is REACHABLE.** `api_router.include_router(metrics_router)` is **UNCONDITIONAL**
   (`daemon/api.py:7267`); `app.state.auth_config` has exactly **two** assignment sites, both
   auth-guarded (`daemon/api.py:7144` inside `if auth_enabled:`, and `:3828` in the lifespan) ⇒ in
   auth-OFF neither runs and `_require_auth_on` raises 503 (`daemon/routers/metrics.py:139-155`, whose
   docstring calls it "The D3 fail-closed posture"). **On live the D6 act is ONE switch because
   `ENSEMBLE_AUTH_ENABLED=true` is set in the env tier, so `auth_config` is populated and the door
   never 503s. The 503 path itself is REACHABLE and is the designed fail-closed contract for the
   auth-OFF posture; it is not a dead branch.** `cn 09934459` is **FALSE** (anomaly `c319a1e2` filed —
   probe finding, relayed).

**One dark-switch subtype re-typed** (E3): the eighth instance's **`S-UNSHIPPED` is WRONG**. The
tool-usage allow-list payload **SHIPS**: `scripts/upgrade/stage.sh:503-539`
(`_stage_tool_usage_artifacts_generate`) DERIVES `allowlists.json` at stage time and **refuses (rc 78)**
on missing inputs (`:512`, `:525`, `:529`, `:535`), and live
`/home/nea/agents-ensemble/releases/v0.32.5/tool-usage-artifacts/` contains `allowlists.json` (41,132
bytes) + `tool-weights.json` (3 bytes, content `{}`) — **verified on disk**. What the tree shows is a
payload that **ships but carries no data** ⇒ **candidate re-type: `S-SET-BUT-SOURCELESS`** (the
artifact exists end-to-end; nothing populates the weights). The registry's **eight-instance count is
unchanged**; one subtype changes. The registry worker must confirm the read site before fixing it. The
conditional carve-out at `stage.sh:510-522` (a tree with neither generator nor committed artifact
stages an EMPTY payload dir, loudly) is a **lane-less tree**, not a missing payload.

---

## 7. REMEDIATION ORDERING (derived here, not inherited)

The review's `R1–R10` is an **increment**; this map derives its own order from *what unblocks what*.

| Rank | Action | Why here | Gate |
|---|---|---|---|
| **1** | **Close the receipt join** (`pok_write_gate_ledger.instance_id` + 2 seams) | nothing downstream can measure capture admission without it; cost is **zero new rows, zero new commits** (P4 D4.4) | P4 G4.1–G4.4 |
| **2** | **Un-name the door finding** (door LIVE; knob = census/exposition gate; S7 label; 503 reachable) | a wrong headline mis-prescribes every subsequent fix; costs a doc edit | P3 D3.10, this map §6 |
| **3** | **Attach the engine jobs, dormant** (P2) | P3/P4/P5 all depend on the substrate; the attach is inert by construction | P2 G2.1–G2.3 |
| **4** | **Make tokens measurable** (M1 + sink + rollup + threshold) | the cost spine is the only surface the Emperor asked for that has **no** data today | P3 G3.1–G3.5 |
| **5** | **Publish via PULL, zero flips** (one family, one pull adapter, one roster row) | reads live immediately; spends no setting | P3 G3.6–G3.7 |
| **6** | **Report + PENDING board items** (delivery never throttled) | the report is where the registry becomes visible | P5 G5.x |
| **7** | **Consumer with the 12 h termination-anchored clock** | autonomy throttles here and nowhere else | P5 G5.x |
| **8** | **Disposition join** (closure MEASURED) | closes the loop by JOIN, not assertion | P5 G5.x |
| **9** | **The arbitration gap: scope a separate commission** | a fix is the widest-blast-radius refactor in the program (P4 D4.6b); it cannot ride this one | none (not in v1) |
| **10** | **Retire `task_schedule_list` as a census source**; fix the stale `MANAGED_KEYS` prose census (26, not NINE/EIGHTEEN) | cheap, and both prevent S6/S5 recurrences | P3 T3.7 |

**Rank 3 — CAVEAT (surfaced 2026-12-03 by the plan-set audit): the amended plan bodies assign the attach to P5; this row records the pre-amendment P2 assignment. The census is frozen evidence — the conflict is SURFACED here, never silently overridden.**

**Why this order and not the review's:** the review's list is organised by *defect*, this one by
*dependency*. The two overlap on the receipt (both put it first) and diverge afterwards: a defect
list will always put "the door is dark" high because it is dramatic, but the door is **not dark** —
so making it #2 as a *naming correction* (cheap) rather than a *flip* (expensive, and unnecessary for
the engine's own signals, which is why the engine publishes by PULL).

---

## 8. WHAT THIS MAP EXPLICITLY DOES NOT DO

1. **No arbiter.** The gap is named and placed as `ARBITRATION` (§3); building one is a separate
   commission. A dedupe at a single seam would **hide** the cross-carrier defect.
2. **No count presented as closed.** The injector census is OPEN (§2.2) with eight newly-added sites.
   Any consumer of this map must print the caveat, not the number alone.
3. **No subtype fixed in place.** The `S-SET-BUT-SOURCELESS` re-type is a **candidate** for the
   registry worker (§6) — the read site must be confirmed first.
4. **No legacy loop migrated.** COORDINATED means "seen and counted", never "converted" (§4).
5. **No `SERVICES_*_USE_ENGINE` flag set.** Every one is unset at this tree
   (`daemon/services/engine/dualpath.py:1-15`), and the learning-engine lane uses its own key instead
   (P2 D2.3 / P5 D5.16), with the phrasing cost disclosed.
6. **No budget cut claimed as measured.** The tally is 3/3/2 and the conclusion stands: no cut is a
   structured receipt field (§5).
7. **No metrics family, no settings flip** anywhere in this map's reach.
8. **The report-contract shapes are P5's and are carried unchanged** — the SEVEN-slot metric spine with
   its `TO FILL FROM THE REVIEW'S SPEC — reconcile on relay` markers (**not filled here, not filled
   anywhere**), the CUT-LIST table, the **PROVISIONAL-vs-cut migration rule** (a provisional metric
   outside the seven MOVES to the cut list with evidence on relay; it is never silently kept), the
   **secret-free contract** (names + `sha256[:12]` prefixes only), and the **ONE-board-item-per-ACTION-
   GROUP** shape. This map places surfaces; it does not re-cut the report contract.
9. **No count presented as a census.** §4's counts carry `(value, method, coverage)` — and the
   `MaintenanceService` count (14) is explicitly a **single-file** coverage number, the sweep-file count
   (9) a **filename** lower bound, and the `engine_jobs` count (13 → 16) a **parsed** count.

---

## 9. LINE-DRIFT LEDGER (citations this lane carries, corrected per E5)

Every anchor in this file was re-read at the worktree. For reviewers cross-checking against REVISION 2
or the brief, the deltas are:

| REVISION 2 said | Actual (verified) |
|---|---|
| `daemon/routers/metrics.py:224-231` (door contract) | **`:213-218`** (`:226-231` is the error vocabulary) |
| `daemon/services/availability.py:12-15` | **`daemon/services/metrics_query/availability.py:9-15`** (the file is not at `services/availability.py`) |
| `w5.py:55`, `:179` (F24 call sites) | those are **DOCSTRING** lines; the real read is **`w5.py:205`** (a deliberate local binding so the textual census stays at two sites, `:185-201`); the AND is stated at `:60-65` |
| `context_messages.py:2538` (blueprint drop) | **`:2518-2519`** |
| `memoir_briefing.py:667` (a carrier) | **NOT a carrier** — `:667` is `return capture_provenance_class_name(...)`; the memoir carrier is **`:863`** |
| `max_results=5` in `_blueprint_scope.py` | **`daemon/services/blueprint_matcher.py:162`, `:188`**; `ScopeOutcome` is `_blueprint_scope.py:152-171` |
| `tail_cap=6` in `context_messages.py` | **`daemon/services/critical_notes_selector.py:66`**; `context_messages.py:868` is the 12,000-char section cap |
| skills drop at `skill_search_service.py:1691` | the DROP is **`:1682`**; `:1691` is the LOW_MATCH window |
| `POKWriteGateLedger` "~:485-650, 13 cols" | class starts **`models.py:443`**; **24 columns** (verified by AST parse — the merge-proposal fields are columns too) |
| `EngineRun` `:339-430` | class ends **`:424`** (`:427+` is `__all__`); **13 columns** (verified by parse) |
| `metrics_census.py:355-364` | **`:355-363`** |
| `metrics_listener.py:486-497` | **`:482-493`** |
| `roster.py:14-15` | **`:13-16`** |
| `context_messages.py:1159-1172` (allowlist) | **`:1159-1173`**; `plane_workspace_discipline` is a member at **`:1162`** (and in the shed order at `:1187`) |
| `decision_overlay` "19 families" | **19 metric NAMES** (`daemon/services/decision/metrics.py:219`, `:241`, `:263`; handles `:278-420`, bound `:435-453`). The census's 19 registered **families** (13 IN + 6 PARTIAL) is a DIFFERENT number that coincides |
| `tool_usage_observation.py:466-478` / `:268`, `:271` (instance drop) | resolve block **`:459-481`**; the DROP is the **frozen signature** (`:255-262`, no `instance_id` param) + the key tuple `(day, project_id, tool_name, agent_id)` (`:271`) |
| `checkpoint_blobs` "swept by the 168 h TTL" | **wrong on both counts — THREE routes, the TIGHTEST is 24 h** (E2, itself corrected): (1) **Op B2 — the TERMINAL-THREAD FULL REAP, default 24 h** — `_reap_terminal_threads` (`daemon/services/maintenance.py:2577-2645`, dispatched `:2213-2219`) reaps terminal instances older than `DEFAULT_TERMINAL_REAP_HOURS = 24` (`:403`) via `adelete_thread`, which deletes **checkpoints + checkpoint_writes + checkpoint_blobs in ONE transaction** (`:2610-2611`), bounded per cycle at `DEFAULT_TERMINAL_REAP_BATCH = 50` (`:406`), kill-switch `ENSEMBLE_CHECKPOINT_TERMINAL_REAP` (`:390`); (2) **Op B — the 168 h CHECKPOINT TTL** — `CHECKPOINT_TTL_HOURS = 168` (`daemon/constants.py:170`) over CHECKPOINT rows (`maintenance.py:2496-2512`); (3) **Op E — the reference-aware ANTI-JOIN PRUNE** (`maintenance.py:2983`, "Phase 1 C3"; `daemon/checkpoint_adapter.py:1031+`) plus the **UN_GATED backstop job** `checkpoint_backstop_prune` (`maintenance.py:328`, `run_backstop_prune` `:3039`, kill-switch `ENSEMBLE_CHECKPOINT_BACKSTOP` `:410`). **The conclusion is UNCHANGED and STRONGER:** `thread_id` stays FORBIDDEN as a durable receipt — a **24-hour** receipt is worthless as a join key |

---

## 10. ACCEPTANCE GATES FOR THIS MAP

| ID | Gate | Measurement |
|---|---|---|
| GCM.1 | **Every surface has exactly one placement.** | The §4 table has no surface without a placement from {ABSORBED, COORDINATED, UNTOUCHED, RETIRE}, and the `ARBITRATION` row (§3) is present and labelled as the missing fifth role. |
| GCM.2 | **The carrier enum is three-population and open.** | The map prints `9 (spec) / 15 (constants) / ~16+ (injectors, OPEN)`, lists all 15 constants with producers, lists the eight E6-missed sites by anchor, and states the census is open. A regex gate fails the doc if it prints a bare "16 carriers" or "13 constants". |
| GCM.3 | **The dead constant is named with its mechanism.** | `CONTEXT_KIND_CHILD_REPORT_CHECK` appears with "NO PRODUCER", its read sites, its string twin, and its RETENTION reason. |
| GCM.4 | **The arbitration gap is the headline, with both proofs.** | `hashlib`/`sha256` count = 0 in `context_messages.py`; the `arbitrat`/`precedence` sweep yields exactly two unrelated hits; `_dedupe_turn1_skills` is cited as within-mechanism. |
| GCM.5 | **The budget tally matches E7 and the conclusion is stated WITH it.** | 3 in-band / 3 not / 2 pre-admission; and the sentence "no budget cut is observable as a structured receipt field at any seam" is present adjacently. |
| GCM.6 | **No REVISION-2 error survives.** | The map contains neither "the 503 is unreachable" nor "the door never reads the switch" nor "S-UNSHIPPED" (unqualified); each corrected form is present. It also carries **no absolute "`maintenance.py` never mentions `checkpoint_blobs`"** claim (E2's own first edition was false — the file mentions the table **16** times, verified) and states the **24 h** tightest reclamation bound. |
| GCM.7 | **Every count carries its method.** | No bare count appears in §4 without `(value, method, coverage)`. |

---

**Cross-references.** `phase2-plan.md` (this lane: the engine attach, the kill-switch rider, the
dormant-until-flip contract) · `phase3-plan.md` (cost spine, PULL publish) · `phase4-plan.md` (receipt
join, the `ARBITRATION` build-out decision D4.11) · `phase5-plan.md` (the report that RENDERS this map
in C16's four placements).
