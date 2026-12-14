# Plan Review — chat-bound instance lifecycle (`/new` must truly stop the superseded instance)

**Date:** 2026-12-13 (review window ~07:39–08:26Z)
**Mode:** 🔴 Deep-Review — governor council (`plan-review`, 2/2 councilors completed + 1 refinement round, cross-model) **plus** a dedicated R3 conformance worker (`plan-review`). All tracks read-only.
**Target:** `/home/nea/ensemble-src-wt-chat-bound-instance-lifecycle` @ `fc11e0aec`, branch `feature/chat-bound-instance-lifecycle`. Plan citations are base-relative to `8990fffde`; every citation relied on here was re-verified at HEAD.
**Scope:** `plan.md` (2,457 lines; 16 sections; fence table B1–B40 — normative), `decisions.md` (D-01…D-49, C1–C6, R1–R3), `architecture-recommendation.md`, `01`–`04` investigation evidence.
**Rule applied:** the documents are evidence, not authority; the code wins where they disagree.

## Verdict: NEEDS-REVISION (narrow and enumerable)

The design core **survived two independent models plus a cross-examination round**: a row-existence fence consulted *inside each action's own path before the flip*; typed refusals translated at the chat edge; a dedicated `instance_supersessions` record; a registered census whose mutation reddens it. What did **not** survive: the claim that the release and the reconcile are complete — they omit **one wake site (S1)**, **one message class (S2)** and **one reconcile step (S3)**. **0 of the 35 OPENs block.**

## BLOCKING findings (3)

### S1 🔴 The fence table omits the status-blind deferral resolver
- `plan.md:470-523` (§3.3) has 0 hits for `_resolve_deferrable_target` / `3052` / `4071`.
- Code: `daemon/sources/adapters/scheduler.py:3052-3091` returns `(instance_id, status)` with **no liveness test**; inactive fall-through `:4068-4084` → `_execute_run` → `:3261-3263` → mapping `:3518-3540` → `enqueue_message_job` `:3641-3649`; busy branch `_defer_delivery` `:2504` → enqueue `:2695-2703` → except leg `:2726-2735` (FAILED + episode), re-arm `SCHEDULER_ERROR_RETRY_S=5.0` (`constants.py:687`).
- Resolved consequence (both models): **no turn starts** (G1 refuses), but a **refuse/re-arm loop every 5 s until the 24 h age cap** — the unbounded refuse/compensate loop §4.4(d) forbids.
- **Fix:** add **B41** row (`_resolve_deferrable_target` + fall-through; `fence_class=STATUS`; reason "non-active ⇒ `_execute_run` ⇒ B28 REUSABLE resolution ⇒ G1"); consult the fence **at resolution time**; release the deferral bookkeeping per §4; register in `turn_start_surfaces.py`; extend B16's text.

### S2 🔴 The release DELETES P's pre-T queued chat rows ⇒ silently dropped user messages
- `plan.md:656` (R2), `:670` (R14), `:680` (order); P-17 `:1676` — **in-window only**.
- Code: `daemon/services/instance_lifecycle.py:5799-5802` (message_queue DELETE), `:5817-5820` (task DELETE); durable queue `instance_messaging.py:3165` + PENDING task `:3297-3321`; the claim is a separate worker step (`task_processor.py:1855`).
- **Adjudication (reviewer, within mandate): option (a) — forward/translate P's chat-origin queued rows to S is the required amendment.** Narrowing "silently dropped user messages == 0" to in-window arrivals would require an explicit new front-door ruling, which is not the reviewer's to grant; it is recorded as the alternative the plan owner may request.
- **Fix:** widen P-17 to explicitly include pre-T queued messages; name the forward/translate step and its mutation leg; state the one explicit exception vs D7 (**chat messages are deliveries, not schedules**). D8 (dispatched work not killed) is orthogonal — this forwards delivery, not execution.

### S3 🔴 The normative reconcile has no re-point step
- `plan.md:1361-1366` (§9.1: FIND → teardown → releases → SETTLE) vs the promises at `:284`, `:407`, `:1380`, `:1601` and the exclusion at `:684`; auto-heal §3.7 keys on the chat binding (`mapper.py:471-477`), and a schedule's key `(schedule_id, schedule_id)` never matches the chat binding.
- Consequence (both models): a crash between S5a and S5c settles `committed` with the binding naming the **TERMINATED predecessor**; machine triggers stay refused until a human message arrives.
- **Fix:** add reconcile **step 2b** — idempotent CAS re-point (`expected_predecessor_instance_id` + binding-key columns from the record), then settle; qualify §4.2 step 7 as "reconcile step 2b, not the RELEASE phase"; extend P-4 / P-13.

## R3 working-tags — disclosed-and-accepted; required amendments only (NON-blocking)

**Mechanism verified (both tracks):** membership release sets `state → left`, never deletes (`room/repository.py:1155-1167` → `membership.py:536-545`); `list_members(active_only=True)` filters `ACTIVE` (`repository.py:891`); every working-tags reader is roster-derived — `list_members` `:883-942` (incl. terminal blanking `:896-921`, `:907-910`; terminal set `room/models.py:166-171`), `expand_tag_tokens` (`room_delivery.py:177-208`), post tag targets `:1573-1585`, prompt roster `joined_room_context.py:1353` ← `:1545-1550`; writer `room/service.py:488-500`; the single `active_only=False` call (`tools/room.py:404`) is a name→id resolver and requests no tags. ⇒ the residue is a stale `working_tags` **field on the instance row only**: **no misroute, no wake, no spend**.

| Condition | Verdict | Fix |
|---|---|---|
| **C1** precise consequence in the not-covered entry | **REQUIRED AMENDMENT** | State it in §16 R3 (`plan.md:2220`), Open 38 (`:2305`), R16 (`:672`), CLARIFICATION 3 (`:2372`): stale `working_tags` on P's row; roster renders tags only for ACTIVE members and blanks terminal members; no misroute / no wake / no spend. A bare shortfall statement does not discharge the ruling. |
| **C2** D13 retire act clears tags **and** membership | **REQUIRED AMENDMENT** (§12.9 `plan.md:2085-2104` never names membership or tags and does not delegate to the release set) | Make it explicit: "the retire act runs the SAME release set at T, including `release_room_presence(instance_id)` (membership leave + `working_tags` clear) — a retired session leaves no tag set behind." (The conformance worker read this as HOLDS-by-inference via "one tool, two call sites"; the ruling asks for the D13 section itself — explicit beats inferable.) |
| **C3** roster-reading invisibility pin | **REQUIRED AMENDMENT** (§10 `plan.md:1606-1760`; P-1..P-17 silent) | Add `P-ROSTER-INVISIBLE`: after release, `list_members(room_id, active_only=True, include_working_tags=True)` has no row for P and `expand_tag_tokens(roster, ["tag:<t>"])` resolves zero carriers — for both `/new`-superseded and retired. Mutations: leave_room no-op → red; drop the ACTIVE filter → red; drop terminal blanking → red. Reuse the existing `list_members` read (no new production surface). |
| **C4** decision list carries the same consequence | **REQUIRED AMENDMENT** (`decisions.md:709`; D-09/D-10 `:129-149`) | Add the C1 sentence. |
| **Boundaries** | **HOLD** | No new working-tags reader; `release_room_presence(instance_id)` stays Phase 5 (`plan.md:1862-1872`, `:2220`, Open 38 `:2305`); the element stays OPEN. |

**Adjacent precision items (single-track, non-blocking):**
- **`list_member_rooms` already exists** — `room/repository.py:944-978`, `service.py:520-527` (added `b93726af4`, group-chat P5; ACTIVE-only default). R16's "NONE EXISTS" (`plan.md:661/672/1864`) is stale; re-verify at the plan's base and correct — Phase 5's owned work is the leave sweep + owner-safe variant + tags clear, not the reader.
- **Owner-row edge** — `membership.py:534-538` refuses to leave the owner row (`room/models.py:117-118`). Until the owner-safe variant lands, a superseded OWNER's **name** may still render (tags remain blanked). C1's "invisible" must be scoped to tags; Phase 5 acceptance should state the variant's semantics (force-left vs retire-with-room) and pin it.

## NON-blocking findings (S8–S25) — sweep before freeze

| # | Sev | Where (plan → code @ fc11e0aec) | Fix |
|---|---|---|---|
| S8 | 🟡 | `plan.md:2220` "membership is released today (`leave_room`…)" — false: `leave_room`'s only caller is `joined_room_context.py:1232`; nothing in `instance_lifecycle.py` terminate | Say "EXISTS but not wired (NEEDS-NEW + non-owner-safe wrapper)" |
| S9 | 🟡 | `plan.md:2223` vs `:751-772` — coverage row says `is_armed ∧ bound`; body implements `is_armed ∧ LIVE ∧ bound` | Body wins; rewrite the (b′) row citing §5.1 + the decisions adjudication; state the LIVE narrowing door-facing |
| S10 | 🟡 | `plan.md:487` (B12) vs `:1661` (P-10), §11.3 `:1938-1985` — B12's site column names the no-edit file `daemon/repositories/task/repository.py` | Site = caller post-filter (`auto_continue_boot_pass.py` / `boot_consistency_reconciler.py`); repository stays read-only |
| S11 | 🟡 | `plan.md:500` (B24), `:1436` (§9.5(b)) "terminal-guard today? none" — wrong: the dead-lineage veto (`scheduled_fire_supervisor.py:86`, `:779-797`) already blocks a settled TERMINATED row | Restate: the exclusion is required for the crash window (RUNNING-but-fenced) only |
| S12 | 🟡 | `plan.md:615` (§3.6 L1 watch set) — no target-resolution name, so a future resolver returning a target un-fenced passes CI | Add the mapper resolution fn + `_mapping_instance_exists`, or an L2 rule "functions returning a routing target" + EXEMPT list |
| S13 | 🟡 | `plan.md:581` (§3.5 neg-control A) vs `:555` — prose implies unconditional compensation, which would re-open the loop §3.4 forbids | "superseded+machine ⇒ drop, no compensation; every other class ⇒ compensate" |
| S14 | 🟡 | `plan.md:367-377` (§2.9), `:240` — D5 "zero LLM calls after T" rests on S5b cancels; a raising cancel leaves the live turn calling LLMs until the next reconcile tick | State immediate/bounded retry; add mutation leg "cancel primitive raises" |
| S15 | 🟡 | `plan.md:229/:639/:2270` (CAS-only) vs `:261/:413/:2282` (row lock); `source/repository.py:1282-1293` is a plain read | Adopt CAS-only; strike the row-lock sentences; P-14 keeps the test |
| S16 | 🟡 | `plan.md:636` (§3.7 item 3), `:407` vs `:1271` (§8.5 DDL) — "superseded AND NO successor" is unreachable (`successor_instance_id TEXT NOT NULL` + S4 before S5a) and prescribes a mapping delete refused elsewhere | Delete both branches, or restrict to "S's row hard-deleted" with a typed refusal (no delete) |
| S17 | 🟡 | `plan.md:988/991/993` (§6.5) vs `:428`, `:1278-1287`, `:1342/1347`, OPEN-20 — §6.5 still reads the fence via `latest_for_target` on the ledger + a positive cache | Rewrite §6.5: dedicated-table `get_for_predecessor`; no cache by default; ledger reader = act-side mirror only |
| S18 | 🟡 | `plan.md:997` (§6.5.1) — D12 surface: a `pending` row shows `superseded_by=S`, `superseded_at=null`, no status | Expose `supersession_status`; use `created_at` as `superseded_at` (or surface both) |
| S19 | 🟡 | `plan.md:2345` (D-25), `:2353` (CHANGES C1) vs `:501` (B25), §15 item 8 `:2173` — D-25 keeps the refuted justification; CHANGES still says B25 was "replaced with LEAVE ALONE + PIN" | Update both to the amended B25 (two mechanisms; crash window selectable) |
| S20 | 🟡 | `plan.md:439` — "26 of them" vs 40 rows in §3.3 | "26" → "40" |
| S21 | 🟡 | `plan.md` cites `child_reports.py:1430` (coding: `:1431`) and `schedule_fire_watch.py:277-280` (coding: `:276-280`) | ±1, single-source; re-derive by quoting; not material |
| S22 | 🟢 | `plan.md:2206` (D5 row) — "zero LLM calls after T" only in §2.9 | Add to the row |
| S23 | 🟢 | `plan.md:491` (B16 cell) — two change classes in one cell breaks the closed-vocabulary discipline the enumeration test enforces | Split the row or pick one class + a `reason` note |
| S24 | 🟢 | `plan.md:178/188` (§1.5 "Settled: the marker is the `instance_ops_audit` row") vs §8.5 | Rewrite to name `instance_supersessions` (fence) + ledger (act mirror) |
| S25 | 🟢 | `plan.md` B28 row (`is_active` `:1549-1553`) | Informational: citation verified correct on `fc11e0aec`; no change |

## OPEN-item triage — 0 BLOCK / 32 CARRY / 3 CLOSED

- **CLOSED:** OPEN 28 (giter merge-clean measurement, bounded to the 40 most recent refs); OPEN 29 (stop condition does not fire — the release set calls wired releasers, no edit inside `instance_lifecycle.py:5756-5869`; re-check only if that changes); OPEN 41 (held giter merge-clean evidence; re-measure at merge per OPEN 14).
- **CARRY (32):** all remaining OPENs are implementation choices, test details, vocabulary reconciliations, another lane's ownership, or design rulings — none blocks implementation. Per-OPEN one-line reasons are recorded in the council manifest (`shared_meta_kv["council_manifest"]`).

## Disagreement resolution

- **Verdict label:** agentic `NEEDS-REVISION` vs coding `APPROVE (conditional)` → converged after round 1 (coding confirmed both single-source criticals and withdrew its `manager.py` off-by-one). **NEEDS-REVISION adopted** — "approve conditional on closing a blocking gap" is NEEDS-REVISION in this vocabulary.
- **Q1 reconcile re-point:** both models — *does not heal* as written (S3).
- **Q2 pre-T queued rows:** both — gap is real (S2).
- **Q3 deferral consequence:** both-partly — no turn starts either way; residue is the 5 s refuse/re-arm loop (S1).
- **Q4 `manager.py` range:** the plan is right (`:13230-13236` / `:13237-13250` verbatim); ±1 on the start line only.
- **R3 C2:** the stricter reading (explicit amendment) adopted over the worker's HOLDS-by-inference; the inference chain is sound but the ruling asks for the D13 section itself.

## Limits / unverified

- No tests executed; no live DB; per-instance counts unverified (Open 4).
- Check 8 (mid-turn stop) mechanism not independently restated by the owning councilor; no counter-evidence — residual risk; S14 covers the cancel-throws hole.
- ±1 citation nits (S21) are single-source and unverified.
- `list_member_rooms` existence is single-track (conformance worker) — re-derive at the plan's base.
- Process notices: both councilors hit `bash.exec` refusals (known admission-ledger defect — not re-reported) and confirmed the `grep_files`/`glob_files` stale-checkout hazard (POK `tooling-01` accurate). The agentic councilor's `skill_feedback` call is consistent with the worker contract (tool call, no repo touch) — not a read-only violation. Governor anomalies filed: `586f7b6c` (shared_meta_kv large-payload writes), `d0e93475` (`clear_councilor_errors` no-op without a dependency bus).

## Scope-expansion guard

None proposed. Fences honoured: no new working-tags reader; no Phase-5 work in this commission; no un-supersede tool; no fleet terminate budget consumption. S2's forward/translate is required by the never-swallow ruling, not expansion.


---

## DELTA RE-CHECK (cycle 2 of 3) — 2026-12-13

**Mode:** governor council (`plan-review`; 2/2 councilors — `agentic` + `coding` — plus one targeted refinement round) + dispatcher-side byte-identity check. All read-only; no `todo_*` used (the tooling rule was passed down).
**Artifacts:** `plan.md` — 2,490 lines / 459,024 B; fence table **41 rows B1–B41**; `decisions.md` — 1,074 lines / 137,725 B.

**Byte-identity (dispatcher-measured, worktree @ `fc11e0aec`):**

| File | Measured | Claimed | Verdict |
|---|---|---|---|
| `01-investigation-turn-start-surfaces.md` | 234,188 B | 234,188 | ✅ |
| `02-investigation-chat-binding-and-wake-sources.md` | 290,837 B | 290,837 | ✅ |
| `03-investigation-healers-conventions-ownership.md` | 442,142 B | 442,142 | ✅ |
| `04-investigation-probes-and-merge-surface.md` | 52,860 B | 52,860 | ✅ |
| `architecture-recommendation.md` | 72,459 B / 501 lines | 14,860 | ⚠️ transposed in the brief's list |
| `plan-review.md` (this file) | 14,860 B / 95 lines; tail intact, no foreign append | 72,459 | ⚠️ transposed |

`plan-review.md` sha256 before this append: `708061efee75ec9e6828c9a39d89c1b65105ada3192905b01c355bdf22dad874`; `plan.md` `4d9e3b53b9847bd3941b34f024a40daa79f3e5163b54eb3bb8984db74b394630`; `decisions.md` `9ec9e454af485459f9f6d8474db0824bffabf42dc30388a8f75db823b9c2700a`. Planning dir untracked (`??`), so git cannot corroborate drift; no drift detected on the size/line evidence (501-line doc at 144 B/line, my 95-line record at 156 B/line — neither plausible at the other slot).

### Verdict: APPROVE — 0 CRITICAL

All three cycle-1 blockers are closed on substance; the residual set is **14 non-blocking amendments (A1–A14), of which A1–A5 should land before implementation begins**.

### Cycle-1 blockers — closure evidence

- **S1 — CLOSED on substance; residuals A1–A3.** B41 at `plan.md:524`; B16 extended `:493`; registered `:528`, `:614`, `:1953`; "nothing left to re-arm for" stated explicitly (`:524`, `:2398`).
  - **A1 (stated mechanism is false).** The release does NOT empty the resolver's target: `_resolve_deferrable_target` reads the schedule's OWN `(source_id, source_id)` binding row (`daemon/sources/adapters/scheduler.py:3066-3068`, `:3076-3091`; minted `:3518-3520`) and a bare PK instance read with no status filter (`daemon/repositories/instance/repository.py:719-723`). R10 re-points a DIFFERENT row (its UPDATE is keyed `source_id AND external_user_id` — the chat binding `daemon/sources/registry.py:1254` reads); R6 leaves the schedule row in place. **R5's disarm is the cure** (`plan.md:662`, `:681`); B41 is the crash-window backstop. Fix text at `:524`, `:493`, `:2398`, `:672`; `decisions.md:1005`, `:1007`.
  - **A2 (no named seam; naive implementation wrong).** `None` from the resolver means **RE-ARM** (`scheduler.py:2984-2987` → `:3007-3050`; non-consuming `FAILED` re-armed `:1058-1082`). The consuming outcome exists — `FIRE_OUTCOME_REFUSED_PERMANENT` (`:414-430`; precedent `:2170`, `:3291`) — and appears nowhere in `plan.md`. Name it at both consumers (`:4026`, `:3416`) and the deferred-enqueue refusal leg (`:2726-2735`); never `None`; register those sites; state B41's `fence_class`.
  - **A3 (rate limit under-specified).** Key `(instance_id, surface)` + 60 s window stated (`plan.md:524`, `:379`, `:562`; `decisions.md:1006`), but not the key-construction site, the clock (monotonic, injectable), window-boundary semantics, or the store (process-local vs shared); `plan.md:524` says 1 line/window, `decisions.md:1006` says 2. §10.2 property + §10.3 mutation absent (`:1739`).
- **S2 — CLOSED on substance; residuals A4/A5.** All five conditions present and testable (`plan.md:659`; P-17 (A)–(E) `:1686`; `decisions.md:1011-1015`), `role=user` explicitly ruled out, `test_supersession_forward_source_class_by_origin` named. **The discriminator EXISTS in code** — so no remaining critical: `message_queue.source` (`daemon/repositories/message_queue/models.py:64`), written unconditionally at `daemon/services/instance_messaging.py:3169`; chat lane `f"{source_id}:{external_user_id}"` (`daemon/sources/registry.py:1381`); scheduler lane `"scheduler"` (`scheduler.py:2698`, `:3644`); `"scheduler"` is deliberately unstamped (`daemon/constants.py:1431-1434`), so those rows read `type='human'`/`role='user'`.
  - **A4.** The plan names the wrong carriers — `injected_message` / `context_kind` are `HumanMessage` kwargs (`instance_messaging.py:613-649`, applied `:6044-6045`), not row fields; and a by-elimination "machine ⇒ drop" rule misclassifies unstamped machine lanes (`internal_chart_reuse:` `daemon/tools/chart_tools.py:544`, `internal_comparator_reuse:` `daemon/tools/compare_tools.py:517`, `internal_invoke_and_wait:` `daemon/utils.py:769`, `api_gate_supersede` `daemon/routers/instances.py:989`). Name `message_queue.source`; forbid `type`/`role` as discriminators; give a positive chat rule + machine allow-list + unclassified default; pin `source_class` per surface.
  - **A5.** `forwarded_chat_rows` is required (`plan.md:659`, `:1686`; `decisions.md:1013`) but absent from the §8.5 DDL (`:1269-1287`) and from `settle` / `write_ahead` (`:1347-1348`).
- **S3 — CLOSED; residual A7.** Idempotent CAS re-point from the record then settle (`plan.md:1368`; `:687`; `:1643`); both crash windows pinned with one test each, naming what the reconcile does and what the user sees (`:1672`; `decisions.md:1017-1019`). **A7:** the "(crash-before-spawn)" → "no successor ⇒ clear the mapping" branch contradicts §3.7 (`:639`) and §2.2 (`:221`) and is unreachable under Shape A → relabel to the only reachable case (S's row hard-deleted), state the detection, replace "clear the mapping" with the §3.7 typed refusal, no delete.
- **R3 — CLOSED; residual A9.** Service-level leave verified: `RoomChatService.leave_room`, `daemon/repositories/room/service.py:401-416` (**brief cited `daemon/services/room/…`; actual path is `daemon/repositories/room/…`**); census = exactly three leave definitions (`service.py:401`, `room/membership.py:494`, `room/repository.py:1155`); sole production caller `joined_room_context.py:1232`; wiring is additive (state transition, idempotent on a `left` row). `P-ROSTER-INVISIBLE` present with its three mutations (`plan.md:1680-1684`). C1 and C2 landed; **C4 partial → A9** (sentence missing from `decisions.md:127-151`).

### Corrections applied (S8–S21, R16)

S8 `:2232` · S10 `:489` · S11 `:502`, `:1440` · S12 `:618` · S16 `:639` · S17 `:996` · S18 `:1000` · S19 `:503`, `:2365` · S21 `:482`, `:512` · R16 `:675`, `:664`, `:2384`. S9 / S13 / S14 / S15 adjudicated with stated reasons (`decisions.md:1027-1031`). **S20 partial → A10.**

### Non-blocking amendments A1–A14 (apply A1–A5 before implementation)

| # | Where | Fix |
|---|---|---|
| A1 | `plan.md:524`, `:493`, `:2398`, `:672`; `decisions.md:1005`, `:1007` | Replace "the release empties the resolver's target (R13)" with: the resolver still returns P (schedule's own `(source_id, source_id)` row; R10 never re-points it; R6 leaves it); the loop is bounded by **R5's disarm**; B41 is the backstop. |
| A2 | `plan.md:524` | Name the seam: `FIRE_OUTCOME_REFUSED_PERMANENT` at both consumers (`scheduler.py:4026`, `:3416`) and the deferred-enqueue refusal leg (`:2726-2735`); never `None`; register the sites; state B41's `fence_class`. |
| A3 | `plan.md:524`, `:562`, `:379`, `:1739`; `decisions.md:1006` | Specify key-construction site, clock (monotonic, injectable), tumbling-window semantics anchored at first refusal with lazy close summary, store (process-local, bound stated); reconcile 1-vs-2 lines; add the §10.2 property + §10.3 mutation. |
| A4 | `plan.md:659`, `:1686`; `decisions.md:1011` | Name `message_queue.source` as the discriminator; delete `injected_message` / `context_kind`; forbid `type`/`role`; positive chat rule + machine allow-list + unclassified default; rule on `source="api"`; pin `source_class` per surface. |
| A5 | `plan.md:1269-1287`, `:1347-1348`, `:1000` | Add `forwarded_chat_rows` to the DDL, mirrored model, `settle`/`write_ahead` signatures, and the read surface. |
| A6 | `plan.md:1692-1721` | §10.3 lacks rows for P-17's "remove the forward step" mutation, `P-ROSTER-INVISIBLE` (text at `:1684` points to a nonexistent row), the B41 fence, and the log bound. |
| A7 | `plan.md:1368`, `:1672` | Relabel the branch to the only reachable case (S's row hard-deleted); state the detection; replace "clear the mapping" with the §3.7 typed refusal, no delete. |
| A8 | `plan.md:675` vs `:664`, `:2099`, `:2489-2490`; `decisions.md:1022` | One layer for the leave (service-level); fix the repo/service conflation. |
| A9 | `decisions.md:127-151` | Add the C1 sentence to D-09/D-10. |
| A10 | `plan.md:6`, `:614`, `:790`, `:1723` | "41 rows" / "B1–B41". |
| A11 | `plan.md:526` | Delete the second verbatim copy of the count paragraph. |
| A12 | `plan.md:178`, `:188` | Marker is the `instance_supersessions` row; the audit row is its act-side mirror; delete the duplicate. |
| A13 | `plan.md:16`, `:699`, `:2210`, `:2458` | "+8" → "+7"; endpoints differ by one line between models (`802-806`→`809-813` vs `801-806`→`808-813`) — re-measure when applying. Structural claim confirmed: shift NOT uniform (+21 reuse-mode, +7 chain-detection). |
| A14 | `plan.md:524`, `:2398`, `:2442` | B41's `scheduler.py` citations sit on a different base than B16/B28 (same call site `:2674` vs `:2695-2703`) → base-relative `:3031-3070`, `:2483`, `:2674-2682`, `:2705-2714`, `:3620-3628`, `:4047-4063`, or dual-label as B28 (`:511`) does. |

### New-text contradiction scan (clean items included)

- **Clean:** release order is not backwards anywhere checked; §16 has no duplicated ruling block; the surviving "does not exist" claims are true.
- **A11/A10/A12/A13/A14** as above.
- Single-model nits: module-name drift `supersession.py` vs `supersession_guard.py` (`plan.md:1084` vs `:428`, `:528`, `:614`, `:1952`); `RESOLVER-FENCED` not in the closed vocabulary (`:493` vs `:474`); Phase-1 "NO FILE" for migrations (`:1811`) contradicts ".sql 152→153" (`:1818`) — the count is right, since every new table requires its own migration file; stale sweep line (`:2430`); `service.py:520-541` vs `:520-527` (`:664` vs `:675`, `:2384`).

### Adjudications made by the reviewer

- **R5 vs R10 (what empties the resolver's target): settled on R5 (disarm).** Decisive code evidence: `get_instance_mapping` is exact two-column equality over a UNIQUE `(source_id, external_user_id)` (`daemon/repositories/source/repository.py:1289-1292`; `source/models.py:142-145`), so R10's row and the resolver's row are necessarily distinct; R5 also stops the in-flight retry loop (`scheduler.py:849-857`, `:1084-1086`). A1 must state this.
- **`source="api"` lane (governor's open question): forward the user-POST lane** (`daemon/routers/messages.py:765`) and split the machine re-send (`daemon/services/job_queue_service.py:2745-2749`) at its source into a machine-shaped value; record in A4. Dropping the lane would silently discard user-authored API messages — contrary to the never-swallow property. If the plan owner prefers drop, it requires an explicit front-door ruling.
- **Brief path correction:** the room service lives at `daemon/repositories/room/service.py`, not `daemon/services/room/`.

### Residuals / not verified

- No tests executed; every CLOSED is a text↔code comparison.
- V5 checked by one model only; S22 (`plan.md:2206`) not re-checked.
- Six `MessageQueue` direct-insert sites' `source=` unread (`daemon/manager.py:13840`, `:13868`, `:14298`, `:14314`, `:14663`, `:14691`; `task/repository.py:2765`; `child_reports.py:5621`). The chat and scheduler lanes both use the single prelude, so V2's discriminator holds for them; the six sites are NOT VERIFIED.
- `coding`'s Round-1 answer was unreadable (completion delivery replayed pre-revival text, truncated) — anomaly `4e886c03-eacf-461a-9acd-f8d7c4a83fdf`. The R5 ruling rests on `agentic`'s evidence + `coding`'s Round-0 text.
- Process: both councilors disclosed one `skill_feedback` call each (write outside the repo, no bearing on the artifact); no `todo_*` use reported; `bash.exec` refusals handled per instruction (known defect, not re-reported).

### Cycle-3 advice

A narrow spot-check of the A1–A14 sites suffices; a full re-review is not warranted by what remains.


---

## CYCLE-3 SPOT-CHECK — 2026-12-13

**Mode:** standard narrow spot-check (explicit narrow scope; no re-review), 3 read-only workers — `review-c3-a1a3` (`f730cc1e`), `review-c3-a4a9` (`709350e2`), `review-c3-a15` (`fea1cf88`) — skill `plan-review`, no `todo_*` used. Dispatcher-side verifications: `decisions.md:1018` stale carrier list (A4), `decisions.md:151` C1 sentence (A9), `scheduler.py` hunk math (A13: +1/+6/+6/+8 ⇒ +7 at base `:801` ⇒ head `:808-813`).

**Byte-identity:** `01`–`04` + `architecture-recommendation.md` sha256 identical to the cycle-2 record; `plan-review.md` prefix (first 14,860 B) = `708061ef…dad874` (cycle-1 record intact), current 27,332 B / 179 lines = delta append only. `plan.md` 2,539 lines / 467,196 B; `decisions.md` 1,081 lines / 139,576 B; B41 present.

**Verdict: APPROVE (0 CRITICAL)** — but the planner's "all 15 amendments landed" is **false**: 8/15 fully PASS, 7/15 partial FAIL, every miss a text edit with an exact fix; none reopens a design question. The seven fixes must land before implementation.

| Item | Verdict | Remaining fix |
|---|---|---|
| A1 | **FAIL (partial)** | `plan.md:2426` corrected ("R5's DISARM is the cure… B41 is the crash-window backstop"), but the B41 row at `plan.md:524` still says "the resolver's target is emptied — §4, R13" and "cannot run forever because the target is gone". Replace with the corrected sentence already at `:493` / `:2426` / `decisions.md:1013` (schedule's own `(source_id, source_id)` row, `scheduler.py:3066-3068`; R10 never re-points it, R6 leaves it in place). |
| A2 | **PASS** | Cite-precision caveat only: `FIRE_OUTCOME_REFUSED_PERMANENT` is defined at `scheduler.py:420` (assigned `:2170`, `:3289-3291`); the two resolver call sites `:3416` / `:4026` are accurate; `:2984-2987` is the semaphore RE-ARM block (the resolver-None mapping is `:3058-3059`). |
| A3 | **FAIL (partial)** | Key site / clock / window / store are unambiguous; the **1-vs-2 line budget is unsettled** (close summary vs single-line budget). One sentence in `plan.md:1681` and `decisions.md:1014`. |
| A4 | **FAIL (partial)** | `type` never forbidden (add the presentation-enum sentence); **`decisions.md:1018` still names `injected_message` / `context_kind` as the discriminator** (dispatcher-verified verbatim) — rewrite to the `source` column. |
| A4b | **PASS** | D-50 at `decisions.md:705-711`: user-POST forwarded, machine re-send split at source. |
| A5 | **FAIL (partial)** | DDL `:1278` and `settle`/`write_ahead` `:1348-1349` carry `forwarded_chat_rows`; the mirrored model (§8.5 `:1295`) and the read surface (§8.6 `:1344-1353`) do not — add both. |
| A6 | **PASS** | Four mutation rows at `:1725-1728`. |
| A7 | **FAIL (partial)** | Canonical step 2b `:1369` correct; "clear the mapping" survives at `plan.md:409`, `:1673` and `decisions.md:1025-1026` — replace with the typed `SupersededBindingRefusal`, no delete. |
| A8 | **FAIL (partial)** | R7 `:664` corrected; `plan.md:675` (both cells) and `decisions.md:1029-1030` still cite `repository.py:1155-1167` — point at `RoomChatService.leave_room` (`daemon/repositories/room/service.py:401-416`, verified). |
| A9 | **PASS** | `decisions.md:151` carries the C1 sentence (dispatcher-verified). |
| A10 | **PASS** | Four sites read 41; zero live "40 rows". |
| A11 | **PASS** | Single count paragraph at `:526`. |
| A12 | **PASS** | §1.5 names the `instance_supersessions` row (`:178`, `:188`). |
| A13 | **FAIL (partial)** | Label sites `:16`, `:2217`, `:2506`, delta `:2525` say +7 / `:808-813`; three citation sites `:699`, `:847`, `:2486` still say `:809-813` (off-by-one; dispatcher git-diff confirms +7 ⇒ head `:808-813`). |
| A14 | **PASS** | B41 base-relative with re-derive note (`:524`). |
| A15 | **PASS** | Census confirmed: 11 `MessageQueue(` sites — 10 unconditional, 1 conditional at `task/repository.py:2765` (`source = payload.get("source")` at `:2728`); plan records it as a required fix (`:2297`/`:2299`). Contested lane noted. |

**A15 disposition:** safer to handle `None` at the discriminator (unclassified → drop + log + count) — no edit to the merge-contested `task/repository.py`, fails closed with an audit trail; add the site-level source stamp later as an additive improvement.

**Fresh-contradiction scan:** the only substantive defect is the A13 stale endpoint cluster (same root as the A1 FAIL? no — distinct). Release order ascending (§4 R1–R16); §16 single; no live nonexistent-symbol claims; no live "40 rows"/"+8". Cosmetic: delta `:2527` "six (eleven)" artifact.


---

## CYCLE-4 DELTA — 2026-12-13 (approver's eleven blockers; plan FROZEN)

**Mode:** narrow delta — 3 read-only workers (`review-c4-safety` af3ac61a, `review-c4-correctness` 6d9f1f86, `review-c4-vocab` 97a4f821), skill `plan-review`, no `todo_*` used. Dispatcher-verified quotes: `plan.md:97`, `:167`, `:283`, `:414`, `:688`, `:730`, `:1000`, `:258`/`:1058-1061`, `:2626`.
**Integrity:** `01`–`04` + `architecture-recommendation.md` sha256 identical to the record; `plan-review.md` prefix (27,332 B) = `6c717169…`, current 31,920 B = cycle-3 append only; `plan.md` 2,630 lines / 500,993 B; `decisions.md` 1,107 lines / 147,153 B; CHANGES at `:2595`; D-51 at `decisions.md:715`; D-05 SUPERSEDED at `:71`. **Approver tracking file (14,999 B claimed) is NOT in the planning dir — size unverifiable from here.**

### Verdict: NEEDS-REVISION — 8 of 11 blockers PASS; B1, B6, B4 did not fully land; 3 fresh 🔴 contradictions.

| Blocker | Verdict | Evidence / remaining |
|---|---|---|
| **B1** | **FAIL** | (a) re-resolve PASS (`:669`; wrapper immediately before each `cancel_schedule`); (b) skip receipt **PARTIAL** — `:730` enum `released\|already_absent\|not_released_classification_unknown\|failed` lacks `not_released_rebound_to_other`, counter unnamed; (c) residuals: `:688` "R5 — DISARM FIRST (the **creator's** armed schedules…)" (normative), `decisions.md:101/:107` (D-07 still requires the creator key), `:2342` (OPEN-9 unqualified). Fixes: reword `:688` to "(the arms whose C1 binding maps to P — B1)"; amend D-07 to the single canonical binding carrier; qualify OPEN-9 "C2 notify-key CLEARING only"; extend `:730` + name the counter. |
| **B6** | **FAIL** | forward-before-DELETE PASS (`:243`, `:252`); machine-only DELETE PASS (`:244`, `:313`, `:666`); **`:414` omits S5b-pre** while claiming the same order as §2.3. Fix: insert "S5b-pre (FORWARD pre-T queued CHAT rows)" between S5a and S5b at `:414` + "; the DELETE is machine-origin rows only". |
| **B9** | PASS | read at S0 (`:237`, `:252`, `:258`); OFF = legacy wholesale (`:258`, `:1046`, `:1056-1059`); no "predecessor left untouched"; code `registry.py:1252-1268` matches. |
| **B5** | PASS | all read paths dedicated-table (D-41 `:583`, `plan.md:1003`, `:1009`, `:821`, `:1379`); SKIP distinct action (`:324`; U-21/U-22). F4 nit at `:1000`. |
| **B2** | PASS (named checks) | §1.5 carrier `:161`; §2.5 sweep `:295` (FIND → teardown step 2 → 2b). Residual **F3**: `:283` still says the reconcile scans the `instance_ops_audit` record. |
| **B3** | PASS | ONE migration `:1809`/`:1835` (152→153); "NO FILE ADDED" only history `:2519`; Q-D re-answered `:1349`/`:1820`. |
| **B4** | **FAIL** | D-05 SUPERSEDED (`decisions.md:71`, `:81`); canonical `:315`; but **`:97`** (mermaid "tombstone row committed (same txn as the binding re-point)") and **`:167`** ("the tombstone INSERT and the binding re-point commit **together**") survive. Fix both to "tombstone + ledger act row ONE txn (D-22); the binding re-point is a SEPARATE, LATER CAS". |
| **B7** | PASS | property↔rule match (`:564` vs P-1 `:1643-1647`); `SUPERSEDE_REFUSAL_SURFACES` = **14** counted (`:940`); tool/HTTP-only row. |
| **B8** | PASS | 16 identical `supersession-read-failed` (0 in decisions.md); observer-kind set `supersede_intent`/`supersede_skipped_standing_duty`/`supersede_release` character-identical; variants only as deletion notes. |
| **B10** | PASS | every property file+pack (`:1787`); P-10 release gate (`:2167-2169`); mutation in EDITABLE `daemon/services/auto_continue_boot_pass.py` (`:1714`), `task/repository.py` NO EDIT (`:2004`). |
| **B11** | PASS | per-instance payload (`:1005-1007`; D-41 `:579-581`) — not a list payload. |

### Fresh contradictions in the changed text

1. 🔴 `plan.md:97` — old single-txn shape in the mermaid (verified).
2. 🔴 `plan.md:167` — "commit **together**" (verified).
3. 🔴 `plan.md:283` — "the only thing that finds it is the reconcile scanning the `instance_ops_audit` record (target index + pending outcome)" — contradicts the dedicated-table sweep 12 lines below (`:295`) (verified). Fix: dedicated-table FIND.
4. 🟡 `plan.md:258` / `:1058` "no … ledger act row" vs the OFF path's own audit row at `:1060-1061` + §7.5 `:1138-1140` — qualify: "no tombstone, no dedicated-table row, no release, no reconcile row; the ledger's refused act row is the only write".
5. 🟡 `plan.md:2626` absence-sweep claim "'creator's arms' as the release key: 0" is **false** — live at `:688` (sweep literally accurate, semantically incomplete).
6. 🟡 `plan.md:1000` `latest_for_target` row still says "the fence predicate's read" vs `:1003`/`:1007` ("ACT-SIDE MIRROR ONLY") — retitle.
7. 🟡 Dispatch-token set diverges: §6.3 `:953`/`:962` = 2 tokens (`instance-supersede`, `instance-supersede-release`) vs §12.2 `:2063` / D-35 `decisions.md:495` = 3 tokens (`instance-supersede`, `instance-supersede-skip-standing-duty`, `instance-release`) — declare one canonical set.
8. 🟡 "§5" cross-reference defect: §5 is the standing-duty classifier; the surface list is §3.3/§3.6 and the release set is §4 (`:875`, `:928`, `:931`, `:1643`, `:1882`, `:1889`, `:2358`, `:2359`, `:2429`).
9. 🟢 "line 809" drift at `:2490`; "(or clears)" loose forms at `:1381`/`:1656` (disclosed).

**Non-blocking (all present):** D-51 (`decisions.md:715`) · D-series collision stated (`plan.md:2239`; Open 46) · pins corrected (`:896`: REGISTERED_FAMILIES 20, CATALOG 26, 15/6) · census cap 25 acts/24 h (`:2038`) · one module name `supersession.py` (live `supersession_guard.py` = 0; retirement notes only) · "absent a fence-read error" head rule (`:8`).

**Binary-rollback carry:** PASS — recorded as REQUIRING a stage-time `ENSEMBLE_ROLLBACK_SAFE` adjudication (report item `:2137`; Open 45 `:2378`; "RECORDED, NOT FIXED" `:2615`); not an unstated risk.

**Six-old-strings classification:** mostly RIGHT (single-transaction-IMPOSSIBLE `:216`; creator-key; NO-FILE; 40-rows; +8; role=user; injected_message/context_kind; :809-813; target-emptied; clear-the-mapping disclosed). **One hides a contradiction:** `latest_for_target` at `:1000` (fresh #6) — it was not in the planner's absence sweep.

**Residuals:** code anchors base-relative (not re-derived in this delta); no pins executed; P-10 reddening asserted, not run.


---

## CYCLE-5 SPOT-CHECK — 2026-12-13 (twelve CYCLE-4 sites; plan FROZEN)

**Mode:** 2 read-only workers (`review-c5-sites-a` 4b16ced8 → sites 1–6; `review-c5-sites-b` 830b30b9 → sites 7–12 + sweep disclosure + false positives), skill `plan-review`, no `todo_*`. Dispatcher-verified: `decisions.md:99-107`, `plan.md:2626`, raw grep of "creator's armed schedules" (single hit).
**Integrity:** `01`–`04` + `architecture-recommendation.md` sha256 unchanged; `plan-review.md` prefix (31,920 B) = `516eb51d…` (cycle-3 whole intact), current 38,279 B = cycle-4 append only; `plan.md` 2,647 lines; `decisions.md` 1,107 lines; `## CHANGES — CYCLE-4 DELTA` at `:2633`. Approver-tracking item dropped from the claim — no unverifiable item remains.

### Verdict: PASS — 12/12 sites verified

| # | Site | Verdict | Evidence |
|---|---|---|---|
| 1 | `plan.md:688` | PASS | "the arms whose **C1 binding maps to P** — B1 — NEVER the creator key"; matches `:669` |
| 2 | `decisions.md:101`/`:107` | PASS | "the RELEASE key is the C1 BINDING carrier (i) ALONE… creator key = NOTIFY carrier… NEVER read as a release key"; `:107` "CONDITION MET… ONE path" |
| 3 | `plan.md:2342` | PASS | "**C2 notify-key clearing only** (B1: C2 is NEVER the release key)" |
| 4 | `plan.md:730` | PASS | enum `…\|not_released_rebound_to_other\|failed`; counter `supersede_not_released_rebound_to_other` at `:734` |
| 5 | `plan.md:414` | PASS | "S5a → **S5b-pre (FORWARD pre-T queued CHAT rows)** → terminate(P)… (S5b — **the DELETE is machine-origin rows only**)" |
| 6 | `plan.md:97` | PASS | "tombstone + ledger act row ONE txn (D-22); re-point = LATER CAS"; "same txn as the binding re-point" = 0 |
| 7 | `plan.md:167` | PASS | "commit in ONE transaction (D-22)… binding re-point is a SEPARATE, LATER CAS" |
| 8 | `plan.md:283`/`:295` | PASS | FIND = dedicated-table `status='pending'` sweep; ledger = act-side mirror "NEVER the work list" |
| 9 | `plan.md:258`/`:1058` | PASS | "no tombstone, no dedicated-table row, NO fence, no release, no reconcile row; the ledger's refused act row is the only write" — consistent with `:1060-1061`/§7.5 |
| 10 | `plan.md:1000` | PASS | "ACT-SIDE MIRROR ONLY… NOT the fence predicate's read"; consistent with `:1003` |
| 11 | dispatch tokens | PASS | one 3-token set (`instance-supersede`, `instance-supersede-skip-standing-duty`, `instance-release`) at `:467`, `:571`, `:953`, `:962`, `:2063`, D-35 `decisions.md:495`, `:2643`; no live variants (lookalikes are disclosed-dead/different family) |
| 12 | "§5" refs + `:2490` | PASS | "§5 (the surface list)" = 0, "§5 (the release set)" = 0, "§5's normative list" = 0; corrected at `:930` (§4) / `:931` (§3.3/§3.6); `:2490` reads "§5 (:808-813)" |

### Sweep disclosure and false positives

- **`:2626` disclosure: HONEST and TRUE.** It admits the prior state ("§4.2 step 1 still carried 'the creator's armed schedules'… was REWORDED this pass") and "0 live in normative text" is verified — the literal occurs only at `:2626` itself.
- **FP (a) `commit.*together`: CONFIRMED.** Surviving hits are benign (`:1231` Tier-1 `write_audit_and_act`, `:919`, `:2047`, D-35 pin-ceremony); the old supersession claim is gone.
- **FP (b): CONFIRMED.** "fence predicate's read" = 1 NEGATION (`:1000`); "creator's armed schedules" = 1 HISTORY (`:2626`); "same txn as the binding re-point" = 0. No live contradiction hidden.

### Non-blocking residuals

- 🟡 `decisions.md:99` (D-07 heading) + `:103` (REASONING) still say "TWO carriers, released idempotently across both" / "must be idempotent across both" — stale against the amended `:101`/`:107`; one-line reconcile before implementation.
- 🟢 `:2626` attributes the literal to "the CHANGES note" — it is only in the sweep line itself.
- 🟢 Out of the twelve-site scope: "§5's released set / released-set owner" phrasing survives at `:1449`, `:1816`, `:2366` while §4 owns the release set — flagged, not scored.
