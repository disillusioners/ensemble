# Plan Overview — Cross-Tree System Ari Room (SYSTEM-LEVEL COMMISSION #2)

**Commission:** Emperor "Go", 2026-12-03 — ONE cross-tree `system_kind='ari_room'` room for every Ari instance in every tree; root short-id identity; default `room_id`; retention confirmation.
**Lane:** worktree `/home/nea/ensemble-src-wt-xtree-ari-room`, branch `feature/cross-tree-ari-room`, base `0f63e145d` (= v0.32.15, LIVE), tree clean at plan time.
**Planned:** 2026-12-04 (UTC) by the planner dispatch.
**Status:** PLANNING ONLY. No source edited, no commit, no build, no test run, no tag cut, **no live promote**.
**Authority:** the design answers live in [`decisions.md`](decisions.md) — the **D-XR-1 … D-XR-19** decision rows (§1.1), the **LEADER RULINGS D1–D18** (§1.2), the rationales (§2), the architect's finding dispositions (§3.1), the hard constraints 1–13 (§4), the commission coverage map (§5), the open questions **Q-XR-1 … Q-XR-14** (§6) and the amendments **AMD-XR-1 … AMD-XR-64** (§7). This overview and the five phase files **cite** that text; they never re-decide it. The implementation-grade design input is [`technical-analysis.md`](technical-analysis.md) (READ-ONLY for this lane).
**Gate ledger:** [`component-checklist.md`](component-checklist.md) — the gate's changed-path list AND the body-predicate strings (see §14).
**Revision 12 (2026-12-05, FINAL FREEZE — rev 12 = FROZEN for release <tag TBD>):** the code review returned **APPROVE WITH NOTES (0 blocking)** and the security leg returned **PASS WITH DISCLOSED RESIDUALS** ⇒ the **design is settled** and this pass is the **LAST** one: the plan artifact is made to **agree with the code at its final bytes** (worktree HEAD `391be635c`, plan BASE `0f63e145d`), and the set is then **FROZEN**. **Five files** are edited (`plan-overview.md` · `phase3-plan.md` · `phase5-plan.md` · `component-checklist.md` · `decisions.md`); **no source file** is touched and **no commit** is made. **0 ids renumbered, 0 retired; 1 amendment appended** (`AMD-XR-64` — the Phase-3 reconcile block's omitted `elif membership_agent_id is None:` branch, now re-synced to the code's bytes; `decisions.md` §7's revision-12 addendum records the rest). The corrections: the **A-7 re-pin list reads SIX sites** (`:294` is **not** a re-pin site — R9-2); the **P-18 carry discriminator** is the **INSTANCE row's** `agent_id` (a NULL-agent_id membership whose instance is an Ari **is carried**); **R-XR-46**'s constructibility claim is corrected (legacy per-tree rooms are **not** global/sentinel ⇒ they **never enter the D4 branch** ⇒ the residual is reachable **ONLY via a seeded out-of-contract roster insert**) and now carries its **condition** (the disclosure holds **while global-room membership stays Ari-only** — enforced by the **caller-side membership gate**, not the resolver); the **two additional pins** (the R-XR-45 proof + the PG-marked index-guard integration test) are added to the **Phase-5 proof inventory** and the **ledger** — both in **existing declared files**, so the **declared set stays 30**; the **steady-state cost window** (W4) and the **cross-tree-wake release-note fragment** (W9) are added. **No `XR-C` row was added** ⇒ the §14 self-check still reads **98**; **no gate was added** ⇒ the census stays **57**; the **declared set stays 30**. The set's **re-runnable fingerprint** is recomputed over the **final bytes** (§14.4 / §14.8). **AFTER THIS PASS, NO FURTHER PLAN EDITS** unless the leader says so. ⚠️ **REVISION 12a (2026-12-05): the leader authorized ONE post-freeze addendum (§14.9) — the ONLY edit to the frozen set; the declared set grows 30 → 33 and the fingerprint is recomputed.** ⚠️ **REVISION 12b (2026-12-05): the leader authorized a SECOND post-freeze addendum (§14.10) — the release cut's pre-flight found `origin/latest` moved to `780d467e6` (v0.32.24). The tester's THREE lane-EVIDENCE files join the EXEMPTION class (**the declared set STAYS 33**); the containment gate is RESTATED as the CUT-TIME form (the literal lane-tip anchor `391be635c` is STALE and the merge-base form would go VACUOUS after the `--no-ff` merge); the CUT MECHANICS are recorded as facts (M · B · the 4-file bump · the annotated tag at the bump · the G3 stage-tree protection); and the fingerprint is recomputed. **Slot derived: next free = v0.32.25.**

**Revision 4 (2026-12-04, review-fix pass):** this overview and the ledger were **revised against the review-fixed body** (the governor-council reviewer's C1–C5 / W3 / W8 / W10 / W11 / W12 items folded into `decisions.md` AMD-XR-28…AMD-XR-33 and the phase files). The carve-out is now factored into the single helper `is_global_system_room(room)` (W4) — **semantics unchanged**, byte-equivalent to the reviewer-verified form (G1.9 guards the SQL spelling). The authority is now resolved from the **target member** (the proposal row at `proposal_seq` → its `member` NAME → the roster's `instance_id` via `list_members(..., active_only=False)` → `get_tree_root_id(target_iid)`), not the caller. The reconcile is **N-GENERAL** with per-room carry under the global lock, a `no_op` definition, and a substantive-only persist. The footprint gains `daemon/services/room_gc.py` (R-W12) and the `manager.py` symbol is corrected to `InstanceManager` (there is no `EnsembleManager`). **0 ids renumbered, 0 retired; N appended.**

**Revision 5 (2026-12-04, CLERICAL PASS):** the reviewer's verdict on revision 4 was **APPROVE WITH NOTES** — the design is verified sound against source and is **NOT** altered here. This pass is **CLERICAL**: every note is a correction to the plan's own text, gates or ledger — recorded as **AMD-XR-46 … AMD-XR-63** (`decisions.md` §7) and in the revision-5 correction table (§14.2 below / `component-checklist.md` §9.1). The load-bearing corrections: the **declared list gains `daemon/services/room_gc.py`** (R2 — the list now **equals the union of the five phases' footprints**, 28 paths); the containment gate's declared set is **re-spelled** (R1 — the old spelling printed a **FALSE LEAK**) and its scratch-tree result is recorded as **VACUOUS**; the GC-skip gate becomes a **functional probe** (XR-C-87); the reconcile's index **presence probe is moved onto the thread** and the AST detector is **widened** (N2); the duplicate retirement **reads its members first** and never hard-codes `member_count: 0` (N3); **G1.9 binds the helper's body to the SQL constants** (N5); the carve-out's spelling is **helper-form** in `decisions.md` (N6/N7); and the GC-immunity wording is **STRUCTURAL** with the **kind-only widening disclosed** (N10). The remaining notes are the counts, the import lines, the needle list, the four C1 edge-case proofs and the D7 disclosure line. **0 ids renumbered, 0 retired; 18 amendments appended.**

**Revision 3 (2026-12-04, SUPPLEMENT):** this overview and the ledger were **revised against the supplement-revised body** (the leader's rulings **D11–D13** and the amendments **AMD-XR-22…AMD-XR-27**, `decisions.md` §1.2 / §7). Five load-bearing folds: **(1) the A-2 hazard is OBSERVED on live** — live prod holds **4** ACTIVE `ari_room` rows and **no** index (`decisions.md` §0.2 E6/E7/E8; **E1 is SUPERSEDED**) ⇒ D2's guarded creation is **MANDATORY**, the reconcile is **N-GENERAL**, and the disclosure lists are **lists**; **(2) the SECOND SEAL** — a prompt edit re-pins **both** `agents/.prompt-artifacts.sha256` (217 rows) **and** `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`, 35 rows, **exactly two** Ari rows); **(3) Q1 RESOLVED** — no CORE-class DB override exists ⇒ the release-lane edits land at the **next Ari instance load**, no human row-retirement (the old release-note item is **replaced**); **(4) the two filed body defects are FIXED** (`phase1` G1.3/AC1.4, `phase3` T3.3/G3.2) plus a **third, newly found** one — the guideline's per-tree doctrine at **eleven further lines** (AMD-XR-27); **(5) the plan-set residuals** of the previous revision (the two body defects) are **closed** (§12).

**Revision 2 (2026-12-04):** this overview and the ledger were **revised against the revised body** (the architect's review + the leader's binding rulings D1–D10). The plan's shape changed in five load-bearing ways: **one release with a guarded index creation** (D2, the architect's two-cut split is OVERRULED), the **sentinel-room predicate** as one definition at two call sites (D1), the **per-room-lock carry** with a durable, fault-isolated disclosure (D3), the **proposal/decision authority** moved to the target member's own tree root (D4), the **prompt-artifact set** widened to four surfaces + the seal map + the 217-row manifest (D5), and the **legacy-view filtering** in place of marking the rows `left` (D6).

---

## 1. Objective

Give the fleet **ONE** standing Ari room — a single `system_kind='ari_room'` row per database that **every Ari instance joins, in every tree** — while keeping the room **readable by its members and by nobody else**, keeping **zero new authorization surface**, and keeping the prior lane's room semantics (short-id identity, `working_tags`, tag addressing, the 16-member cap — **15 effective Ari seats**, the reclaim, the kill-switches) intact.

The plan is complete when five phase files, this overview, `decisions.md` and `component-checklist.md` form one coherent, id-unique plan set whose every technical claim cites `file:line` at this worktree, whose every behaviour string appears **character-for-character** in the body, and whose ledger strings are **byte-identical** to the body blocks they gate on (§14).

**Mandate (Emperor, verbatim, from the commission):**

> "ONE cross-tree system room (the core). All Ari instances, across every tree, join the same `system_kind='ari_room'` room."

> "Readability: readable by its MEMBERS regardless of tree, by nobody else. Make it SYSTEM-owned (no tree root as owner) so the owner-ancestry conjunct grants nothing."

> "Single global materialization (idempotent, race-safe, unique on system_kind) replacing lazy per-tree materialization."

> "Root identity: the tree root's member_name is its 8-hex short id like everyone else."

> "Default room = the system room: `room_id` OPTIONAL on `room_set_working_tags`, `room_post`, `room_read`."

> "Retention: with one global room the per-tree accumulation concern dissolves — confirm and document; keep terminal-member reclaim. If room rows or message history need a bound, say so (don't build a purge unprompted)."

---

## 2. Scope

### 2.1 In scope

- **Phase 1 — Schema + ownership foundation (D-XR-1, D-XR-5, D-XR-14, D-XR-15):** the new migration file (**RECORD-ONLY**, `MANUAL: TRUE`), the model `__table_args__` mirror (per-dialect partial predicate), the **guarded** index creation (savepoint + caught `IntegrityError` + the structured warning + the unconditional call site), the two sentinel/kind constants, the **scope-keyed** system-room APIs, the extended parity pin sets and the **SQLite test-DB re-pins** (A-7). Tasks **T1.1–T1.11**; gates **G1.1–G1.10** (G1.10 = the guarded-creation **window** on live, D11).
- **Phase 2 — Predicate carve-out + global materialization (D-XR-2, D-XR-3, D-XR-4, D-XR-6, D-XR-15, D-XR-16):** `agent_id` propagation through four layers, the **sentinel-keyed** conjunct-3 carve-out, the two **sentinel-scoped** read-narrowing branches, the three machinery-only repository APIs, the fixed global lock key, the PATH-1 rewrite, the **corrected** adopt belt (the typed base `RoomError`, never `MemberNameCollisionError`), and the **system-room decision authority**, and the **B2 root self-join branch deletion** (moved here from Phase 4 — **S6**). Tasks **T2.1–T2.12**; gates **G2.1–G2.12**.
- **Phase 3 — Legacy reconcile (D-XR-7, D-XR-17, D-XR-18):** the in-code reconcile (retire → ensure → carry), the **per-room-lock** carry with **per-member fault isolation** and **`asyncio.to_thread`** discipline, the **durable** and **extended** disclosure dict, the **room-scoped, state-filtered** membership views, the terminal-member notice target, and the guarded-index **re-attempt** at the end of a successful reconcile. Tasks **T3.1–T3.8** (incl. **T3.4b**); gates **G3.1–G3.12** (G3.11 = the **N-general** reconcile, G3.12 = the disclosure lists are lists — D11).
- **Phase 4 — Root identity + default-room ergonomics (D-XR-8, D-XR-9, D-XR-10):** short-id naming for roots, the three optional-`room_id` input classes, the default-room resolver (reading the **scope-keyed** lookup) + refusal tokens, the `room id:` line in the joined-room block. Tasks **T4.1–T4.7**; gates **G4.1–G4.9**.
- **Phase 5 — Security leg + cross-tree verification + supersessions (D-XR-11, D-XR-12, D-XR-13, D-XR-16, D-XR-19):** the **ten** named negative proofs **plus** the review's **P-11…P-20**, the **D4** proposal-authority trio and the **D7** operator-lane duo, the cross-tree wake test, the **corrected** `to:` claims, the **prompt-artifact set** (all four surfaces + the seal map + the 217-row manifest), the **widened** containment check and the **rollback runbook** item. Tasks **T5.1–T5.7**; gates **G5.1–G5.11** (14 gates incl. G5.8a/b and G5.9b/c).
- The program-wide **plan-set integrity gate `G0.1`** (§10) and the **ledger↔body agreement** gate (§14).

### 2.2 Out of scope

- **NO LIVE PROMOTE.** The promote ceremony (nonce, 3-factor attestation, `current` flip, rollback decision) is the operator's; this lane ends at a staged, ceremony-ready release.
- **Re-cutting any applied migration.** The prior lane's `20261203_000000_add_room_tags_and_chatroom_system_kind.sql` is not touched; the new artefact is a NEW file (D-AR-7, reaffirmed in `decisions.md` §3). The new file is **record-only** — it is the persistent audit record of the index's definition, and the **creator** is the guarded live creation (D2 / D-XR-14).
- **The `_ensure_postgres_columns` shared statement list.** The plan's earlier PG-mirror statement there is **WITHDRAWN** (D2): that list runs in ONE transaction with NO exception handling, so a failing entry aborts the whole boot. The index's PG path rides the **guarded helper only**.
- **The architect's two-cut ship shape.** **OVERRULED by D2** — one release, both drivers, guarded creation. (The architect's split remains the **fallback**, and only after Phase 1 **reports back**.)
- **Any change to `_room_readable`'s body** — the narrowing lives at its two callers (D-XR-4).
- **Any new authorization surface** — no protected-target registry, no new gate, no new tool verb, no new agent-facing room lookup (D-XR-11, constraint 2). **The operator lane is DISCLOSED, not filtered** (D7 / D-XR-19).
- **A message-history bound / purge for the global room** (Q-XR-4 — the commission says "don't build a purge unprompted").
- **Per-recipient digest scope** and **`to:`-wakes** (Q-XR-11 — both **flagged for the Emperor, NOT absorbed**; the label swap between the architect's S-1/S-2 and the leader's naming is recorded in `decisions.md` §6).
- **The prior lane's own base-reds** (§9) — documented, not chased.
- **Any modification to the `agents/ari/rule.md` duty block** (`## Reporting Anomalies`, `:333-337`).
- **The prompt-artifact approval lane as a lane blocker.** The DB-override precondition (Q-XR-9) is an **operator read-only check** that goes into the release notes; the file + seal + manifest ship either way (D5).

### 2.3 Declared file footprint (the containment gate's input)

**CREATED (4):**

| Path | Why |
|---|---|
| `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` | the one partial unique index — **RECORD-ONLY** (`MANUAL: TRUE`); the persistent audit record, not the creator (D-XR-5, D2) |
| `tests/unit/repositories/test_room_system_room_global.py` | the Phase-5 security leg (the implementer may split it; **the split must be declared in the containment report**) |
| `tests/unit/repositories/test_room_system_room_index_guard.py` | the guarded-creation unit tests (Phase 1's T1.9): the duplicate-rows case (P-17), the happy path, the warning payload |
| `tests/unit/tools/test_room_default_system_room.py` | **Phase 4's CREATE** — the default-room resolver's behavioural tests (B7(c); `phase4-plan.md` §2). ⚠️ **R9-1 — DECLARED:** the file is in the release diff, so an undeclared path reads as a **LEAK** in Phase 5's **G5.5** (AC5.7) |

**MODIFIED — inside the room/ari-room area (6):**

| Path | Change |
|---|---|
| `daemon/repositories/room/models.py` | the two sentinel/kind constants (after `:166`); the `__table_args__` index mirror with the **per-dialect** partial predicate (`:198-207`); the `text` import (`:62-69`) |
| `daemon/repositories/room/membership.py` | `validate_room_join` signature + the **sentinel-keyed** conjunct-3 carve-out (`:236-314`); the models import |
| `daemon/repositories/room/repository.py` | the three machinery-only system-room APIs (T1.8) + `list_active_member_rows` (T3.1); the `agent_id` pass-through (`:917-930`); the two **sentinel-scoped** read branches (`:899-905`, `:1596-1605`); the **room-state filter** on `list_member_rooms` (T3.7a); `room_payload`'s `system_kind` (T2.11) |
| `daemon/repositories/room/service.py` | `validate_room_join` pass-through (`:307-321`); `list_member_rooms`' `include_closed_rooms` (T3.7b) |
| `daemon/services/joined_room_context.py` | the kind re-import (T1.6); the lock-key constant + PATH 1 rewrite (T2.9); the reconcile + its durable disclosure (T3.2–T3.4b); the block-builder's view belt (T3.7c); the B2 branch deletion (T2.12); the `room id:` line (T4.6) |
| `daemon/tools/room.py` | the **system-room decision gate** + the authority resolver (T2.11); the three optional `room_id` inputs, the refusal token and the resolver wiring (T4.3–T4.5) |

**MODIFIED — OUTSIDE the room area (9 rows here + 1 in TESTS — the containment-risk paths; each must be declared in the containment report):**

| Path | Change | Declared reason |
|---|---|---|
| `daemon/manager.py` | the **guarded** index-creation helper `InstanceManager._ensure_system_room_unique_index()` + its **unconditional** call site (T1.9) — **NOT** a statement tuple in the `_ensure_postgres_columns` shared list | **D2 / D-XR-14** — the shared list runs in ONE transaction with NO exception handling ⇒ an index statement there aborts the whole boot on any DB holding ≥2 active `system_kind` rows. The guarded helper runs in its **own** transaction with a SAVEPOINT. |
| `daemon/services/room_gc.py` | the **GC skip** for `system_kind IS NOT NULL` — **ONE line** at the P-idle candidate-append site (`:377-383`); the `_liveness_map` site (`:467-520`) needs no change because its `wanted` set derives from `idle_candidates` (R-W12 / D17) | **R-W12 / D-XR-19** — without it the global room is purge-eligible under P-idle with zero live members ⇒ a new room id is minted on re-materialization and every member's `room_id` default goes stale. The skip is an **immunity**, not a retention policy (Q-XR-14, deferred as an Emperor item). |
| `daemon/tools/instance.py` | **ONE** line in `_prepare_room_join` (`:3177-3178` — add `agent_id=agent_id`) | the spawn join path is the predicate's caller (D-XR-3) |
| `daemon/services/room_delivery.py` | the terminal-member notice target (`:909`) re-pointed at the **target member's own tree root** (T3.8a) | **D4 / D-XR-16** — under sentinel ownership the owner is not a live instance ⇒ the notice is never routed and **no proposal could ever be decided** |
| `agents/ari/rule.md` | `:270-271` only (the "ONE system room" sentence — **split across two lines**) | **D5** — the prompt still teaches "one system room per tree" (nearly inert surface) |
| `agents/ari/workflow.md` | `:381` — the **load-bearing** stale doctrine ("There is ONE predefined Ari Room per tree root") | **D5** — this is the surface that actually teaches the false doctrine |
| `agents/ari/tools_note.md` | `:1085` and `:1115` | **D5** — the same per-tree doctrine, twice |
| `docs/guidelines/guideline-ari-room.md` | **SEVENTEEN** lines — `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231` — **every** per-tree claim in the operator doctrine (the **widened** edit list, `phase5-plan.md` T5.4 §5b; AMD-XR-27). The needle `for that tree` hits **two** of them. **Not a prompt artifact ⇒ no seal row, no manifest row** | **D5** — the operator doctrine ("tree scoping is the technical limit of 'one room'") |
| `agents/.prompt-artifacts.sha256` | the `agents/ari/rule.md` (`:30`), `agents/ari/tools_note.md` (`:32`) and `agents/ari/workflow.md` (`:33`) rows re-sealed — **the row count stays 217** | **D5** — prompt artifacts are sealed; the re-pin lands in the same commit |
| `tests/test_chart_image_delivery_e2e.py` | the **seal map** `SEALED_SHA_BASELINES` (`:1425`): the `agents/ari/workflow.md` row (`:1461`) and the `agents/ari/rule.md` row (`:1518`) re-pinned (the historic bases are **not** touched) | **D5** — without it the legitimate change reads as a LEAK in the containment gate |

**TESTS MODIFIED (11 paths — supersessions, re-pins, additions, regenerations; + the 3 revision-12a entries below, AMD-XR-65):**

`tests/unit/repositories/test_room_models_and_migration.py` (the index/constraint pins, `:274`/`:308`); `tests/unit/repositories/test_room_migration_runner_execution.py` (the executed-schema pins, `:299+`); `tests/helpers/migration_execution.py` (the new migration's filename constant); `tests/unit/tools/test_instance_auto_join.py` (the **A-7** SQLite re-pins `:259/:319/:321/:385` **and** Phase 4's root-line pins `:150-160`, `:653`, `:742`); `tests/unit/repositories/test_room_repository.py` (the **A-7** re-pins `:1238`, `:1244`); `tests/unit/repositories/test_room_membership.py` (**additions only**); `tests/unit/tools/test_spawn_room_join.py` (**additions only**); `tests/unit/services/test_joined_room_context.py` (the block-content pin `:95`); `tests/unit/services/test_room_delivery.py` (**additions only** — the cross-tree wake test); `tests/test_chart_image_delivery_e2e.py` (the seal map, above); `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (the **REGENERATED** room-tool input-schema fixture — Phase 4's **T4.3** makes the three `room_id` inputs OPTIONAL ⇒ the fixture's `room` factory entry is stale the moment T4.3 lands and is regenerated in the **SAME COMMIT**; **R10-1**).

**TEST REGISTRATION + THE TWO ROOM PACKS (3) — the tester's post-freeze re-stamp (revision 12a, AMD-XR-65):**

| Path | Change |
|---|---|
| `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh` | the pack's `EXPECTED_NODES` **119 → 122** (`:58`) — the lane's security-leg additions moved the pack's collected-node count |
| `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh` | the pack's `EXPECTED_NODES` **161 → 160** (`:62`) — the **−1** is the legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip` |
| `.agents/tester/PACKS.md` | the pack ledger — rows **323** / **337** (the two room packs) re-stamped to the new counts, ONE commit with the packs |

**TESTS THAT MUST STAY GREEN UNMODIFIED (assertions, not edits):** `tests/unit/repositories/test_room_membership.py` (`:167/:173/:181/:300/:328`); `tests/unit/tools/test_spawn_room_join.py` (`:430/:441/:501/:163-171`); `tests/unit/services/test_room_delivery.py` (`:81/:858/:990/:711/:327/:167`); `tests/unit/repositories/test_room_gc_repository.py` (`:52`); `tests/unit/tools/test_pok_gate_tool_unit.py` (`:1009`); `tests/unit/tools/test_instance_auto_join.py` (`:91/:96/:103/:113/:195/:506` — ⚠️ **`:243` is NOT in this list**, see the carve-out below); `tests/unit/test_anomaly_report_duty_prompts.py` (the duty block, `agents/ari/rule.md:333-337`).

⚠️ **R9-3 — the THREE auto-join tests that are NOT green-unmodified (no phase, no gate and no criterion may cite them as green):** `tests/unit/tools/test_instance_auto_join.py` — **`:243`** (`test_reclaim_terminal_member`) is **re-scoped to the GLOBAL room by Phase 3** (T3.6-8: the base's legacy-room assertion cannot hold on the final tree); **`:280`** (`test_foreign_owned_marker_skip`) is **superseded at Phase 2** (T2.9 deletes the foreign-owned probe and its skip reason ⇒ the asserted string is unproducible; it was green at the Phase-1 boundary and is removed at the Phase-2 boundary); **`:306`** (`test_duplicate_markers_newest_wins`) is **adapted at Phase 1** (its `len(active) == 2` assertion is broken by Phase 1's own re-pin). ⇒ **None of the three is green-unmodified.** (The owning phases' §2 footprint rows and `phase5-plan.md` §5's R9-3 carve-out are the authority.)

⚠️ **`test_instance_auto_join.py:506` (`test_cap_held_after_reclaim_skip`) stays green only COINCIDENTALLY** — the cap it exercises now fires against the **GLOBAL** room ⇒ it is **not** an "unchanged semantics" claim and must not be cited as one (mirror: `phase3-plan.md` §6's note).

**The declared list, verbatim** (the ledger quotes this block character-for-character — `component-checklist.md` XR-C-30):

```text
CREATED
daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql
tests/unit/repositories/test_room_system_room_global.py
tests/unit/repositories/test_room_system_room_index_guard.py
tests/unit/tools/test_room_default_system_room.py
MODIFIED — inside the room/ari-room area
daemon/repositories/room/models.py
daemon/repositories/room/membership.py
daemon/repositories/room/repository.py
daemon/repositories/room/service.py
daemon/services/joined_room_context.py
daemon/tools/room.py
MODIFIED — OUTSIDE the room area (containment-risk)
daemon/manager.py
daemon/services/room_gc.py
daemon/tools/instance.py
daemon/services/room_delivery.py
agents/ari/rule.md
agents/ari/workflow.md
agents/ari/tools_note.md
docs/guidelines/guideline-ari-room.md
agents/.prompt-artifacts.sha256
MODIFIED — TESTS (supersessions, re-pins, additions)
tests/unit/repositories/test_room_models_and_migration.py
tests/unit/repositories/test_room_migration_runner_execution.py
tests/helpers/migration_execution.py
tests/unit/tools/test_instance_auto_join.py
tests/unit/repositories/test_room_repository.py
tests/unit/repositories/test_room_membership.py
tests/unit/tools/test_spawn_room_join.py
tests/unit/services/test_joined_room_context.py
tests/unit/services/test_room_delivery.py
tests/test_chart_image_delivery_e2e.py
tests/unit/tools/fixtures/module_level_inputs_c_base.json
test/packs/group_chat_room_a1a_repo_pins_unit_test.sh
test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh
.agents/tester/PACKS.md
```

⚠️ **R9-1 — the DECLARED SET is now 29 paths.** The added entry is `tests/unit/tools/test_room_default_system_room.py` — **Phase 4's CREATE** (`phase4-plan.md` §2) and the file **G4.6** runs. It is in the release diff, so an undeclared path reads as a **LEAK** in Phase 5's **G5.5** ⇒ **all three** copies of the declared set must name it: this block, the ledger's **XR-C-30** (byte-identical to this block), and the gate's own filter (`phase5-plan.md` §3.5's `/tmp/declared_paths.txt`). **The FLAT sorted position** — the gate's filter lists the paths sorted — is **after `tests/unit/tools/test_instance_auto_join.py`** and **before `tests/unit/tools/test_spawn_room_join.py`**; in **this block** the path sits in the **CREATED** group (it is a CREATE), so the block's four-group structure — not a flat sort — carries the grouping. The declared-set union check is re-runnable and its script is recorded in §14.2.

⚠️ **R10-1 — the DECLARED SET is now 30 paths.** The added entry is `tests/unit/tools/fixtures/module_level_inputs_c_base.json` — **Phase 4's T4.3 INVALIDATES it** (the three `room_id` inputs become OPTIONAL ⇒ the fixture's `room` factory entry pins a stale agent-visible schema) and the repo's own precedent requires **REGENERATING it in the SAME COMMIT** as the schema change (the landed implementation regenerated exactly the **three** `room_id`-carrying verbs — `room_post` · `room_read` · `room_set_working_tags`). It is in the release diff, so an undeclared path reads as a **LEAK** in Phase 5's **G5.5** ⇒ **all three** copies of the declared set must name it: this block, the ledger's **XR-C-30** (byte-identical to this block), and the gate's own filter (`phase5-plan.md` §3.5's `/tmp/declared_paths.txt`). **The FLAT sorted position** — the gate's filter lists the paths sorted — is **after `tests/unit/services/test_room_delivery.py`** and **before `tests/unit/tools/test_instance_auto_join.py`**; in **this block** the path sits in the **MODIFIED — TESTS** group (it is a MODIFIED path, not a CREATE), so the block's four-group structure — not a flat sort — carries the grouping. **Counts: total 29 → 30; the TESTS group 10 → 11; the by-kind breakdown's test files 13 → 14** (⚠️ **the sub-count convention chosen by this revision: the fixture is counted as a TEST FILE** — it lives under `tests/` — so the by-kind list keeps its **six** kinds and no new kind-bucket is introduced; every copy of the counts below uses this convention). The declared-set union check is re-runnable and its script is recorded in §14.2.

**Counts (unit = paths).** The declared list names **33 paths** in four groups — **4** CREATED, **6** inside the room/ari-room area, **9** OUTSIDE the room area (containment-risk), **14** TESTS. By kind — the **SEVEN-kind** breakdown, stated in every copy (⚠️ **revision 12a (AMD-XR-65) adds the seventh kind, the test registration**): **10** `daemon/` source paths (the Phase 1–5 code), **1** record-only migration (`.sql`), **3** prompt surfaces (`agents/ari/*.md`), **1** manifest (`agents/.prompt-artifacts.sha256`), **1** operator guideline, **16** test files (**14** + the two room packs, which live under `test/`), **1** test registration (`PACKS.md`, the pack ledger) — **= 33**; before revision 12a the list read **14** test files (⚠️ **R10-1 — the sub-count convention: the fixture `tests/unit/tools/fixtures/module_level_inputs_c_base.json` is counted as a TEST FILE** — it lives under `tests/` — so the by-kind list KEPT its **six** kinds until revision 12a introduced the **seventh** (the test registration); every copy of these counts now states the **seven-kind** breakdown). The §2.3 OUTSIDE group carries **9 rows here + 1 in TESTS** — the 9 non-test paths are the OUTSIDE group; the seal map `tests/test_chart_image_delivery_e2e.py` is the 10th containment-risk path and the verbatim block groups it under TESTS (it is also the last row of the §2.3 OUTSIDE table) — a **grouping** difference, not a **membership** one. **The declared list equals the union of the five phases' footprints** (§6.1's ordering applies; `docs/guidelines/README.md` is deliberately excluded — see the note below).

**Nothing else.** If the containment gate finds a path outside this list, the design leaked.
⚠️ **R11-1 — the containment comparison is scoped to THE LANE'S OWN COMMITS, and TWO directories are INSTRUMENT STATE.** FOREIGN commit `9652bab8c` (another lane's test-hygiene fix) RODE this branch mid-lane; its two own paths (`tests/test_prompt_approval_service.py` + `tests/test_prompt_version_resolution.py`) are **EXCLUDED** from this lane's containment — declaring them as this lane's work would be dishonest, and the commit's drop-vs-carry resolution belongs to the **RELEASE-CUT** (`decisions.md` §7's revision-11 line), NOT to the gate. **INSTRUMENT STATE — ONE exemption class, TWO directories:** the plan's own directory (`.agents/shared/planning/`) **and** the approver's own liveness pointer (`.agents/approver/`); **NEITHER is a deliverable**. ⇒ Phase 5's **G5.5** compares the **lane-only** diff (`0f63e145d` → `391be635c`) against the **30** declared paths above, with four `':!…'` exclusions (the two foreign paths + the two instrument directories); the **leak list is EMPTY** and the declared set is **UNCHANGED at 30**. ⚠️ **REVISION 12b (AMD-XR-67) — THE EXEMPTION IS NOW **THREE CLASSES**, AND THE COMPARISON IS THE CUT-TIME FORM.** The third class is the tester's **THREE lane-EVIDENCE files** — `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`, `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md` and `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md` — which exist only in the MAIN checkout (the file tools are bounded to the project main dir — anomaly `5c0b53f4`), are **UNTRACKED** and **NOT gitignored**; the repo tracks **2574 RESULTS + 498 LESSONS** files ⇒ evidence belongs in the repo, and **the giter copies the three into the lane worktree and commits them with this amendment**. They are **lane documentation/evidence, NOT feature paths** ⇒ **THE DECLARED SET STAYS 33**. ⚠️ **The literal lane-tip anchor `391be635c` is STALE** — the lane was rebased onto `9a08a2c10` — and the merge-base form would go **VACUOUS** after the `--no-ff` merge (`merge-base(origin/latest, HEAD) == HEAD` then ⇒ an empty diff ⇒ an empty leak list that proves nothing). ⇒ Phase 5's **G5.5** is therefore the **CUT-TIME form** `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — the two tokens are **SUBSTITUTION TOKENS, NOT shell syntax** (the giter RECORDS the `origin/latest` tip at cut time, substitutes the integration tip M, and REPORTS both shas with the result) — with **seven** `':!…'` exclusions (the two foreign paths + the two instrument directories + the three evidence files); the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` reads **36 changed paths before the three evidence exclusions, 33 after**.

⚠️ **R12a — the DECLARED SET is now 33 paths (the POST-FREEZE ADDENDUM, AMD-XR-65 — leader-authorized, the ONLY edit to the frozen set).** The tester's functional gate **PASSED (NET-NEW = ∅)** but the two room packs failed their **SLICING PROOF** purely because the lane added/removed tests; the tester re-stamps `EXPECTED_NODES` (pack a1a **119 → 122** at `:58`; pack a1b **161 → 160** at `:62`) plus `.agents/tester/PACKS.md` rows **323/337** as ONE commit. The **−1** on pack a1b is the legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip`. The three entries are declared in **all four copies** — this §2.3 (the mini-table above **and** the verbatim block), the ledger's **XR-C-30** (byte-identical re-copy), `phase5-plan.md` §3.5's flat filter, and **Phase 5's own §2 footprint** (the owning phase). **Flat sorted positions:** `.agents/tester/PACKS.md` **FIRST** (a leading dot sorts before letters); the two `test/packs/…` paths **before every `tests/…` path** (`test/` < `tests/`). The union script's extension filter is **widened to accept `.sh`** (the packs are shell scripts under `test/packs/`) — the same discipline as revision 9b's harvest-regex fix; the re-run reads **DECLARED: 33 | UNION: 33, both directions EMPTY**, and the lane-scoped **G5.5** re-run reads **33 = 33, the leak list EMPTY**. The freeze fingerprint is **RECOMPUTED** (§14.4 + §14.9). ⚠️ **REVISION 12b (AMD-XR-67): the set STAYS 33** — the three lane-EVIDENCE files are EXEMPT (a third exemption class), not DECLARED; the gate is the CUT-TIME form (see §14.10).

⚠️ **`docs/guidelines/README.md` is deliberately NOT in this list** (D12 / AMD-XR-27). The precedent `19e4c68b1` touched it because it **ADDED** `guideline-ari-room.md` (a seed-set table row + the prose clause at `docs/guidelines/README.md:155` / `:159`). **This lane edits an existing guideline's content and adds no new guideline document** ⇒ the README's clause stays true as written and carries **no** per-tree claim (verified: zero occurrences of `per tree` / `tree root` / `the tree's`). The containment gate must therefore show it **UNCHANGED** — an *exclusion* would weaken the gate, so the plan asserts its **absence from the diff** instead (Phase 5's **G5.9c**).

⚠️ **`tests/unit/test_anomaly_report_duty_prompts.py` is deliberately NOT in this list either** (D12): the historic base partition (`SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES`, `:148` / `:189`) is **not** re-pinned by this class of edit — that file only **reads** the seal map by AST (`:285-302`) and its duty-block pin is **content-based** (`text.endswith(DUTY_BLOCK)`, `DUTY_BLOCK_SHA256` at `:76`) ⇒ an edit above the trailing duty block cannot disturb it.

---

## 3. The design answers (decision table — the mirror of `decisions.md` §1)

Decision strings below are copied from `decisions.md` §1.1; that file is the sole authority. This table is a navigation aid, not a second source.

| ID | Question | Decision (short form — the authority text is `decisions.md` §1.1) | Primary evidence |
|---|---|---|---|
| **D-XR-1** | How does a room exist without a tree? | Documented sentinel, NOT nullable columns: `SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"` and `SYSTEM_ROOM_KIND_ARI = "ari_room"` in `daemon/repositories/room/models.py`; the sentinel is BOTH `tree_root_id` and `owner_instance_id` | `models.py:161-166`, `:217-224`; `repository.py:842-863`, `:668-671` |
| **D-XR-2** | How is the tree-root conjunct carved out? | `validate_room_join` grows `agent_id: str \| None = None`; conjunct 3 becomes an exact block keyed on the **SENTINEL ROOM** (`system_kind` **and** `tree_root_id == sentinel` **and** `owner_instance_id == sentinel`) **and** `agent_id == "ari"`; no new error class; the `elif` text stays byte-identical; `agent_id=None` ⇒ no carve-out | `membership.py:236-314`, `:275-281`; `test_room_membership.py:181` |
| **D-XR-3** | How does the joiner prove it is an Ari? | `agent_id` propagated through four layers (repository / service / auto-join PATH 2 / spawn tool `_prepare_room_join`) — this TIGHTENS the surface | `repository.py:917-930`; `service.py:307-321`; `joined_room_context.py:429`; `instance.py:3147`, `:3177-3178` |
| **D-XR-4** | How is the system room's read narrowed? | `_room_readable` (`repository.py:382-391`) is NOT MODIFIED; the narrowing is an explicit **sentinel-scoped** branch at its TWO callers (`:899-905`, `:1596-1605`) | `repository.py:382-391` |
| **D-XR-5** | What schema change backs "one global room"? | ONE new migration file — **RECORD-ONLY** (`-- MANUAL: TRUE`) — + the model mirror (**per-dialect** partial predicate) + the **guarded** live creation; the index is partial on `state='active'`; no new table | `migrations/README.md:38-49`; `runner.py:131-132`, `:858-867`; live evidence E1 |
| **D-XR-6** | How is the global room materialized? | Single global materialization; three machinery-only repository APIs; the fixed lock key `"ari-materialize:system"`; the PATH-1 rewrite with the **base-`RoomError`** adopt belt (P-16); the 5 hook sites need ZERO changes | `joined_room_context.py:236-330`, `:237`, `:275-283`; `repository.py:250-269`, `:600` |
| **D-XR-7** | What happens to the live per-tree rooms? | In-code RECONCILE (not a migration), under the global lock, idempotent, **retire → ensure global → carry**, enumerating legacy rooms in ANY state; the carry runs under the **per-room lock**; every repository call goes through `asyncio.to_thread`; per-member fault isolation; the disclosure is **durable** | `manager.py:9153-9160`; `membership.py:337-341`; `service.py:341-342`; live evidence E1/E2/E3 |
| **D-XR-8** | What is a tree root's identity in the global room? | The B2 root self-join branch is DELETED — **for CORRECTNESS** (its probe is instance-scoped ⇒ it could return the false name `'owner'`); roots join like everyone (8-hex short id, `role="child"`) | `joined_room_context.py:154-160`, `:370-409`, `:505`, `:534` |
| **D-XR-9** | What does an omitted `room_id` mean? | `room_id` OPTIONAL on three inputs; resolution in the tool factory, FIRST after `_gate`, before any repository call, through the **scope-keyed** lookup; refusal token `"default-room-not-available"`; the default is a convenience, never a grant | `room.py:240-241`, `:392`, `:430`, `:462`, `:704-715` |
| **D-XR-10** | How does an agent learn the global room's id? | The joined-room block gains `f"room id: {parts.room_id}\n"`; +≈50 chars against `ROOM_BLOCK_MAX_CHARS = 4000`; no cap change | `joined_room_context.py:78`, `:626-639`, `:800-806` |
| **D-XR-11** | Does cross-tree delivery work? | The router is already tree-agnostic; the cross-tree CAS wake is ACCEPTED + DISCLOSED **in consequences** (D9); the `to:` semantics are ACCEPTED for v1 with the **text corrected** (D8); NO protected-target mechanism (new auth surface ⇒ out of scope) | `room_delivery.py:174-248`, `:189`, `:857`, `:984-991`; `repository.py:1318-1348` |
| **D-XR-12** | What bounds the global room's growth? | Per-tree accumulation dissolves; the append-only message log is unbounded; DEFER a bound, do NOT build a purge; the reclaim is KEPT; the P-idle immunity is **STRUCTURAL** (R-W12 / AMD-XR-44) — a `system_kind IS NOT NULL` room never becomes a P-idle candidate; the skip is **kind-only**, so a **still-ACTIVE legacy per-tree** `ari_room` row is **also** P-idle-immune until the reconcile retires it (the **kind-only widening**, AMD-XR-44); and **P-close still reclaims CLOSED system rooms by design** (the immunity is against the **P-idle** arm only) | `room_gc.py:476-486`; `repository.py:1212-1307`, `:1645-1688` |
| **D-XR-13** | How does the fleet's guidance stop contradicting the code? | The **prompt-artifact set is updated IN THIS LANE** by the v0.32.15 release-commit mechanism: **all four** stale-doctrine surfaces + the seal map + the **217-row** manifest, regenerated in the same commit. The "the lane cannot complete this alone" premise is **withdrawn** | `agents/ari/rule.md:270-271`; `agents/ari/workflow.md:381`; `prompt_artifacts.py:265`; `prompt_version_service.py:120-152` |
| **D-XR-14** | How is the unique index created without bricking a boot? | **GUARDED live creation, ONE release, BOTH drivers.** A dedicated helper in its **own** transaction with a SAVEPOINT and a caught `IntegrityError`; the failure emits the structured warning (**count + the literal `reconcile required`**) and the boot continues; the `.sql` is **RECORD-ONLY**; the creation is **re-attempted** at the end of a successful reconcile | `manager.py:1118`, `:1123`, `:1140`, `:1150-1152`, `:1159`; `runner.py:131-132`, `:678-721`, `:858-867` |
| **D-XR-15** | How is a system room looked up? | **SCOPE-KEYED**: every system-room lookup carries the **sentinel-room predicate**. The enumeration API is deliberately NOT scope-keyed (it is the legacy surface). The intermediate state becomes "no global room ⇒ auto-join skips" (fail-closed) | `repository.py:704`, `:721`; `joined_room_context.py:241-243`, `:275-283` |
| **D-XR-16** | Who holds proposal/decision authority in a system room? | The **target member's own tree root** (`get_tree_root_id`), at two sites (the terminal-member notice target and the `room_task_decision` owner gate); the sentinel path is **unreachable**; normal rooms unchanged | `room_delivery.py:909`; `room.py:1210`; `instance/repository.py:840-858` |
| **D-XR-17** | How do retired legacy rooms stop surfacing? | The legacy membership rows **stay attached and ACTIVE** (Q-XR-5's 14-day history survives); every membership **view** is room-scoped and **state-filtered** ⇒ no double block, no stale roster, no doubled unread count | `repository.py:811-838`, `:888-890`; `joined_room_context.py:829-845` |
| **D-XR-18** | How is the reconcile's disclosure kept? | **DURABLE (persisted)**, **per-member fault-isolated**, and **extended** (rooms already closed; `agent_id IS NULL` as *unidentified*; missing-row vs terminal as two distinct reasons; the legacy→new name mapping); a later no-op run does not erase the last substantive disclosure | `joined_room_context.py:109-195`; `membership.py:337-341`; constraint 3 |
| **D-XR-19** | Is the global room visible on the operator lane? | **DISCLOSE, do not filter.** The anchor-less `GET /api/rooms` and the owner-scoped messages route are **pre-existing** operator postures; filtering them would be a **new auth surface** (barred). The posture is **disclosed and pinned** (P-11, P-12) | `repository.py:1527-1539`; `routers/rooms.py:522-524` |

### 3.1 The LEADER RULINGS (D1–D18) — the binding rulings of 2026-12-03 (D1–D10), the 2026-12-04 live-fact supplement (D11–D13) and the 2026-12-04 governor-council review-fix pass (D14–D18)

Recorded in `decisions.md` §1.2; each is **settled**, and the architect's corresponding finding is **folded in** or **overruled**.

| Ruling | What it settles | Where it lands in this plan set |
|---|---|---|
| **D1** | The **sentinel-room predicate** is ONE definition used at TWO call sites (the scope-keyed lookup and the join carve-out). A legacy per-tree room is never adopted, never read as the global room, never admits a cross-tree Ari, never resolves as the default `room_id`; the intermediate state is "no global room ⇒ auto-join skips" (fail-closed). | D-XR-2 + D-XR-15; Phase 1's T1.10 / gate **G1.9**; Phase 2's T2.1 / gate **G2.10**; Phase 4's T4.4b / gate **G4.8** |
| **D2** | **ONE release.** The partial unique index is **non-bricking on BOTH drivers**: the `.sql` is **RECORD-ONLY** (`MANUAL: TRUE`), the **PG shared-list statement is WITHDRAWN**, the live creation is a **savepoint-guarded** helper whose caught failure emits a structured warning (**count + the literal `reconcile required`**) and **never aborts the boot**, and it is **re-attempted** at the end of a successful reconcile under the global lock. The architect's two-cut split is **OVERRULED** (the fallback, if the implementer proves the guarded creation infeasible, requires a **report back first**). | D-XR-14 + D-XR-5; Phase 1's T1.1 / T1.9 / gates **G1.6–G1.9**; Phase 3's T3.2 step 4 / **AC3.17**; **proof P-17** |
| **D3** | The carry takes the global room's **per-room lock** around the **lock-held internal API** `join_room_in_session` (never the service `join_room` — the non-reentrant wedge); every repository call goes through `asyncio.to_thread`; the carry is **per-member fault-isolated**. | D-XR-7 + D-XR-18; Phase 3's T3.2 / gate **G3.7** + **G3.8**; **AC3.11**, **AC3.12** |
| **D4** | Proposal/decision authority in a system room = the **target member's own tree root**; the terminal notice routes there; `room_task_decision`'s gate follows the same authority; `room_payload` gains `system_kind`. **The footprint widens to `daemon/services/room_delivery.py`.** | D-XR-16; Phase 2's T2.11 / gate **G2.12**; Phase 3's T3.8 / gate **G3.10**; Phase 5's D4-a/b/c / gates **G5.8a** and **G5.8b** |
| **D5** | The prompt-artifact set covers **all four stale-doctrine surfaces** (`agents/ari/rule.md:270-271`, **`agents/ari/workflow.md:381`** — the load-bearing one, `agents/ari/tools_note.md:1085` and `:1115`, `docs/guidelines/guideline-ari-room.md`) **plus** the `agents/.prompt-artifacts.sha256` re-seal, the **seal map** in `tests/test_chart_image_delivery_e2e.py` and the **217-row** manifest regeneration. The **v0.32.15 release-commit mechanism** applies (the runtime `check_write` gates the tool wire sites, not release commits; the DB is overrides-only and the file is authoritative). The DB-override precondition is a **release-note item**, not a lane blocker. | D-XR-13; Phase 5's T5.4 / gate **G5.9**; **AC5.15**, **AC5.16** |
| **D6** | Legacy member rows **KEEP attached and ACTIVE** (Q-XR-5's 14-day readable history preserved) while every membership **view** becomes room-scoped and state-filtered, so retired rooms never surface in the joined-room block, the rosters or the digests. The trade-off (marking the rows `left` would strip the legacy read access) is stated. | D-XR-17; Phase 3's T3.7 / gate **G3.10**; **AC3.15** |
| **D7** | The operator lane is **DISCLOSED, not filtered**; the security enumeration must carry the qualifier (P-11 / P-12). | D-XR-19; Phase 5's T5.1a / gates **G5.7**, **G5.8a** and **G5.8b**; **AC5.13** |
| **D8** | `to:` stays **best-effort** for v1; the two false statements ("digest routing is a durable enqueue"; "the addressed lane never advances the delivered cursor ⇒ unread counts grow") are **WITHDRAWN**; the two scope expansions are **flagged, NOT absorbed**. | D-XR-11 + AMD-XR-8; Phase 5's T5.3; **§6 Q-XR-11**; **AC5.14** |
| **D9** | The cross-tree CAS disclosure is restated in **CONSEQUENCES** — **and carried verbatim in a RELEASE-NOTE FRAGMENT** (Phase 5's T5.2: a bare **@-mention wakes an idle/waiting foreign-tree member** and **destroys its "awaiting input" posture**; the **displaced parent does not self-heal**; the enqueue source is **`internal_agent:<author>`**); "may an @-interrupt across trees displace a foreign instance's bus-owned posture?" is escalated to the Emperor. | D-XR-11 + AMD-XR-11; Phase 5's T5.2 + **AC5.14**; **§6 Q-XR-8** |
| **D10** | The effective cap is **15 Ari seats** (the sentinel occupies one) — kept and disclosed, no change. | D-XR-12; **§6 Q-XR-1**; Phase 5's T5.6 |
| **D11** | **The A-2 hazard is OBSERVED on live** — live prod holds **4** ACTIVE `ari_room` rows and **NO** `system_kind` index (`decisions.md` §0.2 E6/E7/E8; **E1 is SUPERSEDED**). D2's guarded creation is therefore **MANDATORY, not precautionary**; the reconcile is **N-GENERAL** (enumerate **at reconcile time**, retire **ALL** legacy ACTIVE rows under the **ONE** global lock, carry every retired room's live members, survive a **fault between rooms**); the disclosure lists are **LISTS** of per-room entries `{room_id, tree_root_id, member_count}`. **The DB-level uniqueness invariant is ABSENT on live from the promote until the first successful reconcile** — operator-visible via the loud warning. | D-XR-5 + D-XR-7 + D-XR-14 + D-XR-18; Phase 1's T1.9 / gates **G1.6** + **G1.10**; Phase 3's T3.2 / T3.4 / gates **G3.11** + **G3.12**; **proof P-17** |
| **D12** | **The SECOND SEAL** — a release-lane prompt edit re-pins **BOTH** `agents/.prompt-artifacts.sha256` (**217** rows) **AND** `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`, **35 rows**) — **exactly TWO** seal-map rows (`agents/ari/workflow.md` `:1461`, `agents/ari/rule.md` `:1518`); `agents/ari/tools_note.md` has **no** seal-map row; `docs/guidelines/guideline-ari-room.md` has **neither**. `SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES` are **not** re-pinned by this class of edit. | D-XR-13; Phase 5's T5.4 / gate **G5.9** (+ **G5.9c**); the ledger's **XR-C-68** / **XR-C-69** |
| **D13** | **Q1 RESOLVED** — no CORE-class DB override exists for any Ari artifact ⇒ the release-lane prompt edits are **effective at the next Ari instance load** and **no human row-retirement is required**. The old release-note item is **replaced**; the **loader-instantiation caveat** (already-running Ari instances keep the old doctrine until they reload) is **disclosed**, not a blocker. | D-XR-13 + D5; Phase 5's T5.4 / gate **G5.9**; the ledger's **XR-C-70** / **XR-C-71** |
| **D14** | **ANY `DBAPIError` is caught by the guarded index creation** (R-W3) — "non-bricking" means every database fault class, not only `IntegrityError`; the savepoint rolls back, a distinct loud warning is emitted per class, `created=False` is returned, and the boot continues (the pysqlite `isolation_level`/SAVEPOINT caveat is named). | D-XR-14 §2.14; Phase 1's T1.9a / gates **G1.6** / **AC1.8** / **AC1.13**; **proof P-17** |
| **D15** | **The live-view room-state filter is SCOPED to `system_kind IS NOT NULL` rooms ONLY** (R-W6) — retired legacy system rooms only; normal `room_close`d rooms keep today's behaviour (KEEP 'nothing else changes'). | D-XR-17 §2.17; Phase 3's T3.7a / T3.7c; **AC3.15** |
| **D16** | **The decider is ARI-ONLY** (R-W11) — under sentinel ownership the only authority a caller can hold is an Ari tree root; the terminal notice routes there; `room_task_decision`'s gate follows the same authority; **no notice-only path for non-Ari roots** (a new auth surface, barred). | D-XR-16 §2.16; Phase 2's T2.11 / gate **G2.12**; Phase 5's **G5.8a** and **G5.8b** |
| **D17** | **STRUCTURAL GC immunity for the SYSTEM rooms** (R-W12) — a room with `system_kind IS NOT NULL` never becomes a P-idle candidate (ONE line at `room_gc.py:377-383`); the global room is **not** P-idle-purgeable, and (never being closed) not P-close-purgeable either. **The consequence is disclosed: the global room's message history is UNBOUNDED** (no GC, no purge, no cap) ⇒ Q-XR-4 stays DEFERRED and the escalation is **Q-XR-14**. | D-XR-12 §2.12; Phase 5's T5.6 / T5.8 / gate **G5.11** |
| **D18** | **The record-only `.sql` exception is recorded in `decisions.md`, and `daemon/migrations/runner.py` is NOT touched** (R-S4) — no new containment-risk file for a comment. | **AMD-XR-43**; Phase 1's T1.1 / **AC1.7** |

---

## 4. Commission coverage map (A–I)

See `decisions.md` §5 for the same map with the delivering decisions and phases. Summary: **A** → Phases 1–2 · **B** → Phases 1–2 · **C** → Phases 2 + 5 (with the **operator-lane qualifier**) · **D** → Phases 1–2 (the **guarded** index) · **E** → Phase 3 · **F** → Phases 3 + 5 · **G** → Phase 4 · **H** → Phase 4 · **I** → Phases 3 + 5.

**KEEP items honoured:** author-exclusion on `tag:<t>` (untouched, `room_delivery.py:189`); `_room_readable` untouched for every non-system room (D-XR-4); no new auth surface (constraint 2 — the operator lane is **disclosed**, not filtered, D7); kill-switch posture (D-AR-6 unaffected — no switch added or removed); event-loop discipline (constraint 4 — every DB touch through `asyncio.to_thread`).

---

## 5. Phase breakdown

| # | Name | File | Objective | Tasks | Gates | Depends on |
|---|------|------|-----------|-------|-------|------------|
| 1 | Schema + ownership foundation | `phase1-plan.md` | The **guarded** index creation + the record-only `.sql` + the model mirror (per-dialect) + the sentinel/kind constants + the **scope-keyed** APIs + the parity pins + the **SQLite re-pins** + the **live window** (G1.10) | T1.1–T1.11 | G1.1–G1.10 | — |
| 2 | Predicate carve-out + global materialization | `phase2-plan.md` | The **sentinel-keyed** carve-out, the two sentinel-scoped read branches, the scope-keyed APIs, the lock key, the PATH-1 rewrite, the **corrected** adopt belt, the **system-room decision authority**, the **B2 branch deletion** (T2.12 — moved here from Phase 4, S6) | T2.1–T2.12 | G2.1–G2.12 | Phase 1 |
| 3 | Legacy reconcile | `phase3-plan.md` | Retire the live per-tree rooms (**N of them**), carry their live Ari members **under the per-room lock**, disclose durably (**per-room lists**), filter the legacy **views**, re-point the notice target, re-attempt the index | T3.1–T3.8 | G3.1–G3.12 | Phase 2 |
| 4 | Root identity + default-room ergonomics | `phase4-plan.md` | The B2 deletion is **DISCHARGED in Phase 2** (T2.12 — S6); roots join by short id; `room_id` optional on three inputs with the **scope-keyed** resolver; the `room id:` block line | T4.1–T4.7 | G4.1–G4.9 | Phase 2 |
| 5 | Security leg + cross-tree verification + supersessions | `phase5-plan.md` | The ten proofs **plus** P-11…P-20, the D4 trio and the D7 duo; the cross-tree wake test; the **corrected** `to:` claims; the **four-surface** prompt set + the seal map + the 217-row manifest; the widened containment check; the rollback note | T5.1–T5.7 | G5.1–G5.11 | Phases 1–4 |

**The acceptance-criteria ids the body mints:** Phase 1 → **AC1.1–AC1.14** · Phase 2 → **AC2.1–AC2.13** · Phase 3 → **AC3.1–AC3.23** · Phase 4 → **AC4.1–AC4.12** · Phase 5 → **AC5.1–AC5.19**. **The four ids minted in Phase 3 by the revision-4 review-fix pass — AC3.20** (W1 · the INSTANCE-row `agent_id` test) **· AC3.21** (W5 · the per-room fault isolation) **· AC3.22** (W10 · the non-canonical duplicate's retirement) **· AC3.23** (C2 · the four notice sites) **— are defined at `phase3-plan.md:1229-1232` and cross-referenced from `decisions.md` §7's addendum.**

---

## 6. Dependency & coupling map

### 6.1 Strict ordering

```
Phase 1 (guarded index + constants + scope-keyed APIs)
   └─► Phase 2 (sentinel-keyed carve-out + global materialization + decision authority)
          ├─► Phase 3 (legacy reconcile: retire → ensure → carry under the per-room lock)
          └─► Phase 4 (root identity + default room_id via the scope-keyed resolver)
                 └─► Phase 5 (security leg + prompt set + containment + rollback note)
```

- **Phase 1 → Phase 2 is strict.** Phase 2's carve-out imports `SYSTEM_ROOM_KIND_ARI` **and** `SYSTEM_ROOM_TREE_SCOPE_ID`; its materialization writes `SYSTEM_ROOM_TREE_SCOPE_ID`; both live in `models.py` (Phase 1). Phase 2's PATH-1 rewrite also assumes the index is live (the adopt belt's race window closes only once the index lands).
- **Phase 1 → Phase 3 is strict** (the re-attempt of the guarded creation lives in the reconcile; the machinery APIs are Phase 1's T1.8).
- **Phase 2 → Phase 3 is strict.** The reconcile calls `list_system_rooms_by_kind` / `retire_system_room` and runs inside the global lock; it reaches `join_room_in_session` through `_join_member_sync` **under the per-room lock** (D3).
- **Phase 2 → Phase 4 is strict.** Phase 2 deletes the B2 branch (T2.12), which must go once the global room's owner is the sentinel; Phase 4's default-room resolver resolves the **scope-keyed** global row (Phase 2's T1.8a).
- **Phase 4 → Phase 5 is strict** for the block-content pin (the `room id:` line changes `test_joined_room_context.py:95`).
- **Phase 2 → Phase 3/5 is strict for the GC skip (revision 5 — the GC-ordering hazard).** Phase 5's T5.8 skip reads `room.get("system_kind")` off the GC's room rows; those rows carry the key **only because Phase 2's T2.11 adds `system_kind` to `room_payload`** ⇒ applied before Phase 2 the skip is a **silent no-op** and R-W12's ruling is void. The skip also lands **after Phase 3's reconcile**, which retires the legacy ACTIVE rows and thereby bounds the **kind-only widening** (N10).

### 6.2 Independent work

- **Phase 1's model mirror + the SQLite re-pins** touch no Phase-2 file — parallelisable.
- **Phase 4's three input classes + resolver** (all in `daemon/tools/room.py`) touch no Phase-3 file — parallelisable with Phase 3.
- **Phase 5's prompt set + the seal map + the manifest** touch no production file.
- **Phase 5's cross-tree wake test** (in `tests/unit/services/test_room_delivery.py`) touches no production file.

### 6.3 Coupling matrix (phase × phase)

| | Ph1 | Ph2 | Ph3 | Ph4 | Ph5 |
|---|---|---|---|---|---|
| **Ph1** | — | **STRONG** the constants + the scope-keyed APIs + the index the adopt belt relies on | MEDIUM the reconcile re-attempts the guarded creation | none | MEDIUM the parity pins are gate inputs |
| **Ph2** | **STRONG** | — | **STRONG** the reconcile runs inside Phase 2's lock and calls Phase 2's APIs | **STRONG** Phase 4's resolver resolves Phase 2's global row; the B2 branch goes only under Phase 2's sentinel owner | MEDIUM the proofs exercise Phase 2's predicates |
| **Ph3** | MEDIUM | **STRONG** | — | none | **STRONG** the reconcile's disclosure + idempotency + the notice target are Phase 5's proofs |
| **Ph4** | none | **STRONG** | none | — | MEDIUM the default path + the block id feed the proofs |
| **Ph5** | MEDIUM | MEDIUM | MEDIUM | MEDIUM | — |

### 6.4 What a partial implementation leaves broken — **INTERMEDIATE STATES THAT MUST NOT SHIP**

| Partial state | What is broken | Why it must not ship |
|---|---|---|
| **Phase 1 only** | The index exists (or the guarded creation warns); the carve-out does not; every Ari spawn still materializes a PER-TREE room — and the index makes the **second** such materialization **fail**. Ari auto-join starts skipping fleet-wide. | The index alone converts a benign per-tree model into a fleet-wide auto-join failure. |
| **Phase 2 without Phase 3** | The global room exists **alongside** the legacy per-tree rooms — but the index forbids two ACTIVE `ari_room` rows, so the global room's creation **fails** until the legacy row is retired. **With D1 this is now fail-closed**: the scope-keyed lookup means "no global room ⇒ auto-join skips" rather than "cross-tree Aris join a tree-scoped room". | The commission's named intermediate state; the retire is not cosmetic — it frees the slot. |
| **Phase 3 without Phase 2** | The reconcile has no global room to carry into and no machinery APIs to call. | Not implementable. |
| **Phase 4 without Phase 2** | The B2 branch is still live under a per-tree model; the default-room resolver would resolve to a per-tree room, so "the default" would be **tree-scoped**, defeating commission item 3. | The default would silently be the wrong room. |
| **Phase 2 + 3 without Phase 1** | No DB-level backstop; the code-level lock is the only guard (within one daemon that is sufficient; across daemons it is not). | The commission asks for "unique on system_kind" — a code-level guarantee only. |
| **Phase 5 without Phase 4** | The prompt still says "one system room per tree" in all four surfaces, and the joined-room block carries no room id, so the **explicit** path is the only way to name the room. | Accepted drift ONLY if the approval lane is withheld — see Q-XR-6/Q-XR-9 and Phase 5's fallback. |
| **Any partial state** | The **DB-level** "unique on system_kind" invariant may be absent (the guarded creation warned and deferred). | The **operator-visible warning** is the signal and the reconcile is the cure; the code-level invariant holds from the first boot. |

**Ship rule:** the release carries Phases 1–5 together. Phase 5's containment gate asserts the changed-path list (§2.3) matches the release's actual diff.

---

## 7. Risks (R-XR-1 … R-XR-46 — program risks; phase-local risks live in each phase file)

| ID | Risk | Impact | Mitigation / the gate that catches it |
|---|---|---|---|
| **R-XR-1** | The global room's creation is refused by the index while the legacy row is active ⇒ fleet-wide auto-join skips. | **critical** | The retire-first ordering (D-XR-7, AMD-XR-1) is mandatory; Phase 3's ordering test asserts the retire precedes the create; the Phase-5 live smoke asserts one ACTIVE `ari_room` row and a successful join. |
| **R-XR-2** | The carve-out opens a **legacy** room to a cross-tree Ari during the deploy→first-Ari-spawn window. | medium | **Narrowed by D1**: the carve-out is keyed on the **sentinel room**, so a legacy per-tree room is never carve-out-eligible; the window's posture is now "no global room ⇒ auto-join skips" (fail-closed). Disclosed in `decisions.md` §2.7 and the Phase-5 report. |
| **R-XR-3** | `_room_readable`'s body is edited ⇒ every normal-room read pin reddens and the narrow-branch contract is lost. | high | The AST byte-identity assertion (Phase 5, proof #6) — `_room_readable`'s source must equal the base source byte-for-byte. |
| **R-XR-4** | The `agent_id` propagation misses a layer ⇒ either the carve-out never opens (every Ari refuses) or the agent gate is absent (a non-Ari joins). | high | The four-layer propagation assertion (Phase 2's **G2.5**) + the non-Ari refusal proof (Phase 5, proof #3) and **P-20**. |
| **R-XR-5** | The default-room resolver becomes an authorization bypass (a non-member Ari posts by omitting `room_id`). | **critical** | The "default resolves, membership gate still refuses" test (Phase 4) — the resolution must SUCCEED and the EXISTING gate must refuse (**AC4.6**). |
| **R-XR-6** | The resolver runs after a repository call ⇒ an event-loop violation or a room-existence leak. | medium | The resolver-placement assertion (Phase 4's **G4.3**): the resolution call precedes the first `room_service`/`repo` touch in each of the three verbs. |
| **R-XR-7** | The default resolution leaks the global room's existence to a non-Ari (capability oracle). | medium | The non-Ari refusal token `"default-room-not-available"` fires **before** any repository call (Phase 4). |
| **R-XR-8** | The index cannot be created on a database that already holds **≥2** active `ari_room` rows. | high | **CONTAINED by D2**: the guarded creation warns and the boot continues; Phase 3 re-attempts after the reconcile. The residual is R-XR-23. |
| **R-XR-9** | The reconcile loses members (terminal / missing-row / non-Ari / unidentified) without disclosure. | high | The **durable, extended** disclosure is asserted (Phase 3's **G3.9** + **AC3.13**/**AC3.14**); the carry rules are per-member and disclosed, never silent. |
| **R-XR-10** | The reconcile runs on EVERY Ari spawn and adds measurable latency. | medium | The steady state is an idempotent no-op (enumerate → all retired → all carried); the Phase-3 test asserts the second run mutates nothing. ⚠️ **REVISION 5 (N13) — the per-run cost is ACKNOWLEDGED, not hidden:** every Ari spawn pays **N legacy member-row reads** (one per enumerated legacy room — the ANY-state enumeration keeps the retired legacy rooms visible, so **N does not fall to zero** until the P-close purge reclaims them) **plus N agent-id queries** (one batched `get_agent_ids_for` per room). The cost scales with the **number of legacy rows**, not with the fleet, and it drops to zero once those rows are purged. **C3 fixed the never-empty legacy enumeration** — the reconcile now reaches steady state: a second run persists nothing and re-fires no DDL (the `no_op` definition: nothing retired AND nothing carried AND no carry failures this run). |
| **R-XR-11** | The B2 deletion flips the auto-join pins RED and the re-pin is written too broadly, masking a real regression. | high | The supersession is scoped: exactly one membership row, `member_name == <8-hex short id of the root>`, `role == 'child'`. The reviewer's job is to check the re-pin asserts the NEW truth (**AC4.10**). |
| **R-XR-12** | The `room id:` line pushes the joined-room block past `ROOM_BLOCK_MAX_CHARS = 4000`. | medium | The block-budget test (Phase 4) — the block stays within the cap with the new line; the section-aware fit is unchanged. |
| **R-XR-13** | The global member cap silently under-joins when >15 Aris are live simultaneously. | medium | **D10: 15 effective Ari seats** (the sentinel's owner row consumes one of the 16); live evidence E4 = 2 live Aris today; the over-cap path is a stamped skip + log, never a fault. |
| **R-XR-14** | The cross-tree CAS wake flips a foreign-tree instance's status. | medium | ACCEPTED + DISCLOSED (D-XR-11, D9) — now stated in **CONSEQUENCES**, not "only addressed members are affected". The cross-tree wake test (Phase 5) proves the behaviour is intentional; see also R-XR-31. |
| **R-XR-15** | The global room's message log grows unbounded. | low | Q-XR-4 (defer a bound; monitor `message_count`); reads stay bounded by the existing caps. |
| **R-XR-16** | The `agents/ari/rule.md` edit is refused ⇒ the fleet keeps stale guidance. | ~~medium~~ **withdrawn as a fallback** | **D5**: the release-commit mechanism IS the mechanism (the runtime `check_write` gates the tool wire sites, not a release commit; the DB is overrides-only). The residual is the **DB-override precondition** (Q-XR-9) — a release-note item, not a lane blocker. |
| **R-XR-17** | The seal manifest or the seal map is not re-pinned ⇒ the prompt-artifact seal tests redden. | medium | The re-pin lands in the same commit as the prompt edits (D5); Phase 5's **G5.9** covers the four surfaces, the seal map and the 217-row manifest. |
| **R-XR-18** | The containment footprint leaks (an undeclared path is modified). | medium | The changed-path containment check (Phase 5's **G5.5**) against the **widened** §2.3; an undeclared path fails the gate. |
| **R-XR-19** | The index creator is forgotten ⇒ no index on an existing database. | high | The **guarded** helper + its unconditional call site (Phase 1's **G1.6**/**G1.9**, **AC1.9**) + the Phase-3 re-attempt (**AC3.17**). |
| **R-XR-20** | The model index mirror needs `text` from sqlalchemy and the import is missing ⇒ `ImportError` at import time, which reddens EVERYTHING. | high | The import assertion in Phase 1's verification (the constant is referenced at module import). |
| **R-XR-21** | The tree-agnosticism assumption breaks outside `room_delivery.py` (e.g. the injection path). | medium | The cross-tree wake test (Phase 5) exercises the whole path end-to-end, not just the router. |
| **R-XR-22** | Retiring the legacy rooms changes what a former member can read. | low | **D6**: the rows stay ACTIVE (Q-XR-5's 14-day history survives) and the **views** are filtered — the read predicate still grants ACTIVE members access. |
| **R-XR-23** | **NEW (D2).** The guarded creation's warning may never be seen ⇒ the **DB-level** "unique on system_kind" invariant silently stays unsatisfied while the code-level invariant holds. | medium | The warning is the operator's signal (**count + the literal `reconcile required`**); the reconcile is the cure and the creation is re-attempted at its end. Phase 1's live pre-flight (**G1.5**) reports the count; **Q-XR-10** is the operator check. **The residual is stated, not hidden.** |
| **R-XR-24** | **NEW (D2).** The `.sql` file is **RECORD-ONLY** — the ledger's persistent record is **not** what the runner executes, so a reviewer may read the migration file and believe the index is applied. | medium | The file header states the relation to the guarded creation in one sentence; Phase 1's **G1.7** asserts the `-- MANUAL: TRUE` marker and the runner's manual-skip path; **AC1.7**. |
| **R-XR-25** | **NEW (D6).** D6's view filtering **misses a surface** ⇒ the double block returns (a closed legacy room renders a stale roster and a doubled unread count against the shared 4000-char budget). | medium | The filter is applied at the **query** (`list_member_rooms`, room-state filter) **and** at the **render site** (the block builder's belt) — two layers; Phase 3's **G3.10** + **AC3.15** assert the retired room never surfaces. |
| **R-XR-26** | **NEW (D4).** The proposal-authority change touches the **delivery path** (`daemon/services/room_delivery.py`) — a mistake there silently makes every tree's terminal-member proposals undeliverable again. | high | The resolver is a **separate method** with the system-room branch **sentinel-scoped** (normal rooms keep the owner target verbatim); Phase 3's **G3.10** + Phase 5's D4-a/b/c pin it; the footprint widens so the containment gate sees the change. |
| **R-XR-27** | **NEW (A-14.3/A-14.4).** The retire fires **no** `room_closed` broadcast and the join/leave events land on the **sentinel's dead event stream** ⇒ global-room roster changes are **event-invisible** and orphan `event` rows accumulate. | low | Disclosed (AMD-XR-21); not fixed by this lane. The roster's truth is the **database**, not the event stream; the reconciliation is idempotent and re-runnable. |
| **R-XR-28** | **NEW (A-14.5).** The global room's **SSE anchor 404s** (`routers/messages.py:1040-1049`) ⇒ an operator tailing the room's stream sees nothing. | low | Disclosed (AMD-XR-21); the reads through `room_read` / the digest are unaffected. |
| **R-XR-29** | **NEW (A-14.7).** **Rollback hazard**: rolling back to the OLD binary **with the index live** makes the old per-tree `create_room` violate the index ⇒ auto-join degrades to a **stamped skip** (fail-closed, no crash) and the fleet silently loses its Ari Room until the new binary returns. | medium | The **rollback runbook item** is mandatory in the release notes (Phase 5's T5.7 / **G5.10**): drop the index first (the Phase-1 DOWN, additive-only, safe at any time); the index is re-created by the guarded path at the next boot. The operator's read-only index check is in **G5.6**. |
| **R-XR-30** | **NEW (D9).** On the **enqueue** lane the source is `internal_agent:<author_instance_id>` ⇒ a cross-tree room post reaches the recipient as an **ordinary agent-to-agent dispatch**, indistinguishable from a direct instance message in-context (only the interrupt lane carries `source="room:…"`). | medium | Disclosed in the **consequences** list (Phase 5's T5.2); the "no direct instance message" rule is **prompt-only** (`agents/ari/rule.md:300-318`) — nothing in `daemon/` refuses a direct `send_message`, so the lane neither weakens nor strengthens it. |
| **R-XR-31** | **NEW (D9).** A bare @-mention in the global room can flip a **foreign-tree** instance from `waiting` to `running`, destroying its "awaiting next user input" posture; the displaced parent is **not self-healing** and two foreign-tree control-plane premises break. | medium | ACCEPTED + DISCLOSED at consequence level; the cross-tree wake test pins the behaviour and asserts a **paused** foreign target is not woken; escalated to the Emperor as **Q-XR-8**. A guard would be a **product** call, not a local fix. |
| **R-XR-32** | **NEW (D8).** The retained `to:` best-effort weakness: an addressed post can fall out of the 3-row digest window before the addressee's next turn, and there is **no per-recipient unread signal** for it. | low | The two false statements are **withdrawn** and the truth is stated (Phase 5's T5.3); the cheap in-scope mitigations are adopted (the "a `to:` is a ROUTE, not a delivery" prompt rule; an `unresolved` addressing warning is a **delivery failure to report**). Per-recipient digest scope and `to:`-wakes are escalated as **Q-XR-11**, **NOT absorbed**. |
| **R-XR-33** | **NEW (A-7).** The model mirror's index lands in **every** SQLite test database ⇒ any test that legitimately creates a second ACTIVE `ari_room` row goes RED from the cut onward. | medium | The **six** re-pin sites are enumerated and the invariant ("no SQLite test database may hold TWO ACTIVE `ari_room` rows") is asserted by Phase 1's **G1.8**; the re-pin must assert the NEW truth, not merely be green. ⚠️ **REVISION 12 (R12-1): `:294` is NOT a re-pin site** (Phase 1's **R9-2**) — its test seeds exactly **ONE** ACTIVE `ari_room` row ⇒ the partial unique index never fires there, and a CLOSED marker would be **invisible** to the ACTIVE-scoped probes ⇒ the re-pin would break its own target test ⇒ the canonical set is **six**: `test_instance_auto_join.py:259/:319/:321/:385` + `test_room_repository.py:1238/:1244`. |
| **R-XR-34** | **NEW (D5).** The prompt-set doctrine drift: only **some** of the four surfaces are edited ⇒ the fleet is taught two contradictory doctrines, and the load-bearing one (`workflow.md:381`) is the easiest to miss. | high | Phase 5's **G5.9** asserts the fleet-wide doctrine in **all four** surfaces and **zero** occurrences of the per-tree doctrine, plus the seal map and the **217**-row manifest; **AC5.15**. The footprint (§2.3) names all four so the containment gate sees them. |
| **R-XR-35** | **NEW (A-14.8).** The legacy room's **roster stays as it was** after the retire ⇒ a member reading the retired room by id sees the pre-cutover roster, not the global room's. | low | Disclosed (AMD-XR-21); the live views are filtered (D6) and the legacy room's history is intentionally preserved (Q-XR-5). |
| **R-XR-36** | **NEW (D11 — the A-2 hazard is OBSERVED on live).** Live prod holds **4** conflicting ACTIVE `ari_room` rows and **no** `system_kind` index (E6/E7). An **unguarded** creation would **fail** on the next live boot — and a failure inside the shared PG statement list would abort the boot **and roll back every other lane's ensure statement** (`manager.py:1140`, `:1150-1152`). | **high** (if D2's guarded path is not the shipped mechanism) | **CONTAINED by D2 + D11**: the `.sql` is **RECORD-ONLY** (`MANUAL: TRUE`), the PG shared-list statement is **WITHDRAWN**, and the guarded creation runs in its **own** transaction with a SAVEPOINT ⇒ the boot survives and emits the loud warning (**proof P-17**). The residual is **R-XR-37**. |
| **R-XR-37** | **NEW (D11).** **The DB-level uniqueness invariant is ABSENT on live from the promote until the first successful reconcile.** The window opens at the promote (the guarded creation fails with N conflicts), and it closes only when a reconcile has retired **all N** legacy ACTIVE rows and the re-attempt at the end of that reconcile succeeds. The code-level invariant (scope-keyed lookup + the global lock) holds from the first boot ⇒ the *behaviour* is fail-closed throughout; only the *DB-level* backstop is absent. | medium | **Operator-visible** by design: the boot emits `conflicting_active_system_kind_rows=N reconcile required` (the literal is the operator's signal). **Disclosed** in the risks, in AC1.14 and in the release notes; the window is closed by the first successful reconcile (Phase 3's re-attempt) or, if the operator prefers, by a **pre-promote reconcile** (**Q-XR-13**). |
| **R-XR-38** | **NEW (D11).** **The reconcile's N is a moving target.** The old per-tree materializer keeps producing one legacy room per Ari-bearing tree (E8: 1 → 3 → 4 in ~2 hours). A reconcile shaped for a **fixed** N (or for a snapshot captured before the promote) would retire too few rows ⇒ the global room's create still fails on the remaining conflicts ⇒ the index never lands ⇒ the design silently never converges. | **high** | **N-GENERAL** (D11): the enumeration is **at reconcile time**, every run re-enumerates, **ALL** legacy ACTIVE rows are retired under the **ONE** global lock, and the reconcile is **re-runnable** (gates **G3.11** / **G3.12**, criteria **AC3.18** / **AC3.19**). After the code cut no new legacy rows appear. |
| **R-XR-39** | **NEW (D11).** **A fault BETWEEN two rooms** (carrying room 2 of 3) could lose room 1's and room 3's already-carried members, or leave the disclosure claiming less than happened. | medium | **Per-member fault isolation** (D-XR-18) + the **idempotent already-carried skip** + the **ANY-state** legacy enumeration ⇒ the re-run re-sees every retired room and skips what is already carried (**AC3.19**). The disclosure lists are **per-room entries with `member_count`** ⇒ a partial run is readable, not a bare count. |
| **R-XR-40** | **NEW (D13).** **The doctrine fix is not instantaneous at the promote.** The prompt resolution happens **per instance load** (spawn / restore / reconstruction), **not per turn** ⇒ the fleet's **already-running** Ari instances keep the old per-tree doctrine until they reload. An operator reading the release notes as "the fleet is fixed now" would be wrong. | low | **DISCLOSED** as a **loader-instantiation caveat** in the release notes (**AC5.18**) — a disclosure, **not** a blocker (no human row-retirement is required; Q-XR-9 is RESOLVED). |
| **R-XR-41** | **NEW (R-W12 / D17).** The **GC immunity** of the global room ⇒ **unbounded global-room history** (deferred as an Emperor item, **Q-XR-14**): the skip keeps the room alive forever, so its message log and member roster grow without bound; a retention bound is out of scope for this lane and must be decided by the Emperor. | low | The skip is an **immunity**, not a retention policy; the deferred decision is recorded as **Q-XR-14** and the live-view / message-count surfaces already expose the growth. |
| **R-XR-42** | **NEW (W10).** The sentinel-duplicate / **LRU-eviction** window: a duplicate sentinel row or an eviction of the room lock from the LRU could re-open a second global room or lose the per-room lock mid-reconcile. | medium | The canonical winner rule (earliest `created_at`, then lowest `room_id`) + the non-canonical duplicate retirement + the LRU-eviction residual is asserted by the W10 proof; the global lock serializes creation. |
| **R-XR-43** | **NEW (R-W11 / D16).** The **Ari-only decider** constraint: a non-Ari tree root can **never** decide ⇒ its proposals go **undecided** (fail-closed — no notice-only path). ⚠️ **REVISION 5 (N4) — the rule is TRANSITIVE:** a proposal about an Ari **CHILD of a NON-Ari root** is **permanently undecidable**. ⚠️ **REVISION 10 (R10-2) — the TRUE GUARANTEE, restated:** the decider is **the root of the target's tree**, and the resolver does **NOT** re-check the target's membership state or `agent_id` (the roster read is `active_only=False` — the plan's own **G2.12**). The **Ari-only** property is therefore enforced by the **CALLER-side membership gate** (the decider must be an ACTIVE member of the Ari-only global room ⇒ a non-Ari root can never satisfy it), **not** by an `agent_id` check inside the resolver. The transitivity still holds on that reading (a non-Ari root can never be an active member) ⇒ nobody may decide, and there is **no** notice-only path. ⚠️ **The residual** — a non-Ari target whose own tree root **is** an Ari — is **R-XR-46**. | medium | The fail-closed proof `test_non_ari_tree_root_refused_not_a_member` (no state change) plus the four edge-case fail-closed proofs (Phase 5's T5.1 §3.1d-bis: missing member name · LEFT-and-renamed member · non-root child target · non-Ari target); the Ari-only decider — and its transitivity — is the intended posture, **disclosed** rather than fixed, escalated only if the Emperor wants otherwise. |
| **R-XR-44** | **NEW (W4 / carve-out factoring).** The carve-out is now factored into the single helper `is_global_system_room` ⇒ an **equivalence risk** if the helper and the SQL spelling drift (a kind-only predicate would be fail-open). | medium | **G1.9** asserts the SQL-side spelling agrees with the helper; the helper's three conjuncts are quoted in the ledger's XR-C-08 equivalence note; ≥5 Python call sites all call the ONE helper (no re-spelled predicate). |
| **R-XR-45** | **NEW (R10-2 — DISCLOSED residual of the true guarantee).** The resolver does **NOT** re-check the target's membership state ⇒ a **LEFT** child target's still-ACTIVE tree root **can** decide a proposal about that former member. The refusal in the E2 proof is a property of the **FIXTURE** (the target is a tree ROOT that LEFT ⇒ the authority IS the LEFT instance ⇒ the caller-side membership gate refuses it), **not** of the resolver. | medium | **DISCLOSED, not fixed** (leader ruling: DISCLOSE — a dedicated security leg is ruling in parallel and may overrule). The decider remains the target's **own** tree root ⇒ **no cross-tree escalation**; the E2 proof stays green (it asserts the refusal in its constructed form). Cross-referenced from `phase5-plan.md` §3.1d-bis (E2) and the ledger's §4.3b (E2′). |
| **R-XR-46** | **NEW (R10-2 — DISCLOSED residual of the true guarantee).** The resolver does **NOT** re-check the target's `agent_id` ⇒ a **non-Ari** target whose own tree root **is** an Ari lets that Ari root decide. ⚠️ **REVISION 12 (R12-2 — the code review) — the CONSTRUCTIBILITY CLAIM IS CORRECTED:** the residual is **NOT** reachable through legacy per-tree rooms — a legacy room is **not** global/sentinel, therefore it **never enters the D4 branch**, and it **keeps owner-equality** ⇒ the residual is reachable **ONLY via a seeded out-of-contract roster insert** (a non-Ari member row planted in the global room's roster). The refusal in the E4 proof is a property of the **FIXTURE** (the target's own tree root is a **non-Ari** root ⇒ the caller-side membership gate refuses it), **not** of the resolver. ⚠️ **The disclosure's CONDITION:** it holds **while global-room membership stays Ari-only** — enforced by the **caller-side membership gate**, **not** by the resolver. | medium | **DISCLOSED, not fixed** (leader ruling: DISCLOSE — a dedicated security leg is ruling in parallel and may overrule). The decider remains the target's **own** tree root ⇒ **no cross-tree escalation**; the E4 proof stays green (it asserts the refusal in its constructed form). Cross-referenced from `phase5-plan.md` §3.1d-bis (E4) and the ledger's §4.3b (E4′). |

---

## 8. Success criteria (each checkable by the tester)

1. **One room.** After the reconcile, the database holds **exactly one** ACTIVE row with `system_kind='ari_room'`, and its `tree_root_id` and `owner_instance_id` are both `"00000000-0000-0000-0000-000000000000"`. *(Checkable: a `SELECT` on `chatrooms`; the Phase-5 live smoke, **G5.6**.)*
2. **The index exists on BOTH drivers — or the boot says so loudly.** *(Revised by D2.)* The **guarded creation** succeeds **OR** emits the structured warning carrying the conflicting-row count **and** the literal `reconcile required`; **the boot never aborts**. The `.sql` is record-only and the model mirror carries the per-dialect partial predicate. *(Checkable: **G1.6**/**G1.7**; **proof P-17** — a database seeded with ≥2 active `ari_room` rows boots, warns, and does not raise.)*
3. **Boot survives ≥2 active `ari_room` rows.** The daemon boots, the warning fires with the count, the reconcile retires the duplicates, and the re-attempt creates the index. *(Checkable: **P-17** + **AC3.17**.)*
4. **The carve-out is exactly the plan's block** — the **sentinel-keyed** one. `membership.py`'s conjunct-3 region is character-for-character the plan's block, and the `elif` refusal text is **byte-identical** to the base text. *(Checkable: `diff` of the extracted region against the base commit; the AST assertion in proof #6.)*
5. **`_room_readable` is byte-identical to base**, and the two callers carry the **sentinel-scoped** branch. *(Checkable: `git diff <base> -- daemon/repositories/room/repository.py` shows no change inside `_room_readable`; the AST source comparison.)*
6. **The named proofs pass.** The plan's **ten** tests, the review's **P-11…P-20**, the **D4** trio and the **D7** duo exist, are named exactly as specified, and pass. *(Checkable: the test ids in the pytest output; **G5.1**, **G5.7**, **G5.8a** and **G5.8b**.)*
7. **Only the target's tree root can decide a system-room proposal** — and **the sentinel path is unreachable** (no `Instance` row ⇒ `get_tree_root_id` ⇒ `None` ⇒ fail-closed). A **normal** room's owner-equality gate is byte-identical to the base. *(Checkable: D4-a / D4-b / D4-c; **G2.12**, **G5.8a** and **G5.8b**.)*
8. **The operator lane is DISCLOSED and PINED, not filtered.** The anchor-less `GET /api/rooms` shows the sentinel room **with its roster** and stays visible; the messages route answers 200 without `instance_id` and 404 for a non-member `instance_id`; the printed enumeration carries the operator-lane row verbatim. *(Checkable: **P-11**, **P-12**, **D7-a**, **D7-b**.)*
9. **The five unchanged hook sites are unchanged.** `git diff <base>` touches **zero** lines in `daemon/manager.py:12300-12308`, `daemon/routers/mappings.py:126-131`, `daemon/sources/adapters/slack/thread_manager.py:230-235`, `daemon/tools/instance.py:3927-3941` and `:4361-4368`. *(Checkable: the diff; **G2.8**.)*
10. **The reconcile is idempotent and disclosed.** Running the reconcile twice: the second run mutates nothing; the disclosure dict carries the four original list names **plus** the four extensions; the skip reasons are **distinct**; the disclosure is **persisted** and a later no-op run does **not** erase it. *(Checkable: Phase 3's **G3.9** + **AC3.13**/**AC3.14**.)*
11. **The legacy room is retired, not orphaned.** The pre-existing room `f144b475-5c7b-4cd8-bdd8-05e851801a8a` (live evidence E1) ends `state='closed'` with `closed_at` set, its member row intact, and it appears in the disclosure's `rooms_retired`. *(Checkable: a `SELECT` + the disclosure.)*
12. **The joined-room block renders ONE block per carried member.** A carried member renders the global room's block and **never** the retired legacy room's (stale roster, doubled unread count) — while the legacy membership row stays ACTIVE and the history readable. *(Checkable: Phase 3's **G3.10** + **AC3.15**.)*
13. **`room_id` is optional and the default never grants.** The three input classes accept an omitted `room_id`; a non-Ari caller with an omitted `room_id` receives `"default-room-not-available"`; an Ari with an omitted `room_id` and only a **legacy** per-tree room present is refused (the scope-keyed lookup); a non-member Ari with an omitted `room_id` is refused by the **existing** membership gate (not by the resolver). *(Checkable: the Phase-4 tests, **AC4.3**/**AC4.6**/**AC4.12**.)*
14. **The explicit path is unchanged.** An explicit `room_id` produces byte-identical behaviour to the base for all three verbs. *(Checkable: the "explicit path unchanged" test + the base-side differential.)*
15. **The joined-room block carries the id** and still fits `ROOM_BLOCK_MAX_CHARS = 4000`. *(Checkable: the block-content test + the budget test.)*
16. **Roots join by short id with `role='child'`, and the false `'owner'` name is impossible.** *(Checkable: the re-pinned auto-join test asserting exactly one membership row, the 8-hex name, and `role == 'child'`; **G4.7**.)*
17. **The tool surface did not grow.** `len(KNOWN_TOOL_NAMES) == 272` still passes with **zero** modification to `tests/unit/tools/test_pok_gate_tool_unit.py:1009`. *(Checkable: the pin, unmodified.)*
18. **The prompt set is consistent.** All **four** surfaces carry the fleet-wide doctrine and **none** carries the per-tree doctrine; the seal map is re-pinned for every changed artifact; `agents/.prompt-artifacts.sha256` is regenerated in the same commit and is still exactly **217** rows; the duty block at `agents/ari/rule.md:333-337` is byte-unchanged. *(Checkable: Phase 5's **G5.9** + **AC5.15**.)*
19. **The footprint matches.** The release diff touches only the paths in §2.3. *(Checkable: the containment report; **G5.5**.)*
20. **The prior lane's green tests are still green, unmodified:** `test_room_membership.py` (`:167/:173/:181/:300/:328`), `test_spawn_room_join.py` (`:430/:441/:501/:163-171`), `test_room_delivery.py` (`:81` and the rest), `test_room_gc_repository.py` (`:52`), `test_instance_auto_join.py` (`:91/:96/:103/:113/:195/:506` — ⚠️ **`:243` is NOT claimed**: it is re-scoped to the GLOBAL room by **Phase 3**; **`:280`** is superseded at **Phase 2** and **`:306`** is adapted at **Phase 1** ⇒ none of the three is green-unmodified. **`:506`** stays green only **COINCIDENTALLY** (the cap now fires against the GLOBAL room) ⇒ it is not an "unchanged semantics" claim), `test_pok_gate_tool_unit.py` (`:1009`). *(Checkable: the green-side report with the listed node ids; **AC5.10**.)*
21. **The ledger↔body agreement holds.** Every string in `component-checklist.md` is byte-identical to the body block it gates on. *(Checkable: the §14 self-check command.)*
22. **No base-red chase.** The base-red set (§9) is unchanged by the lane: the base-side and head-side verdicts differ **only** by the lane's own reds.
23. **The boot survives the live hazard, loudly.** On the first live boot of the code cut, live holds **≥2** conflicting ACTIVE `ari_room` rows ⇒ the guarded creation **fails and is contained** (no exception escapes), the boot **survives**, and the warning carries **the count** plus the literal `reconcile required`. *(Checkable: **proof P-17**; Phase 1's **G1.6** + **G1.10**; **AC1.13** + **AC1.14**.)*
24. **The index does not exist until the first successful reconcile — and the plan says so.** The release notes and the phase report state, verbatim, that **the index is absent on live from the promote until the first successful reconcile**; the live `pg_indexes` read shows **0** before the reconcile and **1** after it. *(Checkable: Phase 1's **G1.10**'s read of `pg_indexes`; Phase 5's **G5.6**.)*
25. **The reconcile demonstrably handles N > 1 legacy rooms.** A fixture with **three** legacy rooms (three distinct tree roots) ⇒ **all three** are retired before the global room is ensured, the live members of **all three** are carried, and the reconcile survives a fault **between** rooms without losing the already-carried members. *(Checkable: Phase 3's **G3.11**; **AC3.18** + **AC3.19**; the phase's own tests.)*
26. **The disclosure lists are lists.** `rooms_retired` (and `rooms_already_closed`) hold **one entry per room** — `{room_id, tree_root_id, member_count}` — never a bare count; the carried/skipped/left lists hold one entry per member. *(Checkable: Phase 3's **G3.12**; **AC3.2** + **AC3.13**.)*
27. **The seal map and the 217-row manifest are consistent.** Exactly **two** seal-map rows are re-pinned (`agents/ari/workflow.md`, `agents/ari/rule.md`), `agents/ari/tools_note.md` has **no** seal row, the manifest is regenerated by `scripts/protection/generate_prompt_artifact_baseline.py` and is still exactly **217** rows, `--check --tree .` exits 0, the pinpoint loop shows **manifest == seal == sha256sum** for every changed artifact, and the historic base partition (`SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES`) is **untouched**. *(Checkable: Phase 5's **G5.9** + **G5.9c**; **AC5.15** + **AC5.19**.)*
28. **The prompt edits are effective at the next Ari instance load.** The release notes carry the **replaced** item (*"effective at next Ari instance load; the pending `ari/workflow` v8 row is unrelated and remains unserved"*), the **withdrawn** wording appears nowhere, and the **loader-instantiation caveat** (already-running Ari instances keep the old doctrine until they reload) is stated. *(Checkable: Phase 5's **G5.9** + **AC5.16** + **AC5.18**; the live read recorded in `decisions.md` §0.2 **E9**.)*
29. **No surface carries the per-tree doctrine.** All **SEVENTEEN** per-tree lines of `docs/guidelines/guideline-ari-room.md` carry their replacement, and the flattened zero-doctrine gate prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`. *(Checkable: Phase 5's **G5.9b**; **AC5.15** + **AC5.19**.)*
30. **The reconcile reaches steady state.** A second reconcile run persists nothing and re-fires no DDL (the `no_op` definition: nothing retired AND nothing carried AND no carry failures this run); the reconcile is N-GENERAL and survives a fault between rooms without losing already-carried members. *(Checkable: Phase 3's **G3.11** / **G3.12**; **AC3.18** + **AC3.19**.)*
31. **The four notice sites route to the target member's tree root.** `daemon/services/room_delivery.py` carries **four** notice sites (`:498-503`, `:733-741`, `:909`, `:1435-1442`) all routing through `_notice_target_instance_id(room, member["instance_id"])`; G3.10's resolver count is **≥5**; the tagged-terminal notice reaches its target. *(Checkable: **G3.10**; **C2**.)*
32. **The foreign-root decider is refused.** A root of a **DIFFERENT tree** (an active member) is refused `TOKEN_NOT_OWNER` for a proposal about another tree's member; the sentinel cannot decide; a non-Ari tree root is refused `not-a-member` with **no state change** (no notice-only path). *(Checkable: **G2.12**; **D4-a** / **D4-b**; **R-W11**.)*
33. **The tagged-terminal notice reaches its target.** The terminal-member notice is routed to the target member's own tree root, not the sentinel owner. *(Checkable: **G3.10**; **XR-C-47**.)*
34. **The GC immunity proof.** The global room survives P-idle with **zero** live members (the skip at `room_gc.py:377-383`); a **normal** idle room is still purged. *(Checkable: **G5.11**; **R-W12**.)*
35. **P-17 asserts the connection stays usable after a caught failure.** The SQLite fixture builds `chatrooms` **without** the mirror index; a caught `DBAPIError` leaves the connection usable (the pysqlite `isolation_level`/SAVEPOINT caveat is respected). *(Checkable: **P-17**; **S9**.)*
36. **The carve-out equivalence holds.** The carve-out is byte-equivalent to the reviewer-verified form (the helper IS the three conjuncts); G1.9 asserts the SQL spelling agrees; the helper is used at **≥5** Python call sites with **zero** re-spelled predicates. *(Checkable: **G1.9**; **XR-C-08** equivalence note; **W4**.)*

---

## 9. Base-red baseline (discipline — the tester must distinguish base-red from lane-red)

**The rule (dual-side verdict):** a **lane-red** is a red that appears on the HEAD side but not on the BASE side of the dual-side verdict. The prior lane's §9 candidates are **carried as candidates, NOT asserted** — this lane's base is `0f63e145d` (v0.32.15), a later base than the prior lane's, so some of the prior reds may have been fixed by the prior lane's own release. The tester MUST re-derive the base-red set at THIS base and record it before judging the head side.

**Candidates carried from the prior lane's §9 (re-verify, do not assume):**

1. **4 non-ari seal rows already stale at base** — `daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`.
2. **The Sonic A9 changed-agents fence already red at base** (45 residual paths vs `3f45cd6dd`).
3. **`docs/guidelines/README.md` misses `guideline-wedge-notice-kill-switch.md`**.
4. **The canary duty-block red is documented in-code** (`tests/unit/test_anomaly_report_duty_prompts.py:100-102`).

**Derivation command (the tester runs this at the base commit, then at the head):**

```bash
# BASE side (run in a clean worktree at 0f63e145d)
cd /home/nea/ensemble-src-wt-xtree-ari-room
git stash list >/dev/null 2>&1
python3 -m pytest tests/unit/repositories tests/unit/services/test_joined_room_context.py \
  tests/unit/services/test_room_delivery.py tests/unit/tools/test_instance_auto_join.py \
  tests/unit/tools/test_spawn_room_join.py tests/unit/tools/test_pok_gate_tool_unit.py \
  -q 2>&1 | tee /tmp/base-side.txt
# HEAD side: same command
diff <(grep -E '^(FAILED|ERROR)' /tmp/base-side.txt | sort) <(grep -E '^(FAILED|ERROR)' /tmp/head-side.txt | sort)
# EMPTY diff = no lane-red. Any line only on the HEAD side = a lane-red and MUST be fixed.
```

Do NOT chase the base-reds. This lane's own greens are listed in §8.

⚠️ **REVISION 5 (R1) — the ledger's scratch-tree results for the `git`-dependent gates are VACUOUS, not PASSES.** The ledger's §9 re-execution record ran the gates against a scratch tree built from `git archive 0f63e145d` — that tree has **no `.git`**, so every `git diff`/`git show` against the base returns empty. That makes **G2.2, G2.3, G2.8, G5.5** (and **G5.9c's commands 7 and 8**) **vacuous** there: an empty leak list proves **nothing** about the footprint (it is empty because the diff was empty, not because the footprint is clean). They are recorded as **operator-run** (ledger §8.4), never as passes, and the implementer MUST re-run them **from the worktree**, where the diff is real. **G5.5 additionally carried a MISSPELLED declared path** (revision 5, R1 — the migration filename lacked its `uq_` segment) ⇒ on a correct implementation the leak list would have printed a **FALSE LEAK**. Both defects are corrected in revision 5.

---

## 10. Plan-set integrity gate — `G0.1 — plan-set id census + fusion check` (program-wide)

**Scope:** the whole `.agents/shared/planning/cross-tree-ari-room/` set (this overview + `phase1-plan.md`..`phase5-plan.md` + `decisions.md` + `component-checklist.md` + the inherited `technical-analysis.md`). Owner: the tester at the plan-set review gate; re-run after any file lands or changes.

**Five checks, each with its unit stated:**

1. **Defining-id uniqueness** (unit = defining id). An id's DEFINING site is the table row **or the heading** that mints it — **the task ids are minted as HEADINGS** (`### T3.4b …`), the gate/AC/program-risk/ledger ids as table rows. Namespaces: `G<phase>.<n>` (gates; `G0.1` is this program gate, minted in §10's heading text), `T<phase>.<n>` (tasks — **47** ids, headings), `R<phase>.<n>` (phase risks — **NO phase-level risk id exists today**: the namespace is **declared and EMPTY**, both regex branches are inert; it is kept for the future), `R-XR-<n>` (program risks — minted ONLY in this overview §7), `D-XR-<n>` (decisions — minted ONLY in `decisions.md` §1.1), `Q-XR-<n>` (open questions — minted ONLY in `decisions.md` §6), `AMD-XR-<n>` (amendments — minted ONLY in `decisions.md` §7), `XR-C-<nn>` (component-checklist rows — minted ONLY in `component-checklist.md`), `AC<phase>.<n>` (acceptance criteria — minted in the phase files). A D-XR row is a DEFINITION iff it is a §1.1 decision-table row in `decisions.md`; a phase-plan row whose first cell is a D-XR id is a KEYED CITATION — allowed and exempt from the definition check — PROVIDED another cell carries a task/gate reference (`T<phase>.<n>`, `G<phase>.<n>`, "implements", or "cites") and the row does NOT restate the decision text. No G/T/R id may be defined in two files; citations are not definitions. **Current-tree counts (harvested by check 1b, not asserted):** task ids (headings) T1 **11** · T2 **12** · T3 **9** · T4 **7** · T5 **8** = **47**; gate ids (rows) G1 **10** · G2 **12** · G3 **12** · G4 **9** · G5 **14** = **57**; acceptance criteria (rows) AC1 **14** · AC2 **13** · AC3 **23** · AC4 **12** · AC5 **19** = **81**; program risks (rows) R-XR **46**; phase risks **0**; ledger rows (rows) XR-C **98** ⇒ **329** harvested defining ids, **0 duplicates** (plus `G0.1`, minted in §10's heading text and outside the row/heading harvest).
2. **Cross-file reference resolution** (unit = reference). Every `D-XR-<n>`, `Q-XR-<n>` and `AMD-XR-<n>` cited anywhere resolves to a defining row in `decisions.md`; every `G/T/R<phase>.<n>` cross-reference resolves to a defining row in its phase file; every `R-XR-<n>` "parent" column value resolves to a defined `R-XR-<n>` (or is `—`); every `XR-C-<nn>` resolves to a row in `component-checklist.md`.
3. **Fusion check** (unit = table row). Every table row carries ONE fact: each row's pipe-delimited cell count equals its header's cell count (no fused name+count cell, no merged columns).
4. **Counts-with-units** (unit = stated per count). Every count in prose/tables names its unit (rows in table N vs occurrences O vs files F vs paths P vs members M vs proofs Q). **MANUAL REVIEW AID, not a mechanised gate** — the accompanying grep is dominated by section numbers and a human reads its output.
5. **Ledger ↔ body agreement** (unit = ledger row). Every `XR-C-<nn>` row's quoted string is byte-identical to the body block it gates on. (This is §14's gate; it is also a plan-set integrity check because a drifted ledger is a broken gate.)

**Evidence commands the tester runs (from the planning dir):**

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
# 1a) Occurrence census per id family (unit = occurrences) — state it with the total
grep -rhoE '\b(G[0-5]\.[0-9]+[a-z]?|T[1-5]\.[0-9]+[a-z]?|R[1-5]\.[0-9]+[a-z]?|D-XR-[0-9]+|Q-XR-[0-9]+|AMD-XR-[0-9]+|R-XR-[0-9]+|XR-C-[0-9]+|AC[1-5]\.[0-9]+[a-z]?)\b' *.md | wc -l
grep -rhoE '\b(G[0-5]\.[0-9]+[a-z]?|T[1-5]\.[0-9]+[a-z]?|R[1-5]\.[0-9]+[a-z]?|D-XR-[0-9]+|Q-XR-[0-9]+|AMD-XR-[0-9]+|R-XR-[0-9]+|XR-C-[0-9]+|AC[1-5]\.[0-9]+[a-z]?)\b' *.md | sort | uniq -c | sort -k2
# 1b) Defining-id uniqueness (unit = defining id). EMPTY = pass.
# DEFINITION SITE = (a) a row whose FIRST cell carries the BOLD id in the file that OWNS the
#   namespace, OR (b) a HEADING that mints it — the TASK ids are `### T<ph>.<n> …` HEADINGS.
#   G/T/R<ph>.<n> + AC<ph>.<n> rows -> phase<ph>-plan.md   T<ph>.<n> headings -> phase<ph>-plan.md
#   R-XR-<n> rows -> plan-overview.md   XR-C-<nn> rows -> component-checklist.md (§1 index only)
# A plain (non-bold) first cell is a CITATION row (e.g. the ledger's per-gate verification blocks) => NOT a definition => excluded.
# REVISION 8c (A1): the heading branch is ADDED — the old harvest read 0 of the 47 TASK ids and
#   could not detect a duplicate task id. Expected: 329 definitions, 0 duplicates.
# REVISION 9b: the LETTER-SUFFIXED ids are now harvested too. The old pattern anchored on
#   "\\.[0-9]+$" and was therefore BLIND to the sub-gates G5.8a / G5.8b / G5.9b / G5.9c
#   (and to any letter-suffixed task or AC id). Those four G5 sub-gates are the whole gap:
#   the gate census read 53 where the true count is 57 (the same 57 the §8.1 census prints).
#   Fixed to "\\.[0-9]+[a-z]?$" on the G, T, R and AC branches.
{ for ph in 1 2 3 4 5; do
    awk -F'|' -v P="$ph" '
      /^\|/ { id=$2; gsub(/^ +| +$/,"",id); gsub(/^\*\*|\*\*$/,"",id); if (id ~ ("^G" P "\\.[0-9]+[a-z]?$") || id ~ ("^T" P "\\.[0-9]+[a-z]?$") || id ~ ("^R" P "\\.[0-9]+[a-z]?$") || id ~ ("^AC" P "\\.[0-9]+[a-z]?$")) print id"  phase" P "-plan.md  L" FNR }
      /^#+ *T[1-5]\.[0-9]+[a-z]?/ { id=$0; sub(/^#+ */,"",id); sub(/[^0-9A-Za-z.].*$/,"",id); if (id ~ ("^T" P "\\.")) print id"  phase" P "-plan.md  L" FNR }
    ' "phase$ph-plan.md"
  done
  awk -F'|' '/^\|/ {id=$2; gsub(/^ +| +$/,"",id); gsub(/^\*\*|\*\*$/,"",id); if (id ~ /^R-XR-[0-9]+$/) print id"  plan-overview.md  L" NR}' plan-overview.md
  awk -F'|' '/^\|/ {id=$2; gsub(/^ +| +$/,"",id); gsub(/^\*\*|\*\*$/,"",id); if (id ~ /^XR-C-[0-9]+$/) print id"  component-checklist.md  L" NR}' component-checklist.md
} | sort | awk '{print $1}' | uniq -d   # EMPTY = unique
#     D-XR / Q-XR / AMD-XR definition-shaped rows (bold-tolerant). THE TRUTH (revision 8c, A3):
#       the ONLY DEFINITION site is decisions.md (89 rows: §1.1/§6/§7); the other two families are
#       EXEMPT: the plan-overview.md §3 NAVIGATION MIRROR (19 rows) and component-checklist.md's
#       VERBATIM QUOTES of body rows (4 rows). The adjacent keyed-citation command MUST agree.
for f in *.md; do awk -F'|' '/^\| *\**D-XR-[0-9]+\** *\||^\| *\**Q-XR-[0-9]+\** *\||^\| *\**AMD-XR-[0-9]+\** *\|/ {n=split($0,a,"|"); if (n >= 6) print FILENAME": "substr($0,1,60)}' "$f"; done | sort | uniq -c   # expect: 89 decisions.md + 19 plan-overview.md (§3 mirror) + 4 component-checklist.md (quotes)
#       (revision 12: 88 -> 89 — AMD-XR-64 was appended to decisions.md §7)
#       (revision 12a: 89 -> 90 — AMD-XR-65 is appended to decisions.md §7)
#       (revision 12b: 90 -> 91 — AMD-XR-67 is appended to decisions.md §7)
#     KEYED-CITATION check (revision 8c, A2) — BOLD-TOLERANT and MIRROR-AWARE.
#       Rule: a D-XR/Q-XR-leading row outside decisions.md is a KEYED CITATION and must carry a
#       task/gate ref (T<ph>.<n> | G<ph>.<n> | "implements" | "cites").
#       EXEMPTION: plan-overview.md §3's NAVIGATION MIRROR (19 rows) — a navigation aid that cites
#       decisions.md §1.1, not a restatement of the decision text. This is the SAME exemption the
#       adjacent definition-file-set command states, so the two commands agree.
#       POSITIVE CONTROL: the matched-row count is printed and MUST be non-zero; an all-zero result
#       (the old non-bold pattern's silent failure) prints CONTROL FAILED and exits non-zero.
awk -F'|' '
  FNR==1 { sect="" }
  /^## / { sect=$0 }
  /^\| *\**D-XR-[0-9]+\** *\||^\| *\**Q-XR-[0-9]+\** *\|/ {
    if (split($0,a,"|") < 6) next
    matched++
    if (FILENAME=="plan-overview.md" && sect ~ /^## 3\. The design answers/) { mirror++; next }
    if ($0 ~ /(T[1-5]\.[0-9]+|G[1-5]\.[0-9]+|[Ii]mplements|[Cc]ites)/) { keyed++; next }
    print FILENAME": KEYED CITATION LACKING TASK/GATE REF -> "substr($0,1,80); viol++
  }
  END {
    printf("KEYED-CITATION ROWS MATCHED: %d (§3 navigation mirror: %d, keyed citations carrying a ref: %d)\n", matched, mirror, keyed)
    if (matched == 0) { print "POSITIVE CONTROL FAILED: the pattern matched ZERO rows — the check is vacuous"; viol++ }
    if (viol) exit 1
  }
' phase*-plan.md plan-overview.md
# EMPTY of violation lines = all keyed citations carry a ref; the CONTROL line must be non-zero.
# 2) Cross-file reference resolution
grep -rhoE '\bD-XR-[0-9]+\b' plan-overview.md phase*-plan.md component-checklist.md 2>/dev/null | sort -u > /tmp/dxr_cited.txt
grep -rhoE '\bD-XR-[0-9]+\b' decisions.md | sort -u > /tmp/dxr_def.txt
comm -13 /tmp/dxr_def.txt /tmp/dxr_cited.txt   # EMPTY = all D-XR resolve
grep -rhoE '\bQ-XR-[0-9]+\b' plan-overview.md phase*-plan.md component-checklist.md 2>/dev/null | sort -u > /tmp/qxr_cited.txt
grep -rhoE '\bQ-XR-[0-9]+\b' decisions.md | sort -u > /tmp/qxr_def.txt
comm -13 /tmp/qxr_def.txt /tmp/qxr_cited.txt   # EMPTY = all Q-XR resolve
grep -rhoE '\bAMD-XR-[0-9]+\b' plan-overview.md phase*-plan.md component-checklist.md 2>/dev/null | sort -u > /tmp/axr_cited.txt
grep -rhoE '\bAMD-XR-[0-9]+\b' decisions.md | sort -u > /tmp/axr_def.txt
comm -13 /tmp/axr_def.txt /tmp/axr_cited.txt   # EMPTY = all AMD-XR resolve
grep -rhoE '\bR-XR-[0-9]+\b' phase*-plan.md 2>/dev/null | sort -u > /tmp/rxr_cited.txt
grep -rhoE '\bR-XR-[0-9]+\b' plan-overview.md | sort -u > /tmp/rxr_def.txt
comm -13 /tmp/rxr_def.txt /tmp/rxr_cited.txt   # EMPTY = all R-XR resolve
grep -rhoE '\bXR-C-[0-9]+\b' phase*-plan.md plan-overview.md 2>/dev/null | sort -u > /tmp/xrc_cited.txt
grep -rhoE '\bXR-C-[0-9]+\b' component-checklist.md | sort -u > /tmp/xrc_def.txt
comm -13 /tmp/xrc_def.txt /tmp/xrc_cited.txt   # EMPTY = all XR-C resolve
# N.x resolution: every G/T/R<phase>.<n> reference resolves to its own phase file
for ph in 1 2 3 4 5; do
  for id in $(grep -rhoE "G$ph\.[0-9]+[a-z]?|T$ph\.[0-9]+[a-z]?|R$ph\.[0-9]+[a-z]?" *.md | sort -u); do
    # A sub-id (trailing letter, e.g. G5.8a, T2.1a) resolves to its parent
    # primary id when it has no own defining row (sub-steps are not minted
    # as gates/tasks; only sub-gates like G5.8a are).
    parent="${id%[a-z]}"
    if grep -qE "^(\| *$id([[:space:]]*\||-)|#+ *$id\b|\*\*$id\b)" "phase$ph-plan.md"; then
      :
    elif [ "$parent" != "$id" ] && grep -qE "^(\| *$parent([[:space:]]*\||-)|#+ *$parent\b|\*\*$parent\b)" "phase$ph-plan.md"; then
      :
    else
      echo "UNRESOLVED: $id (no defining site in phase$ph-plan.md)"
    fi
  done
done   # EMPTY = all G/T/R refs resolve
# 3) Fusion check (unit = row) — BOTH shapes (revision 8c, B4):
#    (a) a |-initial row whose cell count differs from the previous row in its contiguous block;
#    (b) a BULLET that swallowed a table row — pipes OUTSIDE backtick-quoted shell spans. The
#        revision-8c Q-XR-14 duplicate was shape (b) and escaped the old check; stripping backtick
#        spans keeps the ledger's legitimate shell pipelines (XR-C-28) clean.
for f in plan-overview.md phase*-plan.md decisions.md component-checklist.md; do
  awk -F'|' '
    /^\|/ { l=$0; gsub(/\\\|/, "~", l); n=split(l, _, "|"); if (prev && n != prev) print FILENAME" line "FNR" cells="n" prev="prev" FUSION SUSPECT: "substr($0,1,60); prev=n; next }
    /^[-*+] / { l=$0; gsub(/`[^`]*`/, "", l); np=gsub(/\|/, "|", l); if (np >= 2) print FILENAME" line "FNR" BULLET-CARRYING-TABLE-CELLS (pipes outside code spans="np") FUSION SUSPECT: "substr($0,1,60); prev=0; next }
    { prev=0 }
  ' "$f"
done   # EMPTY = no fused rows
# 4) Counts-with-units — MANUAL REVIEW AID ONLY, NOT A MECHANISED CHECK: the grep is dominated by section numbers (every "§N" is a hit); a human must read the flagged lines.
grep -nE '\b[0-9]+\b' plan-overview.md phase*-plan.md | grep -viE 'unit|occurrence|row|name|file|column|token|site|path|sha|line|node|byte|char|entry|minute|second|hour|day|hex|character|tag|gate|task|risk|decision|test|migration|version|slot|branch|commit|message|room|member|proof|phase|index' | head -40
# 5) Ledger <-> body agreement: the §14 self-check (see §14 for the command)
```

**Write-time census (for the tester's baseline):** this overview mints **1 gate id** (`G0.1`; unit = gate id) and **46 program risk ids** (`R-XR-1`..`R-XR-46`; unit = risk id). `decisions.md` mints **19 decision ids** (`D-XR-1`..`D-XR-19`; unit = decision id), **18 leader-ruling ids** (`D1`..`D18`; unit = ruling id), **14** open-question ids (`Q-XR-1`..`Q-XR-14`; unit = question id) and **66 amendment ids** (`AMD-XR-1`..`AMD-XR-67`; unit = amendment id — **revision 12 appended `AMD-XR-64`; revision 12a appended `AMD-XR-65`; revision 12b appended `AMD-XR-67`**). `component-checklist.md` mints the `XR-C-<nn>` ledger ids (unit = ledger row) — **98** rows after this revision (74 + **24** new: `XR-C-75`…`XR-C-98`). The five phase files mint their own `T<phase>.<n>` (**47**, as HEADINGS), `G<phase>.<n>` (**53** rows), `R<phase>.<n>` (**0** — the namespace is declared but EMPTY today) and `AC<phase>.<n>` (**81** rows) ids. `G0.1` is the gate that proves the union is collision-free. **Current-tree harvest (revision 8c): 323 defining ids = 47 + 53 + 81 + 44 + 0 + 98; 0 duplicates** (+ `G0.1`, minted in §10's heading text). ⚠️ **REVISION 10 (R10-2): the CURRENT-TREE harvest is 329 defining ids = 47 + 57 + 81 + 46 + 0 + 98; 0 duplicates** — the only delta from the revision-9b figure (**327**) is the two new `R-XR` ids (**R-XR-45**, **R-XR-46**); the gate count is unchanged at **57**. ⚠️ **REVISION 12a:** the harvest **STAYS 329** — `AMD-XR-65` is minted in `decisions.md` §7, which the 1b harvest does **not** scan (it harvests T/G/AC/R-XR/XR-C only); the definition-shaped-row census below moves **89 → 90**. ⚠️ **REVISION 12b:** the harvest **STAYS 329** — `AMD-XR-67` is likewise minted in `decisions.md` §7; the definition-shaped-row census moves **90 → 91**.

⚠️ **The census in §10's id namespaces is the *authoritative* one for the five checks above** — the leader-ruling namespace `D<n>` (as opposed to the decision namespace `D-XR-<n>`) is **not** covered by the occurrence-census regex, and the leader-ruling ids are **defined only** in `decisions.md` §1.2 and **cited** in `plan-overview.md` §3.1 and the phase files. The `D<n>` ids are **keyed citations** in every other file ⇒ they must never be minted outside `decisions.md`.

---

## 10.5 Review-fix provenance (revision 4 — disposition at a glance)

The governor-council reviewer REJECTED the plan set (5 CRITICAL, 13 warnings, 12 suggestions). The body worker applied every item to the six body files; the carve-out itself was verified sound. Disposition:

| Review item | Disposition | Carrier |
|---|---|---|
| **C1** | Applied — authority now resolves from the **target member** (proposal row at `proposal_seq` → its `member` NAME → roster `instance_id` via `list_members(..., active_only=False)` → `get_tree_root_id(target_iid)`); caller-shaped call is gone. | `XR-C-75`; `phase2` G2.12 |
| **C2** | Applied — **four** notice sites route through `_notice_target_instance_id`; tagged-terminal notice reaches its target. | `XR-C-76`; `phase3` G3.10 |
| **C3** | Applied — `no_op` definition; ACTIVE-only retire with ANY-state enumeration; "index absent" gate; substantive-only persist; AC3.7 rewritten. | `XR-C-77`; `phase3` G3.2/G3.7/G3.11 |
| **C4** | Applied — corrected gate commands (anchored `^DROP INDEX`, interpolated `{index_name}`, dropped old lock key, non-`-F`, by-name counts, single call site, G3.2/G3.7/G3.11 probes). | `XR-C-78` |
| **C5** | Applied — `asyncio.to_thread` re-attempt + AST-walk gate + "index absent" gate. | `XR-C-79` |
| **W1** | Applied — INSTANCE-row `agent_id` test + `membership_agent_id_mismatch` skip reason. | `XR-C-80` |
| **W3** | Applied — ANY-`DBAPIError` catch + per-class distinct warnings + `created=False` + pysqlite caveat + P-17. | `XR-C-88` |
| **W4** | Applied — `is_global_system_room` helper (ONE definition, ≥5 call sites); carve-out factored (semantics byte-equivalent); G1.9 SQL-agreement guard. | `XR-C-81`, `XR-C-08` equivalence note |
| **W5** | Applied — room-level `try` → `carry_failures[room_id]` + mid-run persist + attribution-survives-a-re-run proof. | `XR-C-82` |
| **W7** | Applied — guideline widened to **SEVENTEEN** lines + new G5.9b needles. | `XR-C-83` |
| **W8** | Applied — containment gate matches the explicit declared set (no `tests/` wildcard) with literal `0f63e145d` BASE sha. | `XR-C-84` |
| **W9** | Applied — named proofs `test_cross_tree_ari_cannot_join_legacy_room`, `test_scope_keyed_lookup_ignores_legacy_row`. | `XR-C-85` |
| **W10** | Applied — non-canonical duplicate retirement + canonical winner rule + LRU-eviction residual. | `XR-C-86` |
| **R-W12 / D17** | Applied — GC skip (ONE line at `room_gc.py:377-383`) + `room_gc.py` in footprint + G5.11. | `XR-C-87` |
| **R-W3 / D14** | Applied — see W3. | `XR-C-88` |
| **R-W6 / D15** | Applied — live-view room-state filter scoped to `system_kind IS NOT NULL`. | `XR-C-89` |
| **R-W11 / D16** | Applied — Ari-only decider + fail-closed proof + no notice-only path. | `XR-C-90` |
| **S2, S3, S5, S6, S7, S8, S9, S10** | Applied (E1 superseded; no-op writes nothing; `-k seal`; B2 in T2.12; never `to: system`; P-15 doc pin; P-17 fixture; XR-C-72 fence fix). | `XR-C-91` … `XR-C-98` |
| **Carve-out (W4)** | **Verified sound by the reviewer** — factored, not altered; semantics byte-equivalent. | `XR-C-08` equivalence note |

**Net:** 24 appended, 17 re-copied, 7 commands corrected, 1 symbol corrected, 0 renumbered, 0 retired.

---

## 11. Research insights

- **The architecture review** ([`architecture-recommendation.md`](architecture-recommendation.md), 375 lines — READ-ONLY for this lane) is the **second input**: four unsound mechanical seams (A-1…A-4), seventeen unsound statements (U-1…U-17), the security-enumeration qualifier (A-8), the six A-14 residuals and the anchor ledger of §8. Every item is either **settled by a leader ruling** (§3.1 of this overview) or folded into the phase files; the review's two-cut ship shape (A-2) is **OVERRULED** by D2.
- **[`technical-analysis.md`](technical-analysis.md)** — the implementation-grade design input (567 lines): verified anchors, two premise corrections, the exact code/DDL/predicate text for every change. Its §0 premise corrections are carried into `decisions.md` §0.3; its §10 footprint is this plan's §2.3, extended by the D4/D5 widening and the D2 index mechanism. ⚠️ **Revision 8c verification (N-6/N-7 fold):** the file carries an **ANNOTATION-ONLY SUPERSEDED header** that covers **both** stale items — the **pre-D2/D4/D5 file footprint** (superseded by the phase files' §2 footprints) and the **withdrawn U-5 statement** at §11 item 2 (superseded by D8 / AMD-XR-8) — and states that every byte below the header is unchanged. Verified: the tail from `# Technical Analysis — Cross-Tree System Ari Room` hashes to `2b1e8a23184db3b4ecd3f5ecede5bf5ec07450f5c256741c1ff180d078963642` (`2b1e8a23…`), so the annotation is prepend-only.
- **The live-database read** (`ensemble_prod`, read-only, `decisions.md` §0.2) is a NEW input the analysis did not have. ⚠️ **Its first reading is SUPERSEDED (D11 / AMD-XR-22):** E1's "exactly ONE active `ari_room` row ⇒ the index DDL applies cleanly" was true at 21:07Z and is **false now**. The current reading (E6/E7/E8, 2026-12-03T23:45:15Z, first-hand) is: **FOUR** ACTIVE `ari_room` rows, **no** `system_kind` index, and a **moving target** (1 → 3 → 4 in ~2 hours). What the live read still settles: (i) the reconcile MUST retire **all** legacy rows before the global room is created (C-b, now N-general); (ii) the honest reconcile outcome today is **`members_carried` = 1** (instance `7270db94-…`, the 23:07Z room) and **`members_skipped` = 3** (all `terminal-instance`) — the N=1 shape of C-c is superseded; (iii) the cap is a live-concurrency cap with **3** non-terminal Aris today (E4, C-d); and (iv) **the A-2 hazard is OBSERVED on live** ⇒ D2's guarded creation is **mandatory**.
- **The anchor ledger** (`decisions.md` §0.4) corrected the body's stale anchors: `repository.py:595-597` → `:600`; `joined_room_context.py:383-400` → `:370-409`; `room.py:1303-1310` → `:1322`; `room_delivery.py:866-868` → `:857`; `instance.py:1909` → `:1940`; `instance.py:3604-3611` → `:3621`; the manifest is **217** rows; the duty block is `agents/ari/rule.md:333-337`; the duty test path is `tests/unit/test_anomaly_report_duty_prompts.py` (**no** `tools/` segment).
- **The prior lane's house format** (`ari-room/plan-overview.md` + `decisions.md`) is the format this set follows: the same §-numbering skeleton, the same id namespaces, the same four-integrity-check gate (extended here with the fifth, ledger↔body), the same "cite `file:line`" discipline, the same amendments table.

---

## 12. Residuals (stated, accepted — not fixed by this lane)

- **The deploy→first-Ari-spawn window** (R-XR-2): until the first PATH-1 attempt, the legacy room is still ACTIVE — but **with D1** the carve-out is keyed on the **sentinel room**, so a legacy per-tree room is never carve-out-eligible; the honest posture is "no global room ⇒ auto-join skips" (fail-closed).
- **The sentinel owner row** is a seat nobody occupies; it counts toward the 16-member cap (**15 effective Ari seats**, D10) and is reclaim-exempt twice over. Disclosed, accepted.
- **The global room cannot be closed** — `close_room`'s owner-equality check is unreachable for the sentinel. Intended for a standing system room; it also means the room's retirement path is the machinery-only `retire_system_room`, not an agent verb.
- **The global room's P-idle immunity is STRUCTURAL, not absolute** (R-W12 / D17 / AMD-XR-44): a room with `system_kind IS NOT NULL` never becomes a P-idle candidate (`daemon/services/room_gc.py:377-383`, ONE line). ⚠️ **The widening is DISCLOSED (revision 5, N10):** the skip is **kind-only**, so a **still-ACTIVE legacy per-tree** `ari_room` row is also P-idle-immune until the reconcile retires it (bounded, fail-closed, and it protects the legacy row's tag metadata from a P-idle purge before the reconcile can disclose it). ⚠️ **P-close still reclaims CLOSED system rooms BY DESIGN (INTENDED)** — that is how the retired legacy rows are reclaimed; the global room is never reclaimed only because it is never closed.
- **The global message log is unbounded** (disk only); reads stay bounded (digest 3×160, read limit 200, post ≤4000, per-turn post budget).
- **Cross-tree digest dilution**: the digest is the last-3 **global** window; `to:` is a **ROUTE**, not a delivery (D8) — the two false statements the plan used to carry are withdrawn (R-XR-32).
- **The cross-tree CAS wake** can flip a foreign-tree member's status and destroy a foreign instance's "awaiting next user input" posture; the displaced parent is **not** self-healing (R-XR-14, R-XR-31, D9, Q-XR-8).
- **The global-room roster changes are event-invisible** and the retire fires **no** `room_closed` broadcast (R-XR-27); the global room's **SSE anchor 404s** (R-XR-28).
- **The operator lane's OWNER-AS-SCOPE sites resolve to the sentinel** (revision 5 — the D7 disclosure line, verbatim): **D7 DISCLOSURE —** system-room SSE stream unavailable — `daemon/routers/messages.py:1040` resolves the stream owner via `get_instance(room['owner_instance_id'])` → KeyError under the sentinel → 404; owner-anchored event-stream/scope sites (`routers/rooms.py:524`, `membership.py:379/:515`, `room/repository.py:850-851/:1238-1290/:1597`) resolve to the sentinel with no live consumer; fail-closed, no read leak, operator-lane visible. **Follow-up:** `_notice_target`-style owner-as-scope resolution in `routers/messages.py` + `routers/rooms.py`. ⚠️ **LEADER DECISION: disclose + a named follow-up — do NOT fix in this lane** (a `_notice_target`-style owner-as-scope resolution is a **new** mechanism ⇒ a new commission).
- **The joined-room block grows by ≈50 chars**; the section-aware fit absorbs it; no cap change.
- **The legacy membership rows stay ACTIVE** — the former members keep the 14-day readable history (Q-XR-5) and the live views are filtered instead (D6).
- **The prior lane's base-reds** (§9) — documented, not chased.
- **No runtime kill-switch toggle** — env is fixed at exec; a restart flip is acceptable for v1 (D-AR-6, carried forward).
- **The two plan-set inconsistencies carried from revision 2 are CLOSED** (AMD-XR-26 — both were fixed in this revision, not deferred to a sibling):
  1. ~~`phase1-plan.md`'s **G1.3** and **AC1.4** described the **withdrawn** `_ensure_postgres_columns` shared-list mirror~~ — **FIXED**: both now gate on the guarded helper's **parameterised f-string** (`grep -c "CREATE UNIQUE INDEX IF NOT EXISTS"` == **1**; the **fully-spelled** literal == **0**), and **G1.6**'s python snippet was corrected to the same shape.
  2. ~~`phase3-plan.md`'s **T3.3** called `_reconcile_legacy_per_tree_ari_rooms(room_service)` while **T3.2** defines `(room_service, manager, instance_id)`~~ — **FIXED**: the call now passes **all three** arguments and **G3.2** greps the three-argument form (the old grep would have passed an unbindable call and failed the correct one).
- **A third inconsistency was found and CLOSED in this revision** (AMD-XR-27): the guideline's per-tree doctrine at **eleven further lines** (`:11`, `:52`, `:64`, `:78`, `:80`, `:81`, `:169`, `:172`, `:205`, `:214`, `:229`) — the plan's own **AC5.15** and **G5.9** would have been false with the two-line edit list.
- **A fourth, smaller inconsistency was found and CLOSED** (this revision): the phase-1/phase-2 citations of the reconcile's re-attempt as "**T3.2 step 5**" — in `phase3-plan.md` the re-attempt is **step 4** and step 5 persists the disclosure. Both citations are corrected.
- **The plan set's own gates that are still operator-dependent** (not defects): the live conflict count (**Q-XR-13**) and the non-prod databases' counts (**Q-XR-10**) — both are **read-only operator checks**, neither blocks the lane.

---

## 13. Open questions

- **Q-XR-1 — the member cap (D10).** `ROOM_MAX_MEMBERS=16` counts ACTIVE rows **owner included** ⇒ the sentinel's permanent owner row consumes one ⇒ **15 live Ari seats**. The plan implements the recommended answer (**keep 16 ⇒ 15 effective seats, disclosed, no change**). Live evidence: **2** non-terminal Aris today. Ruling otherwise = one branch in conjunct 4 plus a new constant and a new pin. **None blocks implementation.**
- **Q-XR-2 — the root's room role.** The commission says the root's role "stays `owner`", but in a global room the only owner row is the sentinel's and `role='owner'` rows are reclaim-exempt. The plan implements the recommended answer (**roots join as `role='child'`**; their owner identity remains their **tree** role). Ruling otherwise reworks the reclaim — a different Phase 3 with its own leak analysis.
- **Q-XR-3 — the `to:` semantics (D8).** Accepted for v1 (best-effort, with the corrected text and the two cheap in-scope mitigations). The two escalations are carried as **Q-XR-11**.
- **Q-XR-4 — the message-history bound.** **Defer; monitor `message_count`.** Do NOT build a purge (the commission: "don't build a purge unprompted").
- **Q-XR-5 — the legacy-room history after retire.** **Retire-closed** (zero new code — a closed room still reads), with the **view** filtered so the retired room never surfaces in the live views (D6). The membership rows stay ACTIVE, so the history survives.
- **Q-XR-6 — the prompt-artifact set (D5).** The plan's earlier blocker was a **category error**: prompt artifacts are DB-versioned *for runtime writes*, not for release commits, and the prior lane shipped the identical edit (`19e4c68b1`). **All four** surfaces are corrected in this lane, with the seal map re-pinned and the **217-row** manifest regenerated in the same commit. The single remaining precondition is **Q-XR-9** — an operator check, not a lane blocker.
- **Q-XR-7 — the index-ordering trade-off (lane-internal).** The literal DDL makes the legacy room's retirement load-bearing for the global room's creation; the sentinel-scoped alternative was rejected as the weaker invariant. Recorded so the ordering constraint is not "rediscovered" as a bug. No ruling requested.
- **Q-XR-8 — the Emperor's question on the cross-tree @-interrupt (D9).** *May an @-interrupt across trees displace a foreign instance's bus-owned posture?* The lane ships the **disclosed** behaviour (R-XR-31); guarding the CAS against `waiting`/`waiting_children` changes **same-tree** semantics too ⇒ it is a **product** call, and a protected-target registry would be a **new auth surface** (barred). If ruled for, it is a new phase with its own leak analysis.
- **Q-XR-9 — ✅ RESOLVED (D13, live, read-only, 2026-12-03T23:45:15Z).** *Does a `selected`/`approved` prompt-version row exist for `(agent_id='ari', version_tag='', artifact='rule')` on live?* **NO** — `ari/rule` has **ZERO** `prompt_versions` rows; `ari/workflow` has **8**, **all** `is_selected=0`, **none** approved (the `pending_approval` v8 row is **never served**); the loader is **overrides-only** (`daemon/loader.py:430-438`), resolves **per instance-load**, and **fails open to the file**. ⇒ **The release-lane prompt edits are effective at the next Ari instance load after the promote; NO human row-retirement is required.** The old release-note item is **replaced** by *"effective at next Ari instance load; the pending `ari/workflow` v8 row is unrelated and remains unserved"* — a **disclosure** (the loader-instantiation caveat), not a blocker. **None blocks implementation.**
- **Q-XR-10 — operator read-only check (D2).** *Does any non-prod database (dev / demo / a prod replica) hold ≥2 active `system_kind='ari_room'` rows today?* Live prod holds **4** (E6) and dev holds **0** (E5), but a multi-tree environment running the current code holds one active row per Ari-bearing tree. Under the guarded creation the answer is **not** a boot-abort risk — the boot warns and continues, the reconcile retires the duplicates, and the re-attempt creates the index. The residual (R-XR-23) is that the DB-level invariant is absent until the reconcile runs.
- **Q-XR-11 — the two flagged scope expansions (D8 — NOT absorbed).** ⚠️ **Label swap, recorded so the two documents cannot be confused:** the architect's §6 table numbers them **S-1 = "make `to:` wake"** and **S-2 = "per-recipient digest scope"**; the leader names them the other way round. Unambiguous titles: **(1) "`to:`-wakes"** (a durable enqueue on the addressed lane — a **product** decision) and **(2) "per-recipient digest scope"** (a new read path over `room_messages.addressed_members` — a **leader** ruling). **Both are FLAGGED for the Emperor and NEITHER is absorbed by this lane.**
- **Q-XR-12 — the operator lane (D7 — disclosed, not filtered).** The global room inherits two **pre-existing** operator postures (the anchor-less `GET /api/rooms` and the owner-scoped messages route). The plan **discloses and pins** them (P-11, P-12). If the Emperor wants the system room hidden from the operator lane, that is a **new auth surface** and therefore a **new commission**.
- **The prompt-artifact approval lane** (Q-XR-6/Q-XR-9) is the only **externally blocked** item, and it no longer blocks the lane: the file + seal + manifest ship regardless, and the DB-override check is a release-note item.
- **Q-XR-13 — operator read-only check (D11 — NEW).** *How many ACTIVE `ari_room` rows will live hold at the moment of the promote, and does the operator want to pre-run the reconcile?* The count is a **MOVING TARGET** (E8: 1 → 3 → 4 in ~2 hours). The reconcile is **N-general** and re-enumerates **at reconcile time**, so the exact N does **not** change the design — the operator's only decision is whether to **pre-run the reconcile** so the index lands on the first boot instead of after the first reconcile. **None blocks implementation.**
- **Q-XR-14 — the unbounded global-room history (D17 / R-W12 — NEW).** The structural GC skip makes the global room's **message history UNBOUNDED**: it is never purged (P-idle skips it; it is never closed so P-close never reaches it) and there is **no per-room message cap and no message-history sweeper** for ANY room (`repository.py:1212-1307` — the whole-room purge — is the only bound, and the skip removes that bound for the global room). **KEEP IT UNBOUNDED FOR v1 — disclose, do not build (Q-XR-4 stays DEFERRED).** The commission said *"don't build a purge unprompted"*, and the structural immunity (D17) was itself ordered. The unbounded surface is therefore **disclosed**, not fixed: the operator knows the global room's log grows without bound, and the purge that would bound it is deliberately not built. **It is NOT built in this lane.**
- **Release cut (NOT in this plan's five phases BY DESIGN).** The bump + annotated tag + push + stage is **the lane's giter ceremony, dispatched by the leader AFTER the gates** — it is deliberately outside the plan's five phases (no task, no gate, no acceptance criterion owns it). The plan only carries the **ceremony-ready** preconditions (the staged, ceremony-ready release); the cut itself is the leader's giter lane. ⚠️ **No version-bump script, no stage-freshness guard and no tag-refspec rule is anchored anywhere in this plan set** ⇒ the **ceremony lane must supply and verify those independently** and **must not treat this plan set's gates as covering them** (the full statement: `phase5-plan.md` §1 item 7 — the plan-set side of the carve-out). ⚠️ **REVISION 12b (AMD-XR-67) — THE CUT MECHANICS ARE RECORDED AS FACTS, NOT PLACEHOLDERS (§14.10).** This records WHAT the ceremony must satisfy; it does **not** move the cut inside the plan's five phases, and it does **not** make this plan set's gates cover the ceremony — the carve-out above stands. **M** = the integration-tip MERGE sha (`--no-ff`; **first parent** = the pre-cut `origin/latest` tip, **second** = the lane tip). **B** = the post-tip BUMP commit on M: the house **4-file** fileset (`daemon/__init__.py` · `pyproject.toml` · `tests/test_api.py` · `uv.lock`), subject `! New version 0.32.25`, and **NO changelog entry** (this lane's `CHANGELOG.md` carries no open `[Unreleased]` section ⇒ the 4-file fileset, not the 5-file convention). The **ANNOTATED tag sits AT the bump (B)**: it **peels to B**, **`vX.Y.Z^` == M**, **`origin/latest` == B** afterwards, the push uses **EXPLICIT REFSPECS ONLY**, and the release is staged **DETACHED AT THE TAG**; the **stage worktree is NOT deleted by this lane's close gate** — it is a **G3-protected** class, closed only by the **CEREMONY lane** after the promote. The slot stays **`<tag TBD — derived at cut time>`**; the derivation **at this moment** gave **v0.32.25**.
- **The base-red set** must be re-derived at `0f63e145d` (§9) before the head-side verdict is judged; §9's four entries are candidates, not assertions.

---

## 14. LEDGER ↔ BODY AGREEMENT (the plan-body-ledger-agreement rule)

**The rule (POK `plan-body-ledger-agreement`):** a ledger can assert "FIXED" while the plan BODY still gates on an old predicate — no marker-grep check detects that mismatch. Therefore **the predicate strings in the ledger must match the plan body character-for-character**.

**How this plan set discharges it:**

1. Every gate entry in [`component-checklist.md`](component-checklist.md) carries: the ledger id (`XR-C-<nn>`), what it gates, the **file:line anchor**, the **exact string quoted VERBATIM from the plan body** (in a fenced block marked with a `<!-- LEDGER:XR-C-nn -->` comment), and a **verification command** that greps the implemented source.
2. **Every quoted string was copied out of this plan set's body** — `plan-overview.md`, `decisions.md`, and `phase1-plan.md`..`phase5-plan.md`. No string in the ledger was re-typed from memory, paraphrased, or written as "same as above". **The ledger was rebuilt in revision 2**: every string whose body text changed was **re-copied**, and the strings the revision added were quoted from the revised body (the script that produced them extracted each block from the body file and asserted byte-identity before writing). **It was rebuilt AGAIN in revision 3 (the supplement)**: **11 new ledger rows** (`XR-C-64`…`XR-C-74`) were added — the N-general reconcile, the disclosure list shape, the three-argument call, the guarded-creation window, the second seal, the re-seal procedure, the replaced release-note item, the loader-instantiation caveat, the widened guideline edit list, the zero-per-tree-doctrine gate, and the corrected G1.3 gate. Each was extracted from the revised body by the same assert-byte-identity script; the **63 pre-existing quoted blocks needed no re-copy** (the supplement changed the body *around* them, never inside them).
3. A multi-line gate is quoted as a **contiguous** block; a gate whose members are not contiguous in the body is split into **one ledger entry per member line** (e.g. XR-C-43/XR-C-44 for the two distinct skip reasons; XR-C-52/XR-C-53 for the two `tools_note.md` surfaces; XR-C-54/XR-C-55 for the two `guideline-ari-room.md` surfaces) — never elided.
4. A gate whose requirement is **absence** (XR-C-20, the deleted B2 owner line) quotes the string that must NOT appear and carries a `! grep -F …` command.
5. **Id stability.** Ledger ids are **stable** where the gate is unchanged. **One id was replaced in place:** XR-C-07's gate (the PostgreSQL shared-list mirror statement) was **WITHDRAWN by D2**, so the slot now gates the **guarded helper's DDL construction** — the same "there is exactly one place the index's DDL is built" concern, re-pointed at the mechanism that survives. **No id was renumbered and none was retired.**

   **Revision 3 (the supplement) — the ledger count and the delta.** The ledger held **63** rows (`XR-C-01`..`XR-C-63`); it now holds **74** rows (`XR-C-01`..`XR-C-74`) — a **delta of +11**. The **11 new ids** are: **XR-C-64** the N-general reconcile (enumerate at reconcile time · retire ALL under the ONE lock · the between-rooms recovery), **XR-C-65** the disclosure list shape (`{room_id, tree_root_id, member_count}` — lists, not counts), **XR-C-66** the three-argument reconcile call (defect 2's fix), **XR-C-67** the guarded-creation window on live, **XR-C-68** the second seal (exactly two seal-map rows + the 217-row manifest), **XR-C-69** the re-seal procedure (by tool/script name), **XR-C-70** the replaced release-note item, **XR-C-71** the loader-instantiation caveat, **XR-C-72** the widened guideline edit list (the newly found drift), **XR-C-73** the zero-per-tree-doctrine gate, **XR-C-74** the corrected G1.3 gate (defect 1's fix). **No id was renumbered and none was retired — the delta is purely APPENDED.** **What the supplement changed in the ledger, precisely (verified mechanically):** **all 63 pre-existing quoted blocks are byte-identical to revision 2** — the supplement changed the body text *around* them, never inside them ⇒ **0 quoted blocks needed re-copying**. **2 verification commands were corrected** — **XR-C-52** and **XR-C-53**: the single-line `grep -c 'for the whole fleet' agents/ari/tools_note.md` was **unsatisfiable** because the replacement wraps across a line break (POK `grep-01`), so both now point at the **multi-line-tolerant** count. **1 pre-existing rendering defect was fixed** — **XR-C-36**'s closing fence was glued to its last content line (`        )```)`; the fence now sits on its own line (the quoted text is unchanged). **11 quoted blocks were added** (the rows above), each extracted from the body by the script that asserted byte-identity before writing.

**Revision 4 (the review-fix pass) — the ledger delta.** The ledger now holds **98** rows (`XR-C-01` … `XR-C-98`) — a delta of **+24** appended (`XR-C-75` … `XR-C-98`: C1–C5, W1, W4, W5, W7–W10, R-W12/D17, R-W3/D14, R-W6/D15, R-W11/D16, S2, S3, S5, S6, S7, S8, S9, S10). **17 drifted rows were re-copied verbatim** (`XR-C-08, 09, 10, 16, 33, 35, 38, 39, 42, 45, 46, 47, 50, 63, 64, 72, 73`); **7 command-wrong rows were corrected** (`XR-C-05, 07, 14, 27, 28, 34, 38/39`); the stale `EnsembleManager` symbol is corrected to `InstanceManager` (there is no `EnsembleManager` in `daemon/`); the carve-out equivalence note (the helper IS the three conjuncts; byte-equivalent to the reviewer-verified form; G1.9 guards the SQL spelling) is recorded on `XR-C-08`. **No id was renumbered and none was retired.** The §14 self-check still prints `ALL BLOCKS PRESENT IN BODY: True`.

**The self-check the implementer and the gate run** (from the planning directory) — it proves every ledger string is byte-identical to the body:

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, pathlib, sys
d = pathlib.Path('.')
BODY = ['plan-overview.md','decisions.md','phase1-plan.md','phase2-plan.md',
        'phase3-plan.md','phase4-plan.md','phase5-plan.md']
body = "\n".join((d/f).read_text() for f in BODY)
ledger = (d/'component-checklist.md').read_text()
pat = re.compile(r'<!-- LEDGER:(XR-C-\d+) -->\s*\n```[a-z]*\n(.*?)```', re.S)
missing, n = [], 0
for m in pat.finditer(ledger):
    n += 1
    lid, block = m.group(1), m.group(2)
    if block.rstrip('\n') not in body:
        missing.append(lid)
print(f"LEDGER BLOCKS CHECKED: {n} (unit = ledger blocks)")
print("ALL BLOCKS PRESENT IN BODY:", not missing)
if missing:
    print("MISSING / NOT BYTE-IDENTICAL:", missing)
    sys.exit(1)
PY
# expect: ALL BLOCKS PRESENT IN BODY: True   and exit code 0
```

**A second, independent check** — every ledger entry's anchor must resolve to a **real** path (so no gate points at a file the lane does not touch). This check is **meaningful** (it asserts both directions, not just path existence): the three CREATED paths must be **absent** in the base tree (a defect if present), and every other repo-relative path must **exist**. **The known expectations are stated as such, not reported as defects:**

1. **PLANNED-not-yet-created paths are EXPECTED to be absent.** The lane creates three files (the `.sql` record and the two test modules) that do not exist in the base tree — the check must **skip** them, not report them.
2. **Plan-set-relative names are EXPECTED to resolve against the PLANNING DIRECTORY**, not against the repo root — e.g. `plan-overview.md`, `decisions.md`, `phase1-plan.md`.

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room
PLAN=.agents/shared/planning/cross-tree-ari-room
# (1) the paths this lane CREATES (not yet in the base tree) — ASSERTED ABSENT in base (a defect if present)
PLANNED="daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql tests/unit/repositories/test_room_system_room_global.py tests/unit/repositories/test_room_system_room_index_guard.py"
# (2) the plan-set-relative names — resolved against the PLANNING DIRECTORY
PLANSET="plan-overview.md decisions.md phase1-plan.md phase2-plan.md phase3-plan.md phase4-plan.md phase5-plan.md component-checklist.md architecture-recommendation.md technical-analysis.md"
# (3) the repo-relative paths this lane MODIFIES — ASSERTED PRESENT (a defect if missing)
MODIFIED="daemon/repositories/room/models.py daemon/repositories/room/membership.py daemon/repositories/room/repository.py daemon/repositories/room/service.py daemon/services/joined_room_context.py daemon/services/room_delivery.py daemon/services/room_gc.py daemon/tools/room.py daemon/tools/instance.py daemon/manager.py"
grep -oE '`[a-zA-Z0-9_/.-]+\.(py|sql|md|sha256)`' "$PLAN/component-checklist.md" \
  | tr -d '`' | sort -u | while read -r p; do
      case " $PLANNED " in *" $p "*) [ ! -e "$p" ] || echo "PLANNED PATH PRESENT (DEFECT): $p"; continue ;; esac   # (1) created -> must be ABSENT in base
      case " $PLANSET " in *" $p "*) [ -e "$PLAN/$p" ] || echo "PLAN-SET PATH MISSING: $p"; continue ;; esac   # (2) plan-set-relative
      case " $MODIFIED " in *" $p "*) [ -e "$p" ] || echo "MODIFIED PATH MISSING (DEFECT): $p"; continue ;; esac   # (3) modified -> must be PRESENT
      case "$p" in */*) ;; *) continue ;; esac                # (4) a BARE BASENAME (e.g. `rule.md`) is a PROSE reference, not a repo path
      [ -e "$p" ] || echo "ANCHOR PATH MISSING: $p"           # (5) any other repo-relative path MUST exist
    done
# EMPTY = every anchored path exists.
# The three exclusions are EXPECTATIONS, not defects:
#   (1) the three files this lane CREATES are absent from the base tree until the implementation lands;
#   (2) the plan-set-relative names resolve against the planning directory, not the repo root;
#   (3) a bare basename (no "/") is a prose reference to a file inside a named directory.
# A line reading "PLANNED", "PLAN-SET PATH MISSING" or "ANCHOR PATH MISSING" is a DEFECT.
```


### §14.1 Mechanical `table == verification block` check (revision 4)

The plan-authoring rule (one authoritative command per gate; the §7 table row's command == its §4 verification block's command) is now a runnable check, not a sentence. The script and its output are recorded in `component-checklist.md` **§8.1** (not §9.1 — §9.1 is the revision-5 correction table). Re-run from the planning directory with the script in that section.

**Scratch-lifecycle rule (revision 5c):** Any gate re-execution uses the scoped-copy harness of `component-checklist.md` §8.6 — never a full-worktree copy; git-aware gates are operator-run.

Expected: every gate in every phase file carries at least one authoritative command; the §7 table rows point at the §4 block by id.

**What this section does NOT do:** it does not prove the *implementation* matches the ledger — that is the gate's job (the verification commands beside each ledger entry, run against the implemented source, plus the containment check of §2.3).

### §14.2 Revision 5 — the correction table and the re-run results

**The reviewer's verdict on revision 4:** **APPROVE WITH NOTES** — *the design is verified sound against source; do NOT alter it.* Revision 5 is therefore a **CLERICAL** pass: every item below is a correction to the plan's own text, gates or ledger. **0 ids renumbered, 0 retired; 18 amendments appended** (`decisions.md` §7, **AMD-XR-46 … AMD-XR-63**).

| # | Item | Disposition | Carrier |
|---|---|---|---|
| **R1** | `phase5-plan.md:414` misspelled the migration file ⇒ the `comm -23` printed a **FALSE LEAK**; the scratch-tree result was **vacuous** | **Fixed** — the filename is re-spelled; the §3.5 block carries the correction note; the vacuity is recorded in the ledger's §8.4 and in §9 below | `AMD-XR-47`; `plan-overview` §9 |
| **R2** | `daemon/services/room_gc.py` missing from the declared list (**9** vs **10**) | **Fixed** — the path is in **BOTH** copies (byte-identical); the counts are stated; the list **equals the union of the phases' footprints** (**28** paths) | `AMD-XR-46`; `XR-C-30` |
| **XR-C-87** | the GC-skip gate grepped for a literal the functional skip never contains | **Fixed** — the gate is now a **functional probe** (the predicate is called with and without `system_kind`); the skip must be functional, never a comment | `AMD-XR-48`; `phase5` G5.11 |
| **N2** | the index presence probe ran **unwrapped on the event loop**; the AST detector's "wrapped" rule let eager `to_thread(repo.foo())` pass | **Fixed** — the probe is `await asyncio.to_thread(...)` and consults `_SYSTEM_INDEX_CREATED` first; the detector is widened and only **direct** `to_thread` args count as wrapped | `AMD-XR-49`; `phase3` STEP 4 + G3.8 |
| **N3** | the duplicate retirement hard-coded `member_count: 0` ⇒ live members silently dropped | **Fixed** — the members are read **before** the retire, the count is real, the carry covers them, and the duplicates join the per-room entry index | `AMD-XR-50`; `phase3` STEP 1b/1c/3 |
| **N5** | G1.9 read the file **tail** and the field names, not the helper's body and its constants | **Fixed** — the helper's body is extracted and must contain `SYSTEM_ROOM_KIND_ARI` + `SYSTEM_ROOM_TREE_SCOPE_ID`, and the gate binds it to the SQL WHERE | `AMD-XR-51`; `phase1` G1.9 |
| **N6** | `decisions.md`'s D-XR-2 row, §2.2 and §2.15 spelled the carve-out **inline** / said "two call sites" | **Fixed** — all three now state the **ONE helper**; AMD-XR-33 is extended | `AMD-XR-33`; `decisions` §1.1/§2.2/§2.15 |
| **N7** | §2.16 said "Two places" ⇒ **FOUR** delivery sites (+ the decision gate) | **Fixed**; AMD-XR-29 is extended | `AMD-XR-29`; `decisions` §2.16 |
| **N8** | the ledger's `room_id=room_id,` count said **5**; the base is **4** | **Fixed** — the prose says **4** (`:429`, `:443`, `:502`, `:563`) | `AMD-XR-52`; `XR-C-28` + `XR-C-78` |
| **N9** | Phase 3's footprint table omitted `service.py` and `room_delivery.py` | **Fixed** — both rows added (the union now equals the declared list) | `AMD-XR-53`; `phase3` §2 |
| **N10** | the GC immunity was still stated as **CONDITIONAL**; the kind-only widening was undisclosed; "immune to BOTH arms" was over-broad | **Fixed** — the wording is **STRUCTURAL** (D-XR-12, §2.12, §3, §12, AC5.17), the **kind-only widening is disclosed** in T5.8, and the P-close qualification is stated. **The one-liner is KEPT** | `AMD-XR-54`; `phase5` T5.8 |
| **N11** | the site-3 snippet used `member_instance_id`; the local is `member_iid` (`:884`) | **Fixed** — the snippet and the ledger's XR-C-76 are re-copied with `member_iid` | `AMD-XR-56`; `phase3` T3.8b |
| **N1** | the `is_global_system_room` import was missing in `repository.py`, `room.py` and `room_delivery.py` | **Fixed** — each task names the **one name** to add to the existing models-import block; **no cycle** | `AMD-XR-57`; `phase2` T2.6/T2.7/T2.11, `phase3` T3.8a |
| **N4** | the Ari-only decider's **transitivity** was unstated | **Fixed** — one sentence each in T2.11 and **R-XR-43** (disclosed, not fixed) | `AMD-XR-61` |
| **N12** | the ledger's XR-C-78 block carried a stray `## 6. Depe` fragment (it passed the §14 check only by accident) | **Fixed** — the block is trimmed to the fragment it gates on | `AMD-XR-58` |
| **N13** | the reconcile's per-run cost was unacknowledged | **Fixed** — one clause: **N** legacy reads + **N** agent-id queries per Ari spawn | `AMD-XR-62`; **R-XR-10** |
| **G5.9b** | the needle list covered only part of the stale set (`:214` and `:231` were invisible) | **Fixed** — the list is expanded to **all 17** stale phrases (one per stale line); the stale "13-line/thirteen" counts become **SEVENTEEN** | `AMD-XR-55`; `phase5` G5.9b, AC5.15, AC5.19 |
| **GC ordering** | the skip **no-ops** if applied before `room_payload` carries `system_kind` | **Fixed** — **Phase 2 → Phase 3/5 is strict** in §6.1, in Phase 5's §5 and in T5.8 | `AMD-XR-59` |
| **C1 edge cases** | four undecidable edge cases had no named proofs | **Fixed** — four **named fail-closed proofs** (E1–E4) added to T5.1 §3.1d-bis; G5.8a collects **FIVE** names and G5.8b collects **SIX** | `AMD-XR-63`; `phase5` T5.1 + G5.8a + G5.8b |
| **D7 (open question 1)** | the owner-as-scope sites resolved to the sentinel with no live consumer | **DISCLOSED + a named follow-up; NOT fixed in this lane** — the disclosure line is verbatim in T5.1 §3.1e-bis, `decisions.md` §2.19 and §12 below | `AMD-XR-60` |
| **T5.1 tables** | `test_foreign_tree_root_refused_on_foreign_proposal` and `test_non_ari_tree_root_refused_not_a_member` were only in the gate | **Fixed** — both are rows in T5.1's D4 table (D4-d, D4-e) | `AMD-XR-63` |
| **§8.4** | G5.9c's commands 7/8 failed for an environmental reason but sat in the FAIL list | **Fixed** — both are moved to the **impossible-gate** table (no `.git` in the scratch tree) | `AMD-XR-47`; ledger §8.4 |

**The re-run results (verbatim — revision 9b, 2026-12-04).**

```text
$ cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
$ python3 - <<'PY'   # the §14 self-check (the command above)
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True
PY

$ python3 - <<'PY'   # the §14.1 table == verification-block check (the command in §8.1)
phase1-plan.md -> 10 gates with an authoritative command
phase2-plan.md -> 12 gates with an authoritative command
phase3-plan.md -> 12 gates with an authoritative command
phase4-plan.md -> 9 gates with an authoritative command
phase5-plan.md -> 14 gates with an authoritative command
plan-overview.md -> 0 gates with an authoritative command
CENSUS TOTAL: 57
PY

$ python3 - <<'PY'   # the §10 check-1b defining-id uniqueness harvest (the regex FIXED)
TOTAL DEFINITIONS: 327
  T 47 (T1 11 | T2 12 | T3 9 | T4 7 | T5 8)
  G 57 (G1 10 | G2 12 | G3 12 | G4 9 | G5 14)
  AC 81 (AC1 14 | AC2 13 | AC3 23 | AC4 12 | AC5 19)
  R-XR 44 | R<phase> 0 | XR-C 98
DUPLICATES: []            <- EMPTY = unique
PY

$ python3 - <<'PY'   # the ledger's §8.10.1 PASS-with-False self-check
$ echo "exit=$?"
exit=0
PY

$ python3 - <<'PY'   # the ledger's §8.10.2 totals derivation
COMMANDS RECORDED: 160
GATE IDS: 57
PASS: 125
FAIL: 32
OPERATOR-RUN: 3
PY
```

**Census: 57 gates** (10 + 12 + 12 + 9 + 14 + 0) **+ G0.1**, the program-wide gate minted in this overview's §10 heading (it has no §4 block, so the script does not count it). ⚠️ **REVISION 8c (B7):** the recorded block was stale (phase4 **8**, phase5 **13** — the pre-G4.9 numbers); it is replaced with the CURRENT re-run. ⚠️ **REVISION 9b:** the gate census is **UNCHANGED** at **57** (10 / 12 / 12 / 9 / 14 / 0) — the sibling's phase-file edits neither added nor removed a gate — but the **§10 harvest regex** WAS fixed (it was blind to the letter-suffixed sub-gates), so this overview's own id census now reads **57** gates and **327** defining ids (was 53 / 323) with **0 duplicates**.

**The declared set == the union of the five phases' footprints — RE-RUNNABLE (revision 9b).**

⚠️ **REVISION 9b (R9-1):** the previously recorded `UNION MINUS DECLARED: []` was **false and non-reproducing** against the current files — the declared set omitted `tests/unit/tools/test_room_default_system_room.py`, so the union-minus-declared difference was **not** empty in substance even though the stale recording claimed it was. The set is now **29** paths and the check below is **re-runnable**: it asserts **BOTH** directions of the difference, and its script is recorded verbatim (byte-identically in the ledger's §9.1) so the next reviewer can reproduce it. ⚠️ **REVISION 10 (R10-1):** the set is now **30** paths — the added path is `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (Phase 4's **T4.3 invalidates** it ⇒ it is regenerated in the SAME commit as the schema change ⇒ it is in the release diff ⇒ it must be declared). The check below is re-run against the **30**-path set and its output is re-recorded. ⚠️ **REVISION 12a (AMD-XR-65):** the set is now **33** paths — the three added entries are the tester's post-freeze re-stamp (the two room packs + `.agents/tester/PACKS.md`); the script's extension filter is **widened to accept `.sh`** (the packs are shell scripts under `test/packs/` — the same discipline as revision 9b's harvest-regex fix) and the output below is re-recorded at **33/33**.

**The script (re-runnable — `python3` only; no tree copy, no pytest, no `git init`):**

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, sys, pathlib

PLAN_DIR = pathlib.Path("/home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room")
PHASES = ["phase1-plan.md", "phase2-plan.md", "phase3-plan.md", "phase4-plan.md", "phase5-plan.md"]

def section(text, start_pat, end_pat):
    m = re.search(start_pat, text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    e = re.search(end_pat, rest, re.M)
    return rest[:e.start()] if e else rest

def union_of_phase_footprints():
    """UNION = the first cell of every table row in each phase file's '## 2. File footprint'
    section, minus the rows whose action cell says NOT TOUCHED."""
    union = set()
    for ph in PHASES:
        text = (PLAN_DIR / ph).read_text(encoding="utf-8")
        sec = section(text, r"^## 2\. File footprint.*$", r"^## 3\.")
        for line in sec.splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 2:
                continue
            path, action = cells[0].strip("`").strip(), cells[1]
            if not path or path.startswith("---"):
                continue
            if "NOT TOUCHED" in action:
                continue
            if not re.match(r"^[\w./-]+\.(py|md|sh|sql|sha256|json|txt)$", path):
                continue
            union.add(path)
    return union

def declared_set():
    """DECLARED = phase5-plan.md T5.5's EXPLICIT declared set (the /tmp/declared_paths.txt
    heredoc body) - the set G5.5's comm -23 compares the release diff against."""
    text = (PLAN_DIR / "phase5-plan.md").read_text(encoding="utf-8")
    m = re.search(r"cat > /tmp/declared_paths\.txt <<'EOF'\n(.*?)\nEOF", text, re.S)
    if not m:
        sys.exit("FATAL: declared-set heredoc not found in phase5-plan.md T5.5")
    return {l.strip() for l in m.group(1).splitlines() if l.strip()}

u = union_of_phase_footprints()
d = declared_set()
print("DECLARED:", len(d), "| UNION:", len(u))
print("UNION MINUS DECLARED:", sorted(u - d))
print("DECLARED MINUS UNION:", sorted(d - u))
ok = (u - d) == set() and (d - u) == set()
print("BOTH DIRECTIONS EMPTY:", ok)
sys.exit(0 if ok else 1)
PY
```

**Its output (verbatim):**

```text
DECLARED: 33 | UNION: 33
UNION MINUS DECLARED: []
DECLARED MINUS UNION: []
BOTH DIRECTIONS EMPTY: True
```

⚠️ **REVISION 12a (AMD-XR-65):** re-run against the **33**-path set with the widened `.sh` filter; the revision-10 recording (`DECLARED: 30 | UNION: 30`) is superseded by this value.

⚠️ **REVISION 11 (R11-1) — the CONTAINMENT output is re-recorded alongside the union output.** The lane-only comparison (the SAME command as Phase 5's §4 G5.5 block and its §7 gate row) yields exactly the **30** declared paths ⇒ the **leak list is EMPTY**; the **declared set is UNCHANGED at 30** and the union check is **UNCHANGED** (`DECLARED: 30 | UNION: 30`, both directions empty). The full verbatim re-run is in §14.7 below.
**The three copies of the declared set (all 30 paths; where they are copies, they are byte-identical):**
- this overview's §2.3 "declared list, verbatim" block;
- the ledger's **XR-C-30** block (byte-identical to this overview's — the §14 self-check proves the block is present in the body);
- `phase5-plan.md` §3.5's `/tmp/declared_paths.txt` filter (the **flat sorted** form the gate compares against — the R10-1 path `tests/unit/tools/fixtures/module_level_inputs_c_base.json` sits **after `tests/unit/services/test_room_delivery.py`** and **before `tests/unit/tools/test_instance_auto_join.py`**).

```text
DECLARED LIST (plan-overview.md §2.3 block == component-checklist.md XR-C-30): 30 paths
UNION OF THE FIVE PHASES' FOOTPRINTS (§2 tables, minus the deliberate README.md exclusion): 30 paths
UNION MINUS DECLARED: []          DECLARED MINUS UNION: []
CONTAINMENT-RISK GROUP (outside the room/ari-room area): 10 rows in the §2.3 table — 9 in the
  block's OUTSIDE group + the seal map (listed under TESTS). All 10 are now covered by the block.
BY KIND: 10 daemon/ source paths · 1 record-only migration · 3 prompt surfaces ·
  1 manifest · 1 operator guideline · 14 test files  (= 30)
```

---

### §14.5 Revision 9b (2026-12-04) — the approver's iteration-003 fixes to the RECORD files (design frozen)

**Posture:** the approver returned **4 blocking issues, ZERO design defects**; the developer was already implementing and the leader injected the four corrections into the implementation — this pass makes the **plan artifact agree with them**. **The five phase files are FROZEN** (a sibling revised them); this pass edits **EXACTLY three** files — `plan-overview.md`, `decisions.md`, `component-checklist.md` — and touches **no source file** and makes **no commit**. **0 ids renumbered, 0 retired, 0 amendments appended** (the revision-8a/8b precedent: a record-file correction does not mint an amendment id). **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`, base `0f63e145d`). **Harness discipline (§8.6):** no full-worktree copy, no `git init`, no pytest — `python3` only.

| # | Item | Disposition | Evidence |
|---|------|-------------|----------|
| **R9-1 (a)** | the declared set omitted `tests/unit/tools/test_room_default_system_room.py` (Phase 4's CREATE, run by G4.6) ⇒ G5.5's `comm -23` printed it as an undeclared **LEAK** on a correct tree while G4.6 required it — **mutually unsatisfiable** | **Fixed** — the path is in **all three** copies (this overview's §2.3 CREATED table **and** verbatim block, the ledger's **XR-C-30** re-copied **byte-identically**, and the sibling's `phase5-plan.md` §3.5 flat filter). Counts: **CREATED 3→4**, **total 28→29**, **test files 12→13** | §2.3; `XR-C-30`; `phase5-plan.md` §3.5 |
| **R9-1 (b)** | §8.2's and §8.3's **G4.6** rows carried the stale **two-file** pytest command while the body's G4.6 is **three-file** | **Fixed** — both rows carry the **three-file** command and say **explicitly** that the leg was **NOT re-executed** (harness §8.6 forbids pytest; the third file is lane-CREATED and absent from the base and the substituted tree) ⇒ the verdict stays **FAIL (here)** and the leg is **operator-run** against the implemented tree | ledger §8.2 / §8.3 / §8.4 |
| **R9-1 (c)** | the recorded `UNION MINUS DECLARED: []` was **false and non-reproducing** | **Fixed** — the check is **re-runnable**, asserts **BOTH** directions, and its script is recorded verbatim (byte-identically in the ledger's §9.1). Output: `DECLARED: 29`, `UNION: 29`, `UNION MINUS DECLARED: []`, `DECLARED MINUS UNION: []`, `BOTH DIRECTIONS EMPTY: True` | §14.2 above; ledger §9.1 |
| **C-1** | `decisions.md` asserted **E1 as live truth** in three cells | **Fixed** — re-spelled to **E6/E7** (4 ACTIVE `ari_room` rows, no index ⇒ the guarded creation is MANDATORY; AMD-XR-22 supersedes E1) | `decisions.md` D-XR-5 / D-XR-14 / §6 Q-XR-7 |
| **C-2** | `decisions.md`'s **D-XR-13** row carried the pre-widening **two-line** guideline list | **Fixed** — the row now carries the **SEVENTEEN**-line list (AMD-XR-27) | `decisions.md` D-XR-13 |
| **C-3** | the stale B2 anchor `:374-409` (the true range is `:370-409`) | **Fixed** in **six** places — `decisions.md` (the anchor-ledger row, D-XR-8's decision cell, D-XR-8's evidence cell, AMD-XR-20's record) and this overview (§3's D-XR-8 mirror, §11's anchor-ledger line) | `decisions.md` §0.4 / D-XR-8 / AMD-XR-20; §3 / §11 |
| **C-4** | this overview attributed the **B2 deletion** to Phase 4 / T4.1 | **Fixed** — the deletion is **Phase 2's T2.12** (S6) in §2.1, §2.3, §5 and §6.1; Phase 4's gate range is corrected to **G4.1–G4.9** | §2.1 / §2.3 / §5 / §6.1; ledger §7 |
| **C-5** | this overview's green-unmodified list claimed **`:243`** | **Fixed** — the **three** auto-join supersessions (`:243` Phase 3, `:280` Phase 2, `:306` Phase 1) are carved out of §2.3's list **and** of §8's criterion 20, and `:506`'s coincidental green is disclosed | §2.3 + §8; `XR-C-94` re-copied |
| **C-6** | **AC5.17**'s element order (structural truth → kind-only widening → P-close qualification) was not mirrored here | **Fixed** — §3's D-XR-12 mirror now carries all three in AC5.17's order | §3 |
| **C-7** | the ledger's §8.2 intro enumerated **14** not-executed gates, omitting **G4.9** | **Fixed** — G4.9 added ⇒ **15** | ledger §8.2 |
| **C-8** | the freeze fingerprint `404eb815…` matched **neither** the current ledger sha256 **nor** its git blob | **Fixed** — replaced with the set's **true, re-runnable** fingerprint (see §14.4), computed over the **seven** plan-set files **other than this one** (a self-referential digest is not computable) | §14.4 |
| **C-9** | §10's census read **53** gates / **323** defining ids — the harvest regex was **blind** to the letter-suffixed sub-gates (G5.8a / G5.8b / G5.9b / G5.9c) | **Fixed** — the regex now accepts the letter suffix on the G/T/R/AC branches ⇒ **57** gates / **327** defining ids at revision 9b (**329** after revision 10's two `R-XR` ids — **R-XR-45** / **R-XR-46**), **0 duplicates** | §10 |
| **C-10** | **XR-C-78**'s directed re-copy was disclosed as NOT executed (the superseded AC line was preserved to hold §14 at 98/98) | **Fixed** — **XR-C-78** is **re-copied from the current body** (the operative **AC3.1–AC3.23** line) and the preserved copy is **RETIRED**; §14 holds at **98 / 98, True** | `XR-C-78`; §14.4 |
| **C-11** | the release cut is outside the five phases **BY DESIGN** and no version-bump script / stage-freshness guard / tag-refspec rule is anchored anywhere in the set | **Fixed** — this overview states it in **one** place (§13's release-cut bullet) and cross-references the sibling's `phase5-plan.md` §1 item 7 | §13 |
| **C-12** | the ledger's **XR-C-76** and **XR-C-94** blocks had drifted from the body (the sibling's phase-3 revision changed the site-2 coercion; §8's criterion 20 changed here) | **Fixed** — both blocks are **re-copied** from the current body; the §14 self-check is **98 / 98, True** | `XR-C-76`; `XR-C-94` |

**The full per-item disposition on the ledger side is `component-checklist.md` §9.1's "Revision 9b … per-item disposition" table.**

### §14.3 Scratch-lifecycle rule (revision 5c)

**Plan-authoring rule:** Any gate re-execution uses the scoped-copy harness of `component-checklist.md` §8.6 — never a full-worktree copy; git-aware gates are operator-run.


---

### §14.4 Revision 8c — the approver's iteration-002 fixes to the overview (design frozen)

**Posture:** the approver REJECTED with **20 blocking issues, ZERO design defects**; all four workers re-verified the design sound. **The design stays frozen.** This pass edits EXACTLY two files — `plan-overview.md` and `decisions.md` — and touches no source, no phase file, no ledger (the revision-8c ledger freeze was `404eb815…`, which proved to be **neither** the ledger's sha256 nor its git blob ⇒ **superseded by revision 9b**, which DOES edit the ledger), no commit. **0 ids renumbered, 0 retired, 0 amendments appended** (revisions 8a/8b set the precedent: iteration-002 corrections to body/ledger text do not mint amendment ids). ⚠️ **Iteration cap: 2 of 3 used — iteration 003 is the LAST.**

| # | Item | Disposition | Evidence |
|---|------|-------------|----------|
| **A1** | §10 check-1's defining-id harvest read only table rows ⇒ **0 of the 47 TASK ids** (minted as headings) | **Fixed** — the harvest now includes the `^#+ *T[1-5]\.[0-9]+[a-z]?` heading form; the current-tree counts are restated (**323** definitions: T 47 · G 53 · AC 81 · R-XR 44 · R<ph> 0 · XR-C 98; **0 duplicates**) | §10 check 1 + its 1b command |
| **A2** | §10's KEYED-CITATION check was **VACUOUS** (non-bold pattern matched 0 rows in all six files) | **Fixed** — bold-tolerant; the §3 navigation mirror is matched and explicitly exempted; a **POSITIVE CONTROL** prints the matched-row count and fails on an all-zero result | §10's keyed-citation command |
| **A3** | §10's definition-file-set expectation ("decisions.md only") contradicted its own output (19 mirror rows + 4 ledger quotes) | **Fixed** — the truth is stated (88 decisions.md definitions + 19 §3 mirror rows + 4 ledger verbatim quotes) and the two adjacent commands agree | §10's definition-file-set + keyed-citation commands |
| **B4** | Q-XR-14 was listed **TWICE** (15 bullets for 14 questions); the second was a fused bullet carrying table cells (3 pipes, 1202 chars) | **Fixed** — the malformed bullet is **DELETED**; §10's fusion check is extended to bullet lines whose pipes are OUTSIDE backtick-quoted shell spans | §13 (one Q-XR-14 bullet); §10 check 3 |
| **B5** | §5's AC range said AC3.1–AC3.19; actual **AC3.1–AC3.23** (AC3.20–23 cited nowhere outside `phase3-plan.md`) | **Fixed** — the range is corrected and the four ids are cited in `decisions.md` §7's addendum and in §5's line; the frozen ledger's XR-C-78 quote of the superseded line is preserved VERBATIM below so the §14 gate stays byte-identical | `decisions.md` §7 addendum; the superseded-line block below |
| **B6** | §7's Authority paragraph carried three stale ranges | **Fixed** — **D1–D18** · **Q-XR-1…Q-XR-14** · **AMD-XR-1…AMD-XR-63** | line 7 |
| **B7** | §14.2's recorded §14.1 re-run showed phase4 **8** / phase5 **13** | **Fixed** — replaced with the CURRENT output (phase4 **9** / phase5 **14**) and the census stated as **57 gates + G0.1** | §14.2's re-run block |
| **Q-XR-7 fold** | `decisions.md` §6's prose enumeration skipped Q-XR-7 | **Fixed** — Q-XR-7 (the lane-internal index-ordering trade-off) is included | `decisions.md` §6 |
| **§14.1 pointer fold** | §14.1 pointed at ledger §9.1 for the self-check script; it lives in §8.1 | **Fixed** — pointer corrected | §14.1 |
| **R<ph> fold** | `R<phase>.<n>` declared but empty (both regex branches inert) | **Stated** — no phase-level risk ids exist today; the namespace and its harvest branch are kept for the future | §10 check 1 |
| **Check-4 fold** | §10 check 4 is a manual review aid dominated by section numbers | **Stated** — labelled MANUAL REVIEW AID, not a mechanised check | §10 check 4 |
| **G17 fold** | the brief cited `:514` for the overview's pre-widening 13-line guideline list | **Recorded: the overview half is ALREADY CORRECT** — `plan-overview.md:98` (the §2.3 guideline row) already carries all **SEVENTEEN** lines (`:4,:11,:37,:52,:64,:78,:80,:81,:83,:169,:171,:172,:205,:210,:214,:229,:231`), anchored by the ledger's XR-C-72 block; **no** pre-widening 13-line list remains in this overview | line 98; XR-C-72 |
| **N-6/N-7 fold** | `technical-analysis.md` carried the pre-D2/D4/D5 footprint and the withdrawn U-5 statement | **Verified + cross-referenced** — Worker A's ANNOTATION-ONLY header covers both; the tail hashes to `2b1e8a23…` | §11 research insights |
| **python3 fold** | `python` used in a gate command | **Fixed** — the single occurrence (§9's base-side pytest command) is `python3`; `decisions.md` has **none** | §9's derivation command |

**The superseded line — RETIRED (revision 9b).** The revision-8c pass preserved this exact string in the body **only** to keep the then-frozen ledger's **XR-C-78** block byte-identical, and disclosed that it had **not** executed the directed re-copy. ⚠️ **REVISION 9b: the directed re-copy has NOW been executed** — **XR-C-78** quotes the **operative** §5 line (**AC3.1–AC3.23**) and this preserved copy is **RETIRED** (the body has moved on, so the re-copy is possible). The §14 self-check still prints `LEDGER BLOCKS CHECKED: 98` / `ALL BLOCKS PRESENT IN BODY: True`. The retired string was:

```text
**The acceptance-criteria ids the body mints:** Phase 1 → **AC1.1–AC1.14** · Phase 2 → **AC2.1–AC2.13** · Phase 3 → **AC3.1–AC3.19** · Phase 4 → **AC4.1–AC4.12** · Phase 5 → **AC5.1–AC5.19**.
```

✅ **RESOLVED in revision 9b:** XR-C-78's block is **re-copied from the current body** (the operative **AC3.1–AC3.23** line) and the preserved copy above is **retired**. **This pass DOES touch the ledger** — the revision-8c ledger freeze is **superseded**: the freeze fingerprint `404eb815…` matched **neither** the current `component-checklist.md` sha256 **nor** its git blob, so it was **not** a true fingerprint. It is replaced by the set's **true, re-runnable** fingerprint — first computed at revision 9b as **`74a5af09…`** and **re-computed over the FINAL bytes at revision 12** (the value the command below prints; a self-referential hash is not computable, so this file states the value and is excluded from its own digest):

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
sha256sum decisions.md phase1-plan.md phase2-plan.md phase3-plan.md phase4-plan.md phase5-plan.md component-checklist.md | sha256sum
# => 1e74ad8ae19b81db15ea58eb9d587cfbd78b0af10a63715a26718dbfc0948fec   (revision 12a — the POST-FREEZE addendum, RECOMPUTED over the CORRECTED bytes; the revision-12 FROZEN value was b2dad222e45d051938422ea77723470dc7c95489b3f5d7e3071ebf2088110876; the revision-9b value was 74a5af09f7044073edbbb639c8f0ec0231f10be85d39e56c996e248d107ad159)
```

### §14.6 Revision 10 (2026-12-04) — the POST-IMPLEMENTATION consistency pass (the design is unchanged)

**Posture:** the implementation has **LANDED** — the worktree HEAD is `391be635c` (**HISTORICAL** — the lane was later rebased onto `9a08a2c10`; see §14.10) (five phase commits on the plan's declared BASE `0f63e145d`). This pass makes the **plan artifact match the code**: two amendments, **no design change**, **no behaviour specification**. **Five files** are edited (`plan-overview.md` · `component-checklist.md` · `phase5-plan.md` · `phase4-plan.md` · `decisions.md`); **no source file** is touched and **no commit** is made. **0 ids renumbered, 0 retired, 0 amendments appended** (the revision-8a/8b/9b precedent: a record-file correction to match the landed implementation does not mint an amendment id). **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`, HEAD `391be635c`, plan BASE `0f63e145d`). **Harness discipline (§8.6):** no full-worktree copy, no `git init`, no pytest — `python3` only.

| # | Item | Disposition | Evidence |
|---|------|-------------|----------|
| **R10-1 (a)** | the declared set omitted `tests/unit/tools/fixtures/module_level_inputs_c_base.json` — Phase 4's **T4.3 invalidates** it (the three `room_id` inputs become OPTIONAL ⇒ the fixture's `room` factory entry pins a stale agent-visible schema) and the repo's own precedent requires regenerating it in the **SAME COMMIT** as the schema change ⇒ the file is in the release diff ⇒ G5.5's `comm -23` reads it as an undeclared **LEAK** on a correct tree | **Fixed (the developer's ruling, ACCEPTED by the leader)** — the path is in **all three** copies (this overview's §2.3 TESTS prose **and** verbatim block, the ledger's **XR-C-30** re-copied **byte-identically**, and `phase5-plan.md` §3.5's flat filter), and in **Phase 4's own §2 footprint** (the owning phase — T4.3 is what invalidates it). Counts: **total 29→30**, **TESTS group 10→11**, **test files 13→14** | §2.3; `XR-C-30`; `phase5-plan.md` §3.5; `phase4-plan.md` §2 |
| **R10-1 (b)** | the **sub-count convention** for the by-kind breakdown was unstated | **Stated and fixed** — the convention is **"test files 13 → 14"**: the fixture is counted as a **TEST FILE** (it lives under `tests/`), so the by-kind list keeps its **six** kinds and no new kind-bucket is introduced. Every copy of the counts (this overview's §2.3, the ledger's §9.1) uses this convention | §2.3; ledger §9.1 |
| **R10-1 (c)** | the recorded union-check output was **29/29** | **Re-run and re-recorded** at **30/30** with **both directions empty**; the re-runnable script (in §14.2 and byte-identically in the ledger's §9.1) is unchanged | §14.2; ledger §9.1 |
| **R10-2 (a)** | the **E2** and **E4** proof rows stated the OLD guarantee ("the target's tree root cannot decide" / "such a target cannot be a decidable authority"). The implemented `_system_room_decision_authority` resolves the target's tree root **WITHOUT** filtering the target's membership state or `agent_id` (the roster read is `active_only=False` — the plan's own **G2.12**) ⇒ the true guarantee is **"the decider is the root of the target's tree; the resolver does not re-check the target's membership state or `agent_id`"** | **Corrected (disclosure only — NO behaviour amendment; the leader ruled DISCLOSE because a dedicated security leg is ruling in parallel)** — the **E2** row (`phase5-plan.md` §3.1d-bis) and its ledger mirror **E2′** (§4.3b) now state the true guarantee, name the caller-side membership gate as the reason the constructed fixtures fail closed, and cross-reference the residual | `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (b)** | the same for the **E4** row and its ledger mirror **E4′** | **Corrected** on the same terms | `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (c)** | two residuals the true guarantee leaves: **(a)** a **LEFT** child target's still-ACTIVE tree root **can** decide; **(b)** a **non-Ari** target whose own tree root is an Ari lets that Ari root decide (constructible only where non-Ari members exist) ⚠️ **REVISION 12 (R12-2): the constructibility clause in this row is CORRECTED — see `decisions.md` §7's **R12-2** (the residual is reachable ONLY via a seeded out-of-contract roster insert; legacy per-tree rooms are **not** global/sentinel ⇒ they **never enter the D4 branch** and they **keep owner-equality**).** | **DISCLOSED as two new program risks** — **R-XR-45** (a) and **R-XR-46** (b), minted **only** in this overview's §7 (G0.1's namespace rule) and cross-referenced from the E2/E4 rows. Both fail closed in their constructible forms; the decider remains the target's **own** tree root ⇒ **no cross-tree escalation** | §7; `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (d)** | **R-XR-43** (the "Ari-only decider is transitive" disclosure) stated the old guarantee as its reason | **Corrected** — the Ari-only property is enforced by the **caller-side membership gate**, not by an `agent_id` check inside the resolver; the transitivity still holds on that reading | §7 |

**Re-run summary (the full verbatim outputs are in §14.2 above, in the ledger's §9.1, and in the worker's revision-10 report):** §14 self-check **98 / 98, ALL BLOCKS PRESENT IN BODY: True** · §8.1 census **57** (10/12/12/9/14/0) · table==verification-block **57/57** · §10's defining-id census **329** definitions / **0** duplicates (57 gates) · G0.1's five checks **CLEAN** · the "PASS with observed False" self-check **EMPTY** · the declared-set union check **both directions EMPTY** (`DECLARED: 30 | UNION: 30`, `UNION MINUS DECLARED: []` AND `DECLARED MINUS UNION: []`) with a **re-runnable** script recorded in §14.2 and in the ledger's §9.1.
### §14.7 Revision 11 (2026-12-05) — the LANE-ONLY containment re-run (the design is unchanged)

**Posture:** this is a **SCOPING** correction to the containment gate, not a design change: **0 ids renumbered, 0 retired, 0 amendments appended**. FOREIGN commit `9652bab8c` (another lane's test-hygiene fix) rode this branch mid-lane; its two own paths are **EXCLUDED** from this lane's containment, and the plan's own directory **and** the approver's own liveness pointer (`.agents/approver/`) are **INSTRUMENT STATE** — one exemption class, neither a deliverable (⚠️ **REVISION 12b (AMD-XR-67): a THIRD exemption class joins them — the tester's THREE lane-EVIDENCE files — and the declared set STAYS 33**). **The declared set is UNCHANGED at 30.** ⚠️ **REVISION 12b:** the literal lane-tip anchor `391be635c` used below is **HISTORICAL** (the lane was rebased onto `9a08a2c10`) ⇒ the LIVE gate is the **CUT-TIME form** — see §14.10. **Four files** are edited (`plan-overview.md` · `component-checklist.md` · `phase5-plan.md` · `decisions.md`); **no source file** is touched and **no commit** is made. **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`, HEAD `391be635c`, plan BASE `0f63e145d`). **Harness discipline (§8.6):** no full-worktree copy, no `git init`, no pytest — `python3` only.

**The authoritative lane-only comparison** — the SAME command in `phase5-plan.md` §4's G5.5 block and in §7's G5.5 gate row:

```bash
git diff --name-status 0f63e145d 391be635c -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver'
```

⚠️ **REVISION 12b (AMD-XR-67) — THE ABOVE IS THE **HISTORICAL** REVISION-11 FORM (the literal lane-tip anchor `391be635c` is STALE — the lane was rebased onto `9a08a2c10` — and the merge-base form would go VACUOUS after the `--no-ff` merge). The LIVE gate is the **CUT-TIME form**; the **PRE-CUT equivalent** below is valid today and non-vacuous now:**

```bash
git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
```

**Its output (verbatim):**

```text
$ git diff --name-status 0f63e145d 391be635c -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' > /tmp/changed_paths.txt
$ awk '{print $2}' /tmp/changed_paths.txt | grep -vE '^(\.agents/shared/planning/cross-tree-ari-room/|\.agents/approver/)' | sort -u > /tmp/changed_sorted.txt
$ sort -u /tmp/declared_paths.txt > /tmp/declared_sorted.txt
$ echo "--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---"
--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---
$ comm -23 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
$ echo "--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---"
--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---
$ comm -13 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
$ wc -l < /tmp/changed_sorted.txt ; wc -l < /tmp/declared_sorted.txt
30
30
```

⇒ **the leak list is EMPTY** and the informational list is EMPTY: the lane-only comparison yields exactly the **30** declared paths and NOTHING else. **DECLARED remains 30** and the union check is **UNCHANGED** (`DECLARED: 30 | UNION: 30`, `UNION MINUS DECLARED: []` AND `DECLARED MINUS UNION: []`).

⚠️ **REVISION 12b (AMD-XR-67) — THE PARAGRAPH ABOVE IS THE **HISTORICAL** REVISION-11 RECORD** (30 declared paths, the two-directory exemption). The CURRENT records are §14.10 (33 declared paths, THREE exemption classes) and the ledger's §9.1.

**Re-run summary (revision 11):** §14 self-check **98 / 98, ALL BLOCKS PRESENT IN BODY: True** · §8.1 census **57** (10/12/12/9/14/0) · table==verification-block **57/57** · §10's defining-id census **329** definitions / **0** duplicates (57 gates) · G0.1's five checks **CLEAN** · the "PASS with observed False" self-check **EMPTY** · §8.10.2's derived totals **UNCHANGED** (`COMMANDS RECORDED: 160` · `PASS: 125` · `FAIL: 32` · `OPERATOR-RUN: 3`) · the declared-set union check **both directions EMPTY** · the lane-only containment check **leaks EMPTY**.

⚠️ **REVISION 12 (W1e) — the lane range and the release cut.** The G5.5 lane range is anchored to `391be635c`; the release cut **REPLAYS the five commits** onto the fresh `origin/latest` (**dropping `9652bab8c`**), and the giter **re-runs containment against the new range** with the **same declared list** and the **same exclusions** — the two foreign test files disappear with the dropped commit, so the exclusion pathspecs become **no-ops, kept for honesty**. ⚠️ **REVISION 12b (AMD-XR-67) — THIS NOTE IS **SUPERSEDED** ON TWO POINTS.** (a) The range is **NOT** `origin/latest..HEAD`: after the `--no-ff` merge that range is **VACUOUS** (`merge-base(origin/latest, HEAD) == HEAD` ⇒ an empty diff ⇒ an empty leak list that proves nothing). The live gate is the **CUT-TIME form** `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — `<PRE_CUT_TIP>` = the `origin/latest` tip the giter **RECORDS at cut time**, `<TAG_OR_HEAD>` = the **integration tip M**; both are substituted and **REPORTED with the result**. (b) The declared list is **33**, not 30, and the exclusion set is **seven** pathspecs (the two foreign paths + the plan dir + the approver pointer + the three lane-EVIDENCE files). The **PRE-CUT equivalent** — valid today, non-vacuous now — is `git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` ⇒ **36 changed paths before the three evidence exclusions, 33 after**.

### §14.8 Revision 12 (2026-12-05) — the FINAL FREEZE (rev 12 = FROZEN for release <tag TBD>)

**Posture:** the code review returned **APPROVE WITH NOTES (0 blocking)** and the security leg returned **PASS WITH
DISCLOSED RESIDUALS** ⇒ the **design is settled**. This pass makes the plan artifact **agree with the code at its
final bytes** (worktree HEAD `391be635c` — **HISTORICAL**, the lane was later rebased onto `9a08a2c10`; plan BASE `0f63e145d`) and then **FREEZES** the set. **Five files** are
edited (`plan-overview.md` · `phase3-plan.md` · `phase5-plan.md` · `component-checklist.md` · `decisions.md`); **no
source file** is touched and **no commit** is made. **0 ids renumbered, 0 retired; 1 amendment appended**
(`AMD-XR-64`). **No `XR-C` row was added** ⇒ the §14 self-check still reads **98**; **no gate was added** ⇒ the census
stays **57**; **the declared set stays 30**. **AFTER THIS PASS, NO FURTHER PLAN EDITS** unless the leader says so. ⚠️ **REVISION 12a (2026-12-05): the leader authorized ONE post-freeze addendum — §14.9 below; the fingerprint in this section is superseded by §14.9's re-computed value.**

**The FREEZE FINGERPRINT** — the set's **true, re-runnable** digest, computed over the **FINAL bytes** of the
**seven** plan-set files **other than this one** (a self-referential digest is not computable: this file states the
value, so it is excluded from its own digest — the same exclusion, and the same reason, as §14.4):

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
sha256sum decisions.md phase1-plan.md phase2-plan.md phase3-plan.md phase4-plan.md phase5-plan.md component-checklist.md | sha256sum
# => 1e74ad8ae19b81db15ea58eb9d587cfbd78b0af10a63715a26718dbfc0948fec   (revision 12a — RECOMPUTED after the post-freeze addendum, over the CORRECTED bytes; the revision-12 FROZEN value was b2dad222e45d051938422ea77723470dc7c95489b3f5d7e3071ebf2088110876)
```

**The re-run against the FINAL bytes — VERBATIM:**

```text
$ §14 self-check (ledger <-> body agreement)
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True

$ §8.1 census + table == verification block
phase1-plan.md -> 10 gates with an authoritative command
phase2-plan.md -> 12 gates with an authoritative command
phase3-plan.md -> 12 gates with an authoritative command
phase4-plan.md -> 9 gates with an authoritative command
phase5-plan.md -> 14 gates with an authoritative command
plan-overview.md -> 0 gates with an authoritative command
CENSUS: 57 (10/12/12/9/14/0)
TABLE == VERIFICATION BLOCK: 57/57

$ G0.1 — the plan-set integrity gate (all five checks)
--- end 1b duplicates (EMPTY = pass) ---
--- harvested defining-id count ---
329
KEYED-CITATION ROWS MATCHED: 19 (§3 navigation mirror: 19, keyed citations carrying a ref: 0)
--- end keyed-citation (violation lines above = defects) ---
D-XR unresolved:
Q-XR unresolved:
AMD-XR unresolved:
R-XR unresolved:
XR-C unresolved:
--- end 2 (EMPTY lists = all resolve) ---
--- end N.x (EMPTY = all resolve) ---
--- end 3 (EMPTY = no fused rows) ---
D-XR/Q-XR/AMD-XR definition-shaped row census:
      4 component-checklist.md
     89 decisions.md
     19 plan-overview.md

$ the "PASS with observed False" self-check (ledger §8.10.1)
(no violations printed above = EMPTY)
exit=0

$ G5.5 — the lane-scoped containment check (revision 11 form)
--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---
--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---
30
30

$ the declared-set union check
DECLARED: 30 | UNION: 30
UNION MINUS DECLARED: []
DECLARED MINUS UNION: []
BOTH DIRECTIONS EMPTY: True
exit=0

$ §8.10.2 — the DERIVED totals
COMMANDS RECORDED: 160
GATE IDS: 57
PASS: 125
FAIL: 32
OPERATOR-RUN: 3
```

**The FREEZE statement:** the plan set is **FROZEN** for release **<tag TBD>** at this fingerprint. Any later change
to the set **breaks** the fingerprint ⇒ the next reader re-runs the command above, sees a different value, and knows
the set has moved.

### §14.9 Revision 12a (2026-12-05) — the POST-FREEZE ADDENDUM (the tester's pack re-stamp; leader-authorized)

**Posture:** the tester's functional gate **PASSED (NET-NEW = ∅)** but the two room packs failed their **SLICING PROOF** —
purely because the lane added/removed tests. The tester re-stamps `EXPECTED_NODES` (pack a1a **119 → 122** at `:58`; pack
a1b **161 → 160** at `:62` — the **−1** is the legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip`)
plus `.agents/tester/PACKS.md` rows **323 / 337**, as ONE commit (`test(packs): re-stamp room pack node counts (cross-tree
Ari room lane)`). **The leader authorized this ONE post-freeze addendum — the ONLY edit to the frozen set.** **Four files**
are edited (`plan-overview.md` · `component-checklist.md` · `phase5-plan.md` · `decisions.md`); **no source file** is
touched and **no commit** is made. **0 ids renumbered, 0 retired; 1 amendment appended (`AMD-XR-65`).** **No `XR-C` row was
added** ⇒ the §14 self-check still reads **98**; **no gate was added** ⇒ the census stays **57**; **the declared set grows
30 → 33** in **all four copies**. **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`;
the plan BASE stays `0f63e145d`; the tester's re-stamp commit is PENDING in the worktree at re-run time, so the containment
re-run materializes the diff against the WORKTREE state — the same set the commit carries). **Harness discipline (§8.6):**
no full-worktree copy, no `git init`, no pytest — `python3` only.

**The by-kind breakdown (the SEVEN kinds — stated in every copy):** **10** daemon source · **1** migration · **3** prompt
surfaces · **1** manifest · **1** guideline · **16** test files (**14** + the two room packs, which live under `test/`) ·
**1** test registration (`PACKS.md`, the pack ledger) = **33**.

| # | Item | Disposition | Evidence |
|---|------|-------------|----------|
| **12a-1** | the declared set 30 → 33 | the three entries are in **all four copies** — this overview's §2.3 (the mini-table **and** the verbatim block), the ledger's **XR-C-30** (re-copied **byte-identically**), `phase5-plan.md` §3.5's flat filter, and **Phase 5's own §2 footprint** (the owning phase) | §2.3; `XR-C-30`; `phase5-plan.md` §3.5 + §2; `AMD-XR-65` |
| **12a-2** | the **union filter widened to `.sh`** | the union script's extension regex accepts `.sh` (the packs are shell scripts under `test/packs/`) — the same discipline as revision 9b's harvest-regex fix; the script stays **byte-identical** in §14.2 and the ledger's §9.1; the re-run reads **33 = 33, both directions EMPTY** | §14.2; ledger §9.1 |
| **12a-3** | the **fingerprint recomputed** | the revision-12 FROZEN value `b2dad222…` is **SUPERSEDED** by the value below (a digest cannot be patched in place; the old value is retained in the record) | §14.4 + this section |
| **12a-4** | the **four release-note fragments** | (a) the **protected-target refutation** — no room-surface protection concept exists (`grep -c protect`: `room_delivery.py` **0**, `room.py` **0**; `instance_ops.py` **106**, destructive acts only) ⇒ a cross-tree @-mention **DOES** wake a protected idle/waiting instance — **DISCLOSED, an Emperor item**; (b) the **D4 token nuance** — a non-Ari root holding a membership row is refused **`not-the-owner`** (the membership gate is structural, no agent-id conjunct), **not** `not-a-member`; both refuse with **zero state change**; (c) the **dual-side verdict** — `tests/unit` **31,798 vs 31,698** nodes; **COMMON 249 reds**; **BASE-only 204** (archive artefacts); **HEAD-only 6** (3 flaky, 3 out-of-lane with empty diffs); all five red families base-attributable **by execution**; (d) the two **base-inherited seal-gate FAILs** — the **G5.4 duty leg** and the **G5.9 seal leg** — carried as the **front door's ceremony decision** | `phase5-plan.md` T5.6's fragment block |

**A fusion-fix disclosure (this pass's own correction):** the FIRST fingerprint computation of this pass preceded a G0.1
re-run that flagged TWO literal pipes inside new table cells (`decisions.md`'s **AMD-XR-65** and **R12a-2** rows carried
an unescaped `33 \| UNION: 33`-shaped cell). The pipes are **escaped**, the fusion check re-runs **CLEAN**, and the
fingerprint below is computed over the **CORRECTED** bytes; the interim value was never recorded anywhere as
authoritative.

**The FREEZE FINGERPRINT — RECOMPUTED:**

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
sha256sum decisions.md phase1-plan.md phase2-plan.md phase3-plan.md phase4-plan.md phase5-plan.md component-checklist.md | sha256sum
# => 1e74ad8ae19b81db15ea58eb9d587cfbd78b0af10a63715a26718dbfc0948fec   (revision 12a — the post-freeze addendum; the revision-12 FROZEN value was b2dad222e45d051938422ea77723470dc7c95489b3f5d7e3071ebf2088110876)
```

**The re-run against the FINAL bytes — VERBATIM:**

```text
$ §14 self-check (ledger <-> body agreement)
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True

$ §8.1 census + table == verification block
phase1-plan.md -> 10 gates with an authoritative command
phase2-plan.md -> 12 gates with an authoritative command
phase3-plan.md -> 12 gates with an authoritative command
phase4-plan.md -> 9 gates with an authoritative command
phase5-plan.md -> 14 gates with an authoritative command
plan-overview.md -> 0 gates with an authoritative command
CENSUS: 57 (10/12/12/9/14/0)
TABLE == VERIFICATION BLOCK: 57/57

$ G0.1 — the plan-set integrity gate (all five checks)
--- end 1b duplicates (EMPTY = pass) ---
--- harvested defining-id count ---
329
KEYED-CITATION ROWS MATCHED: 19 (§3 navigation mirror: 19, keyed citations carrying a ref: 0)
--- end keyed-citation (violation lines above = defects) ---
--- end 2 (EMPTY lists = all resolve) ---
--- end N.x (EMPTY = all resolve) ---
--- end 3 (EMPTY = no fused rows) ---
D-XR/Q-XR/AMD-XR definition-shaped row census:
      4 component-checklist.md
     90 decisions.md
     19 plan-overview.md

$ the "PASS with observed False" self-check (ledger §8.10.1)
(no violations printed above = EMPTY)
exit=0

$ G5.5 — the lane-scoped containment check (revision 12a form)
--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---
--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---
33
33

$ the declared-set union check
DECLARED: 33 | UNION: 33
UNION MINUS DECLARED: []
DECLARED MINUS UNION: []
BOTH DIRECTIONS EMPTY: True
exit=0
```

**The FREEZE statement (revision 12a):** the plan set is **FROZEN** for release **<tag TBD>** at the **recomputed**
fingerprint above. The revision-12 value (`b2dad222…`) is retained in the record as the pre-addendum freeze; any reader
holding it re-runs the command, sees **`1e74ad8a…`**, and knows the set moved BY THIS ADDENDUM — the leader-authorized
exception, recorded here.

### §14.10 Revision 12b (2026-12-05) — the SECOND POST-FREEZE ADDENDUM (the release cut's pre-flight; leader-authorized)

**Posture:** the release cut's pre-flight found `origin/latest` moved to **`780d467e6`** (v0.32.24, another lane) and stopped; the giter measured **ZERO overlap** between the 13 new upstream files and this lane's commits ⇒ the fresh replay is conflict-free and the manifest needs no re-generation. **Slot derived: next free = v0.32.25** (v0.32.24 pushed AND staged ⇒ consumed). This pass is the **SECOND** leader-authorized post-freeze addendum (§14.9 was the first). **Four files** are edited (`plan-overview.md` · `component-checklist.md` · `phase5-plan.md` · `decisions.md`); **no source file** is touched and **no commit** is made. **0 gate ids, 0 ACs, 0 tasks** added or removed ⇒ the census stays **57** and the ledger stays **98**; **1 amendment appended** (`AMD-XR-67`); **THE DECLARED SET STAYS 33**. **Worktree:** `/home/nea/ensemble-src-wt-xtree-ari-room` (branch `feature/cross-tree-ari-room`, HEAD `d8b749b61`, plan BASE `0f63e145d`, the recorded merge-base `9a08a2c10`). **Harness discipline (§8.6):** no full-worktree copy, no `git init`, no pytest — `python3` only.

| # | Item | Disposition | Evidence |
|---|------|-------------|----------|
| **12b-1** | the **third exemption class** | the tester's THREE lane-EVIDENCE files are EXEMPT (lane documentation/evidence, never feature paths) ⇒ **the declared set STAYS 33**; the three join the G5.5 exclusion pathspecs | §2.3; `XR-C-30`; `XR-C-84`; `phase5-plan.md` §3.5/§4/§7; `AMD-XR-67` |
| **12b-2** | the **gate restated as the CUT-TIME form** | the literal lane-tip anchor `391be635c` is **STALE** and the merge-base form would go **VACUOUS** after the `--no-ff` merge ⇒ two SUBSTITUTION TOKENS, substituted and REPORTED by the giter; the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` reads **36 before the three evidence exclusions, 33 after** | `phase5-plan.md` §3.5/§4/§7; `XR-C-84`; §14.10 below |
| **12b-3** | the **cut mechanics, as facts** | **M** = the `--no-ff` integration-tip MERGE sha; **B** = the post-tip 4-file version bump on M; the ANNOTATED tag sits **AT B**; the stage worktree is **G3-protected**; the slot stays **`<tag TBD — derived at cut time>`** (derivation at this moment = **v0.32.25**) | §13's release-cut bullet; `decisions.md` §7's revision-12b addendum |
| **12b-4** | the **fingerprint recomputed** + the **eight re-runs** | the revision-12a freeze value is **SUPERSEDED** by the value below (a digest cannot be patched in place; the old value stays recorded as history); all eight checks re-run on the final bytes | §14.4 + this section; the ledger's §9.1 |

#### ITEM 1 — THE LANE EVIDENCE IS EXEMPT **BY CLASS**, NOT DECLARED

The tester's three evidence files exist **only in the MAIN checkout** (`/home/nea/ensemble-src/.agents/tester/…` — the file tools are bounded to the project main dir; anomaly `5c0b53f4`), are **UNTRACKED** and **NOT gitignored**:

```text
.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md
.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md
.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md
```

The repo tracks **2574 RESULTS + 498 LESSONS** files ⇒ evidence belongs in the repo, and **the giter copies these three into the lane worktree and commits them with this amendment**. ⇒ they join the **EXEMPTION class** (like the plan dir and the approver dir): **lane documentation/evidence, NOT feature paths** ⇒ **THE DECLARED SET STAYS 33** (the feature paths). The exemption statement now names the three evidence paths **explicitly** at every site the planning-dir exemption is stated — `phase5-plan.md` §4's G5.5 block **and** §3.5, this overview's §2.3 note, the ledger's coverage/exemption text, and the **XR-C-30** / **XR-C-84** bodies **and** indexes — and the three join the G5.5 exclusion pathspecs.

#### ITEM 2 — G5.5 IS VALID AND NON-VACUOUS AT CUT TIME

The lane's base moves **twice more** (a replay onto the fresh `origin/latest` + a `--no-ff` merge commit), so the literal **`391be635c`** anchor is **stale** and the **merge-base form goes vacuous AFTER the merge** (`merge-base(origin/latest, HEAD) == HEAD` then ⇒ an empty diff ⇒ an empty leak list that proves nothing — the R1 vacuity class, one level up). The gate is therefore the **cut-time form**:

```bash
git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
```

against the **33-entry** declared list, where **`<PRE_CUT_TIP>` is the `origin/latest` tip the giter RECORDS at cut time** and **`<TAG_OR_HEAD>` is the integration tip M**. ⚠️ **The two tokens are SUBSTITUTION TOKENS, NOT shell syntax** — the giter substitutes them and **REPORTS both substituted shas with the result**; **no plan-held sha may stand in for either token** (a placeholder that can be satisfied vacuously is forbidden). ⚠️ **`<TAG_OR_HEAD>` = M, the INTEGRATION TIP**: the post-tip version-BUMP commit B (the house 4-file version convention) is **not** part of the lane's feature footprint — including it would report `daemon/__init__.py`, `pyproject.toml`, `tests/test_api.py` and `uv.lock` as **FOUR false leaks**, the R1 false-leak class verbatim.

A **PRE-CUT equivalent** — **valid today and non-vacuous now** — is kept alongside it, against the **recorded merge-base `9a08a2c10`** (the `origin/latest` tip at this lane's rebase point ⇒ the diff is this lane's own commits only):

```bash
git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
```

⇒ **its EXPECTED OUTPUT: 36 changed paths BEFORE the three evidence exclusions, 33 after** (the three evidence files land with the giter's copy + commit). TODAY, before that copy, the same command reads **33 = 33, LEAKS EMPTY** (the measured re-run below).

#### ITEM 3 — THE CUT MECHANICS, AS FACTS

- **Landing form:** the lane's commits are **REPLAYED** onto the fresh `origin/latest`, then merged **`--no-ff`** ⇒ **M = the integration-tip MERGE sha**; **first parent = the pre-cut `origin/latest` tip**, **second parent = the lane tip**.
- **Post-tip BUMP commit on M:** the file set is the house convention — **`daemon/__init__.py`**, **`pyproject.toml`**, **`tests/test_api.py`**, **`uv.lock`** (`scripts/bump_version.py`); the subject is the house form **`! New version 0.32.25`** (`scripts/bump_version.py:154` — the script's literal; the `v`-prefixed spelling is the **TAG's**, not the subject's). ⚠️ **NO changelog entry in the bump:** this lane's `CHANGELOG.md` carries **no open `[Unreleased]` section** (its top header is `## [v0.32.23] — 2026-12-05`; the four `## [Unreleased]` headers further down the file are **dated historical** sections) ⇒ the bump commit is the **4-file** fileset, not the 5-file convention.
- **ANNOTATED tag AT the bump (B):** the tag **peels to B**; **`vX.Y.Z^` == M**; **`origin/latest` == B** afterwards; the push uses **EXPLICIT REFSPECS ONLY** (never `--tags`); the release is staged **DETACHED AT THE TAG**; and the **stage worktree is NOT deleted by this lane's close gate** — it is a **G3-protected** class (a release-stage tree, detached at a release tag and carrying build-provenance sidecars) ⇒ closed only by the **CEREMONY lane** after the promote (`docs/runbooks/stage-tree-lifecycle.md`).
- **The slot** stays **`<tag TBD — derived at cut time>`**; the derivation **at this moment** gave **v0.32.25**.

#### ITEM 4 — THE RECOMPUTED FINGERPRINT + THE EIGHT RE-RUNS

**The FREEZE FINGERPRINT — RECOMPUTED** (the same command as §14.4 / §14.9 — over the **seven** plan-set files other than this one, which is excluded from its own digest):

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
sha256sum decisions.md phase1-plan.md phase2-plan.md phase3-plan.md phase4-plan.md phase5-plan.md component-checklist.md | sha256sum
# => c953470dacc072c9a18a322a0496e758641e3b77b2005173b00d502284581596   (revision 12b — the SECOND post-freeze addendum; the revision-12a value was 1e74ad8ae19b81db15ea58eb9d587cfbd78b0af10a63715a26718dbfc0948fec; the revision-12 FROZEN value was b2dad222e45d051938422ea77723470dc7c95489b3f5d7e3071ebf2088110876)
```

**The re-run against the FINAL bytes — VERBATIM:**

```text
$ §14 self-check (ledger <-> body agreement)
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True

$ §8.1 census + table == verification block
phase1-plan.md -> 10 gates with an authoritative command
phase2-plan.md -> 12 gates with an authoritative command
phase3-plan.md -> 12 gates with an authoritative command
phase4-plan.md -> 9 gates with an authoritative command
phase5-plan.md -> 14 gates with an authoritative command
plan-overview.md -> 0 gates with an authoritative command
CENSUS: 57 (10/12/12/9/14/0)
TABLE == VERIFICATION BLOCK: 57/57

$ G0.1 — the plan-set integrity gate (all five checks)
--- end 1b duplicates (EMPTY = pass) ---
--- harvested defining-id count ---
329
KEYED-CITATION ROWS MATCHED: 19 (§3 navigation mirror: 19, keyed citations carrying a ref: 0)
--- end keyed-citation (violation lines above = defects) ---
D-XR unresolved:
Q-XR unresolved:
AMD-XR unresolved:
R-XR unresolved:
XR-C unresolved:
--- end 2 (EMPTY lists = all resolve) ---
--- end N.x (EMPTY = all resolve) ---
--- end 3 (EMPTY = no fused rows) ---
D-XR/Q-XR/AMD-XR definition-shaped row census:
      4 component-checklist.md
     91 decisions.md
     19 plan-overview.md

$ the "PASS with observed False" self-check (ledger §8.10.1)
(no violations printed above = EMPTY)
exit=0

$ G5.5 — the lane-scoped containment check (revision 12b PRE-CUT form)
PRE_CUT_TIP (merge-base of origin/latest and HEAD) = 9a08a2c10005f3568c6b7396aa47f8a856230897
--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---
--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---
changed=33 declared=33 LEAKS EMPTY

$ the declared-set union check
DECLARED: 33 | UNION: 33
UNION MINUS DECLARED: []
DECLARED MINUS UNION: []
BOTH DIRECTIONS EMPTY: True
exit=0

$ §5 — the byte-identity proofs
REFUSAL MESSAGE BYTE-IDENTICAL: True
_room_readable BYTE-IDENTICAL: True
```

**The FREEZE statement (revision 12b):** the plan set is **FROZEN** for release **`<tag TBD — derived at cut time>`** (the derivation at this moment gave **v0.32.25**) at the **recomputed** fingerprint above. The revision-12a value (`1e74ad8a…`) and the revision-12 value (`b2dad222…`) are retained in the record as the pre-addendum freezes; any reader holding either re-runs the command and sees **`c953470d…`**, and knows the set moved BY THIS ADDENDUM — the leader-authorized exception, recorded here.

