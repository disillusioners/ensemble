# Phase 5 — Security Leg + Cross-Tree Verification + Supersessions

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Implements:** D-XR-11 (cross-tree delivery — the **consequence-level** CAS disclosure, D9), D-XR-12 (retention), D-XR-13 (the prompt artifact — **all four surfaces**, D5), D-XR-16 (the proposal authority proofs, D4), D-XR-19 (the operator-lane proofs, D7).
**Depends on:** Phases 1–4 (strict — the proofs exercise every predicate those phases wrote).
**Revision 2 (2026-12-04):** the security leg now carries the plan's **ten** proofs **plus** the architecture review's **P-11…P-20**, the **I-1…I-5** invariant pins, the **D4** proposal-authority trio and the **D7** operator-lane duo; the `to:` text is **corrected** (D8); the prompt-artifact task covers **all four** surfaces + the seal map + the 217-row manifest (D5); the containment gate runs against the **WIDENED** footprint; and the **rollback runbook** carries the A-14.7 index hazard.

---

## 1. Objective

Prove the design, in the form the gate can check:

1. the **security-review leg** — the enumeration (who can read / join / post / close, **including the operator lane**) plus the plan's **ten** named negative proofs, the review's **P-11…P-20**, the **I-1…I-5** invariant pins, the **D4** proposal-authority trio and the **D7** operator-lane duo;
2. the **cross-tree delivery verification** — `@short-id` interrupt and `to:` digest routing across trees, the disposition of every protection, and the **consequence-level** CAS disclosure;
3. the **reconcile disclosure assertions** (Phase 3's proofs, in the gate's ledger);
4. the **prompt-artifact update** — **all four** stale-doctrine surfaces + the seal map + the 217-row manifest, with the release-note item;
5. the **changed-path containment check** against the **WIDENED** footprint, and the **rollback runbook** item (A-14.7).
6. **Supersessions** — the supersession table lives in `decisions.md` §3; this phase carries **none** of its own.

7. ⚠️ **OUT OF PLAN SCOPE BY DESIGN — the RELEASE CUT.** The **bump → tag → push → stage** ceremony is **outside these five phases by design**. **No version-bump script, no stage-freshness guard and no tag-refspec rule is anchored anywhere in this plan set** ⇒ the **ceremony lane must supply and verify those independently**, and it **must not treat this plan set's gates as covering them**: these gates prove the *code, the tests and the declarations*; they prove **nothing** about the version bump, the tag's identity, the push refspecs, the stage's freshness/provenance, or the promote itself. (The same discipline as the release lane's own gates — a plan-set gate and a ceremony gate are different instruments.)

---

## 2. File footprint (EXACT — nothing outside this list)

| Path | Action | Change |
|---|---|---|
| `tests/unit/repositories/test_room_system_room_global.py` | **MODIFY / EXTEND** | ⚠️ **E11 — LEADER DECISION: the phase that owns the behaviour CREATES the test file.** Phase 3 **CREATES** it (the reconcile proofs, T3.6); this phase **EXTENDS** it with the security leg — the ten named proofs + the cross-tree wake test + the reconcile disclosure assertions + P-11..P-20 + the D4 trio + the D7 duo + the R-W12 GC proof. **This phase does NOT create the file.** |
| `tests/unit/services/test_room_delivery.py` | MODIFY (**ADD-only**) | ADD the cross-tree wake test (the existing pins at `:81/:858/:990/:711/:327/:167` stay **unmodified**). ⚠️ **E12 — Phase 3 OWNS the four C2 per-site notice proofs in this file** (`test_tagged_terminal_notice_at_*`); this phase's row on it is **ADD-only** and does not touch them |
| `agents/ari/rule.md` | MODIFY (containment-risk) | `:270-272` only — the "ONE system room" sentence (reflows to THREE lines after the edit: `:270` "…the ONE system room", `:271` "in the whole fleet; I never…", `:272` "room message, not a direct instance message.") |
| `agents/ari/workflow.md` | MODIFY (containment-risk) | `:381` — the **load-bearing** stale doctrine ("There is ONE predefined Ari Room per tree root") |
| `agents/ari/tools_note.md` | MODIFY (containment-risk) | `:1085` and `:1115` — the same per-tree doctrine |
| `docs/guidelines/guideline-ari-room.md` | MODIFY (containment-risk) | **SEVENTEEN** lines — `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231` — **every** per-tree claim in the operator doctrine (the widened edit list, T5.4's §5b; AMD-XR-27 + **W7**). The file is **not** a prompt artifact ⇒ **no seal row, no manifest row** |
| `agents/.prompt-artifacts.sha256` | MODIFY (containment-risk) | the `agents/ari/rule.md` (`:30`), `agents/ari/tools_note.md` (`:32`) and `agents/ari/workflow.md` (`:33`) rows re-sealed — **the row count stays 217** |
| `docs/guidelines/README.md` | **NOT TOUCHED** | the precedent `19e4c68b1` touched it because it **ADDED** `guideline-ari-room.md` (the seed-set table row + the prose clause at `:155`/`:159`). **This lane edits the existing guideline's content and adds no new guideline document** ⇒ the README clause stays true as written ("Ari Room + working-tags doctrine", `draft`, unverified) and **carries no per-tree claim** (verified: zero occurrences of `per tree` / `tree root` / `the tree's`). **The footprint therefore does NOT include this file** — and the containment gate must show it **unchanged** |
| `daemon/services/room_gc.py` | MODIFY (containment-risk) | **R-W12** — the P-idle GC skip for the SYSTEM rooms (T5.8): **ONE line** at the candidate-append site (`:377-383`). The `_liveness_map` site (`:467-520`) needs **NO** change (see T5.8's verification of BOTH candidate sites) |
| `tests/test_chart_image_delivery_e2e.py` | MODIFY (containment-risk) | the **seal map** `SEALED_SHA_BASELINES` (`:1425`, **35 rows**): the `agents/ari/workflow.md` row (`:1461`) and the `agents/ari/rule.md` row (`:1518`) re-pinned — **exactly TWO rows**; each with the house **prior-value comment block** (prior sha + the reason + "the other 33 rows keep their values"). **Do not touch** `SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES` (the historic base partition, `tests/unit/test_anomaly_report_duty_prompts.py:148` / `:189`) — that file only **reads** the seal map by AST (`:285-302`) and its duty-block pin is **content-based** (`text.endswith(DUTY_BLOCK)`, `DUTY_BLOCK_SHA256` at `:76`) ⇒ an edit above the trailing duty block cannot disturb it |

| `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh` | **MODIFY — the post-freeze re-stamp (AMD-XR-65)** | the pack's `EXPECTED_NODES` **119 → 122** (`:58`) — the lane's security-leg additions moved the pack's collected-node count; the tester re-stamps it in ONE commit with the pack ledger |
| `test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh` | **MODIFY — the post-freeze re-stamp (AMD-XR-65)** | the pack's `EXPECTED_NODES` **161 → 160** (`:62`) — the **−1** is the legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip` (Phase 2's T2.9 removed the foreign-owned probe and its skip reason) |
| `.agents/tester/PACKS.md` | **MODIFY — the post-freeze re-stamp (AMD-XR-65)** | the pack-ledger rows **323** / **337** (the two room packs) re-stamped to the new counts — the pack **registration**, same commit |

**Already re-pinned in earlier phases (not re-touched here):** `tests/unit/tools/test_instance_auto_join.py` (Phase 4 + Phase 1's A-7 re-pins), `tests/unit/tools/test_room_default_system_room.py` (Phase 4's **CREATE** — it is in the release diff and therefore in the containment set, R9-1; this phase does not touch it), `tests/unit/services/test_joined_room_context.py` (Phase 4), `tests/unit/repositories/test_room_models_and_migration.py` + `test_room_migration_runner_execution.py` (Phase 1), `tests/unit/repositories/test_room_membership.py` + `tests/unit/tools/test_spawn_room_join.py` (Phase 2, additions only), `tests/unit/repositories/test_room_repository.py` (Phase 1's A-7 re-pins), `tests/unit/repositories/test_room_system_room_index_guard.py` (Phase 1, created).

**Widened by the leader's rulings (D4, D5):** the footprint now includes `daemon/services/room_delivery.py` and `daemon/tools/room.py` (Phase 3 / Phase 2), the four prompt surfaces and the seal map (this phase). The containment gate (T5.5) runs against this widened set — the plan's earlier footprint was **unsatisfiable with its own acceptance criteria** (the review's U-12): it omitted both the seal map and the proposal-authority fix.

---

## 3. Tasks

### T5.1 — the security-review leg: the enumeration + the ten named proofs

**Path:** `tests/unit/repositories/test_room_system_room_global.py` (the implementer may split it; **the split must be declared** in the containment report).

**3.1a — the enumeration (asserted in the test output, not only in prose).** The test module prints (or asserts into a structured object) the enumeration the commission demands:

| Surface | Who |
|---|---|
| **READ (agent surfaces)** | Ari **ACTIVE members** (any tree) only |
| **READ (operator lane)** | ⚠️ **DISCLOSED, NOT FILTERED (D7):** the anchor-less `GET /api/rooms` (`list_all_rooms_with_extras`, `repository.py:1527-1539`) applies **no** per-instance read predicate, and `GET /api/rooms/{id}/messages` with an **omitted** `instance_id` scopes to the **room's owner** (`routers/rooms.py:522-524`) — under sentinel ownership that is the sentinel, whose owner row is ACTIVE ⇒ the global room's row, roster and messages are readable through those two **pre-existing** operator postures. Filtering them would be a **new auth surface** (barred) ⇒ **P-11** and **P-12** assert the posture, and the §9-style "READ: Ari ACTIVE members only" line is **false** without this qualifier. |
| **JOIN** | `agent_id == "ari"` instances only (the auto-join's 5 hook sites + the spawn machinery), **and** only for the **sentinel room** (D1: a legacy per-tree `ari_room` room keeps the tree-root conjunct) |
| **POST** | ACTIVE members only (`daemon/tools/room.py:704-715`) |
| **`room_task_decision`** | the **target member's own tree root** in a system room (D4); the room owner in a normal room |
| **CLOSE** | **nobody** (the sentinel owner-equality check is unreachable) |
| **Working-tags write** | ACTIVE members, kill-switch first (`room.py:1081-1131`) |
| **Normal rooms** | all five join conjuncts byte-identical; `_room_readable` byte-identical; membership/ancestry decisions unchanged; the decision gate byte-identical (D4-c) |

**3.1b — the ten named proofs (the plan's own).** Each is a **named** test; the names below are the contract (the ledger asserts them):

| # | Test name | What it proves |
|---|---|---|
| 1 | `test_non_ari_cannot_read_global_room` | a non-Ari instance in the materializing tree (a member of another room) gets `RoomNotFoundError` from `read_messages` / `list_members` / `unread_count` — the fail-closed envelope at `repository.py:905-910` |
| 2 | `test_non_member_ari_cannot_read_global_room` | an Ari of another tree that never joined gets `RoomNotFoundError` |
| 3 | `test_non_ari_cannot_join_global_room` | the spawn-join path with a child `agent_id='developer'` raises `RoomJoinCrossTreeError` with the **byte-identical** tree-scoped text |
| 4 | `test_member_ari_cross_tree_reads_and_posts` | the **positive control** — an Ari member of another tree reads and posts successfully (the door opens exactly for members) |
| 5 | `test_owner_ancestry_grants_nothing_on_system_room` | `_owner_ancestry_chain` on the sentinel-owned room returns exactly `{SYSTEM_ROOM_TREE_SCOPE_ID}`; no real instance id is in it; the global room is **absent** from a non-member's `list_readable_rooms_for_caller` output and **present** in a member's |
| 6 | `test_no_other_room_predicate_moved` | **AST** assertions: `validate_room_join`'s `elif` message is byte-identical to the base; `_room_readable`'s source is byte-identical to the base; the five typed refusals are intact. **Cross-ref (B9-cheap):** the "two callers can only ever narrow" half (I-5) is asserted in **Phase 2** — this proof covers `_room_readable` + the `elif` text only. |
| 7 | `test_tree_lists_never_contain_system_room` | `list_rooms_for_tree` for two different trees excludes the sentinel room — **scoped to the TREE route** (the anchor-less operator route is P-11) |
| 8 | `test_unresolvable_root_still_fails_closed_on_system_room` | an Ari with `joiner_tree_root=None` against the global room still raises `RoomJoinCrossTreeError` (the retained None-refusal) |
| 9 | `test_reconcile_carries_only_live_ari_members` | a legacy room with a **live Ari**, a **terminal Ari**, a **live non-Ari** and an **`agent_id IS NULL`** member ⇒ carried / skipped / left / **unidentified** exactly per the rules; the legacy room is retired; a second run is a no-op |
| 10 | `test_global_room_cannot_be_closed` | **BOTH layers** are pinned (P-10′): the tool's `TOKEN_NOT_OWNER` (`room.py:1322`) **and** the repo's `RoomNotOwnerError` (`repository.py:668-671`). A test that only exercises the tool can pass **vacuously** — the repo layer is the real invariant |

⚠️ **Proof 6 must use AST / multi-line-tolerant assertions**, not a single-line grep (POK `grep-01`: the codebase splits literals across lines — `manager.py`'s PG mirrors and `resolution_warnings` are the precedent).

**3.1c — the review's ten proofs (P-11 … P-20).** The names are the contract:

| id | Test name | What it proves |
|---|---|---|
| **P-11** | `test_operator_list_all_shows_system_room` | the anchor-less `GET /api/rooms` (`list_all_rooms_with_extras`, `repository.py:1527-1539`) shows the sentinel row **with its roster** — **asserted and disclosed** (D7: not filtered) |
| **P-12** | `test_operator_messages_read_via_owner_scope` | `GET /api/rooms/{gid}/messages` **without** `instance_id` → 200 (the scope is the owner = the sentinel, whose owner row is ACTIVE, `routers/rooms.py:522-524`); with a non-member `instance_id` → 404 |
| **P-13** | `test_room_task_decision_refused_on_system_room` | a member Ari that is **not** the target's tree root ⇒ `TOKEN_NOT_OWNER` (the D4 gate) |
| **P-14** | `test_membership_not_hereditary` | a **descendant** of a member (non-Ari or Ari) ⇒ `RoomNotFoundError` on read / `list_members` / `unread_count` |
| **P-15** | `test_sentinel_id_is_unmintable` | **I-1**: no `Instance` row can carry the sentinel id; `get_tree_root_id` / `get_tree_ids_permanent` never return it (the id is minted by `uuid4` only — there is no schema guard, so the pin is the guarantee) |
| **P-16** | `test_concurrent_materializer_adopts` | two concurrent creators ⇒ the loser's `create_room` raises the **base `RoomError`** (**NOT** `MemberNameCollisionError` — `repository.py:250-269`, `:600`) ⇒ the belt re-looks-up and adopts ⇒ **exactly one** active row |
| **P-17** | `test_index_creation_survives_legacy_rows` | a DB seeded with **≥2 active `ari_room` rows** ⇒ **the boot must not abort** (the D2 gate): the helper returns `created=False`, the warning carries `conflicting_active_system_kind_rows` + `reconcile required`, and no exception escapes |
| **P-18** | `test_reconcile_never_carries_non_ari` | live-Ari ⇒ carried; terminal-Ari ⇒ skipped; live non-Ari ⇒ skipped; ⚠️ **REVISION 12 (the security leg) — the carry discriminator is the INSTANCE ROW's `agent_id`, NOT the membership row's** (`joined_room_context.py:733-778`): a **NULL-agent_id membership whose INSTANCE is an Ari IS carried**; `unidentified_members_left` is reached **only** when the instance is **non-Ari** *and* the membership row carries **no** agent id (fail-closed, and **disclosed as unidentified**, not as non-Ari) |
| **P-19** | `test_non_ari_post_existence_oracle` | a non-Ari posting to the global id ⇒ `TOKEN_NOT_A_MEMBER` (the read side stays ambiguous) — the disclosure is documented |
| **P-20** | `test_spawn_team_gate_precedes_ari_claim` | a caller whose registry team lacks `'ari'` ⇒ spawn `agent_id='ari'` is refused at `_check_team_membership` (`daemon/tools/instance.py:3621` → `daemon/tools/_auth.py:90`) |

**3.1d — the D4 proposal-authority trio (leader ruling D4).**

| # | Test name | What it proves |
|---|---|---|
| **D4-a** | `test_system_room_decision_authority_is_the_target_tree_root` | in a system room, the **target member's own tree root** may record the decision; a plain member may **not** (the gate resolves the authority per target member) |
| **D4-b** | `test_sentinel_cannot_decide_in_system_room` | the **sentinel path is unreachable**: `get_tree_root_id(sentinel)` returns `None` (no `Instance` row) ⇒ nobody may decide as the sentinel ⇒ fail-closed |
| **D4-c** | `test_normal_room_decision_gate_unchanged` | **normal rooms are unchanged** — the owner-equality gate is byte-identical to the base (a non-owner is still refused) |
| **D4-d** | `test_foreign_tree_root_refused_on_foreign_proposal` | a root of a **DIFFERENT** tree (an active member) is refused `TOKEN_NOT_OWNER` for a proposal about **another** tree's member (C1) |
| **D4-e** | `test_non_ari_tree_root_refused_not_a_member` | a **non-Ari** tree root is refused `not-a-member` with **no state change** and **no** notice-only path (R-W11 / D16) |

**3.1d-bis — the D4 authority's FOUR EDGE CASES (fail closed BY DESIGN — revision 5).** C1's authority resolution
reads the proposal row → its `member` NAME → the roster's `instance_id` → that instance's tree root. Each of the
four edge cases below **must** fail closed (no state change; no notice-only path); each is a **named** proof.

⚠️ **REVISION 10 (R10-2) — the TRUE GUARANTEE, and the two residuals it leaves.** The implemented
`_system_room_decision_authority` resolves the target's tree root **WITHOUT** filtering the target's membership state
or the target's `agent_id` (the roster read is `active_only=False` — the plan's own **G2.12**) ⇒ **the decider is
the root of the target's tree, and nothing more.** Two of the four cases (**E2**, **E4**) therefore fail closed
through the **CALLER-side membership gate** — the decider must be an ACTIVE member of the Ari-only global room — and
**not** through the resolver. Two residuals hold and are **DISCLOSED**, not fixed (**R-XR-45**, **R-XR-46**; the
leader ruled DISCLOSE — a dedicated security leg is ruling in parallel and may overrule): **(a)** a **LEFT** child
target's still-ACTIVE tree root **can** still decide a proposal about that former member; **(b)** a **non-Ari** target
whose own tree root is an Ari lets that Ari root decide. ⚠️ **REVISION 12 (the code review) — the CONSTRUCTIBILITY
CLAIM IS CORRECTED:** the residual is **NOT** reachable through legacy per-tree rooms — a legacy room is **not**
global/sentinel, therefore it **never enters the D4 branch**, and it **keeps owner-equality** ⇒ the residual is
reachable **ONLY via a seeded out-of-contract roster insert** (a non-Ari member row planted in the global room's
roster). ⚠️ **The disclosure's CONDITION:** it holds **while global-room membership stays Ari-only** — enforced by the
**caller-side membership gate**, **not** by the resolver. **Both fail closed in their constructible forms, and the
decider remains the target's OWN tree root — there is NO cross-tree escalation.**

| # | Test name | What it proves |
|---|---|---|
| **E1** | `test_system_room_missing_member_name_fails_closed` | the proposal row's `member` NAME has **no** membership row (the roster read returns nothing) ⇒ the target cannot be resolved ⇒ **nobody may decide** (`TOKEN_NOT_OWNER`), no state change |
| **E2** | `test_system_room_left_renamed_member_fails_closed` | the membership row for that name is **LEFT** (the member left; LEFT rows keep their names registered, so the name→instance mapping still resolves) ⇒ the target still resolves. **THE TRUE GUARANTEE: the decider is the root of the target's tree; the resolver does NOT re-check the target's membership state or `agent_id`.** In THIS fixture the target is a tree ROOT that LEFT, so the authority IS the LEFT instance ⇒ the **caller-side membership gate** refuses it (it is not an ACTIVE member) ⇒ fail-closed, no state change. ⚠️ **RESIDUAL (R-XR-45):** a LEFT **child** target's still-ACTIVE tree root **can** decide — the refusal above is a property of the FIXTURE, not of the resolver |
| **E3** | `test_system_room_non_root_child_target_fails_closed` | the target member is a **CHILD** instance, not a tree root ⇒ the authority is the **target's own tree root**, never the child ⇒ the child is refused `TOKEN_NOT_OWNER` (the child cannot call tools at all) |
| **E4** | `test_system_room_non_ari_target_fails_closed` | the proposal's target member is **not an Ari** ⇒ the global room is **Ari-only**. **THE TRUE GUARANTEE: the decider is the root of the target's tree; the resolver does NOT re-check the target's membership state or `agent_id`.** In THIS fixture the target's own tree root is a **non-Ari** root ⇒ the **caller-side membership gate** refuses it (a non-Ari can never be an ACTIVE member of the Ari-only room) ⇒ fail-closed, no state change. ⚠️ **RESIDUAL (R-XR-46):** a non-Ari target whose own tree root **is** an Ari lets that Ari root decide — ⚠️ **REVISION 12 (the code review) — reachable ONLY via a seeded out-of-contract roster insert** (legacy per-tree rooms are **not** global/sentinel, **never enter the D4 branch**, and **keep owner-equality**); the disclosure holds **while global-room membership stays Ari-only** — enforced by the **caller-side membership gate**, **not** by the resolver |

⚠️ **These four are fail-closed BY DESIGN, not defects.** The gate asserts the **refusal**, never a decision:
"no notice-only path" is part of the contract (R-W11 / D16), and **no** edge case may leave the proposal row in a
state where a non-authority can decide it. ⚠️ **REVISION 10 (R10-2):** "fail closed" is asserted **in the constructed
fixture**; for **E2** and **E4** the refusal comes from the **caller-side membership gate**, not from the resolver
(whose true guarantee is "the decider is the root of the target's tree" — it does **not** re-check the target's
membership state or `agent_id`). The two residuals this leaves are **disclosed** as **R-XR-45** and **R-XR-46**;
**no behaviour change is specified** (leader ruling: DISCLOSE — a dedicated security leg is ruling in parallel and
may overrule).

**3.1d-ter — the TWO ADDITIONAL PINS (revision 12 — the developer's follow-up commit).** ⚠️ **These two land in
EXISTING declared files ⇒ the DECLARED SET DOES NOT GROW (it stays 30).** They are **NOT** part of **G5.7**'s
"exactly ten" nor of **G5.8a**'s "exactly five" / **G5.8b**'s "exactly six" collections — each carries its **own**
collection line, so the exact-count gates stay exact.

| # | Test name | What it proves |
|---|---|---|
| **P-21** | `test_left_child_target_active_root_can_decide_r_xr_45` | **R-XR-45 — the LEFT-child residual is REAL and PINNED.** A **LEFT** child target's still-ACTIVE tree root **can** decide a proposal about that former member (the resolver does **not** re-check the target's membership state) ⇒ the residual is **disclosed AND asserted**, not merely described. It is the **first** of the two residuals that a proof pins by asserting the **DECISION** (the E-edge-case proofs assert the opposite — a refusal) ⇒ the disclosure's truth is machine-checked. **Anchor (FINALIZED — the developer's follow-up landed in the worktree):** `tests/unit/repositories/test_room_system_room_global.py` — the async test `test_left_child_target_active_root_can_decide_r_xr_45` (the `security_stack` fixture). |
| **P-22** | `test_pg_two_active_rows_are_contained_and_the_connection_survives` · `test_pg_after_dedupe_the_index_lands` · `test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning` (the **PG-marked** branch — three `@pytest.mark.postgres` tests) | **The guarded creation on PostgreSQL — the REAL driver.** **CONFLICT** (`test_pg_two_active_rows_are_contained_and_the_connection_survives`): two ACTIVE `ari_room` rows ⇒ the helper returns **`created=False`** with `conflicting_active_system_kind_rows=2`, the **conflict warning** is present (carrying the count + the literal `reconcile required`), the **other class' warning is ABSENT** (the two classes never read alike — R-W3), no exception escapes, and the **CONNECTION STAYS USABLE** (a subsequent SELECT succeeds **and** a further insert succeeds — the transaction was **recovered** by the `ROLLBACK TO SAVEPOINT`, not poisoned; this is the leg that proves the recovery works on the driver where it matters); the index did **not** land and `_SYSTEM_INDEX_CREATED` is untouched. **DEDUPE** (`test_pg_after_dedupe_the_index_lands`): the helper returns **`created=True`** and the index **lands** with its partial predicate intact. **OTHER FAULT** (`test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning`): the non-uniqueness class is contained with its **own** distinct warning. ⇒ **BOTH** warning classes are pinned, and each test asserts the other class is **absent**. **Anchor (FINALIZED — the developer's follow-up landed in the worktree):** `tests/unit/repositories/test_room_system_room_index_guard.py` — the PG branch (`@pytest.mark.postgres`). |

**The collection lines (each its own line — the exact-count collections above are untouched):**

```bash
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \
  | grep -E 'test_left_child_target_active_root_can_decide_r_xr_45'
# expect EXACTLY ONE name
python3 -m pytest tests/unit/repositories/test_room_system_room_index_guard.py --override-ini="addopts=" --collect-only -q -m postgres \
  | grep -E 'test_pg_two_active_rows_are_contained_and_the_connection_survives|test_pg_after_dedupe_the_index_lands|test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning'
# expect EXACTLY THREE names, one each
#   ⚠️ the PG branch is marker-gated: the repo's default addopts EXCLUDE -m postgres,
#   hence the --override-ini="addopts=" (the file's own run comment states the form).
```

**3.1e — the D7 operator-lane duo (leader ruling D7 — disclosed, NOT filtered).**

| # | Test name | What it proves |
|---|---|---|
| **D7-a** | `test_operator_lane_is_disclosed_not_filtered` | the global room **IS** visible on the anchor-less operator route and **stays** visible — the posture is **asserted**, not filtered (a filter would be a new auth surface) |
| **D7-b** | `test_security_enumeration_states_the_operator_lane` | the enumeration printed by this leg carries the **operator-lane row** verbatim — "READ: Ari ACTIVE members only" is **false** without it |

**3.1e-bis — the D7 DISCLOSURE LINE (the owner-as-scope sites — revision 5, LEADER DECISION: disclose + a named
follow-up, do NOT fix in this lane).** The operator lane's **owner-as-scope** sites resolve the scope from the
room's `owner_instance_id`. Under sentinel ownership that is the sentinel ⇒ they resolve to a room with **no live
consumer**. The exact disclosure line (verbatim, and it also appears in `decisions.md` §2.19 and in
`plan-overview.md` §12):

> **D7 DISCLOSURE —** system-room SSE stream unavailable — `daemon/routers/messages.py:1040` resolves the stream
> owner via `get_instance(room['owner_instance_id'])` → KeyError under the sentinel → 404; owner-anchored
> event-stream/scope sites (`routers/rooms.py:524`, `membership.py:379/:515`,
> `room/repository.py:850-851/:1238-1290/:1597`) resolve to the sentinel with no live consumer; fail-closed, no
> read leak, operator-lane visible. **Follow-up:** `_notice_target`-style owner-as-scope resolution in
> `routers/messages.py` + `routers/rooms.py`.

⚠️ **The posture:** **fail-closed, no read leak, operator-lane visible** — the disclosure is a **statement of
posture**, not a defect to be fixed here. The **follow-up** is named and tracked (it would be a new mechanism —
`_notice_target`-style owner-as-scope resolution — and therefore a **new commission**, per D7's "disclosed, not
filtered").

**3.1f — the invariants each get a named pin (the review's I-1…I-5).**

| Invariant | Statement | Pin |
|---|---|---|
| **I-1** | no `Instance` row can ever carry the sentinel id | **P-15** |
| **I-2** | the sentinel owner grants no ancestry read (the chain is `{sentinel}`) | proof **#5** |
| **I-3** | the carve-out requires an affirmative, registry-gated `agent_id == 'ari'` | proofs **#3** and **P-20** |
| **I-4** | an unresolved tree root still refuses (the carve-out waives tree *scoping*, not tree *resolution*) | proof **#8** |
| **I-5** | `_room_readable` is byte-identical; the two callers' branches can only ever *narrow* | proof **#6** |

### T5.2 — the cross-tree wake test

**Path:** `tests/unit/services/test_room_delivery.py` — the test is **added**; the existing pins (`:81` the lane-map totality, `:858`, `:990`, `:711`, `:327`, `:167`) stay **unmodified**.

**The test (named):** `test_cross_tree_tag_wakes_a_foreign_tree_member`

- a member in tree B and a tagged author in tree A, both in the global room;
- the target in tree B is `idle`;
- after the post, the target's status flips to `running` and a durable enqueue exists.

**What it pins (D-XR-11 / D9):** `cas_instance_status_to_running` (`repository.py:1318-1348`) has **no tree filter**, so a cross-tree room CAN wake a foreign-tree member. This is **ACCEPTED and disclosed**, not a defect — but the disclosure is stated in **CONSEQUENCES**, not in "only deliberately addressed members are affected":

1. the CAS's **unique** contribution is `waiting` → `running` — it destroys the **"awaiting next user input"** posture of a **foreign-tree** instance on a bare @-mention;
2. the `idle` / `waiting_children` → `running` displacement is **inherent to the enqueue** (`instance_messaging.py:2972-2977`), **not** to the CAS — it is not a new cross-tree widening, but it breaks **two foreign-tree control-plane premises**: the RDRS recovery feed treats the candidate's own WC status as its **premise** (`report_delivery_recovery.py:1983-1988`) and the stale-paused sweep calls that posture **bus-owned** (`stale_pause_sweep.py:271-285`);
3. the displaced parent is **NOT self-healing** — the stale-running sweep skips any `running` instance holding a non-terminal message row (`stale_running_sweep.py:67-76`), and the room enqueue creates **exactly such a row**;
4. on the **enqueue** lane the source is `internal_agent:<author_instance_id>` (`room_delivery.py:857`) ⇒ a cross-tree room post reaches the recipient as an **ordinary agent-to-agent dispatch**, indistinguishable from a direct instance message in-context (only the **interrupt** lane carries `source="room:…"` into `additional_kwargs`, `graph.py:9178-9182`).

**The RELEASE-NOTE FRAGMENT (D9) — the cross-tree-wake consequences, verbatim (revision 12).** ⚠️ **These three
consequences must live in the RELEASE NOTES, not only in a test docstring:**

```
CROSS-TREE WAKE — a bare @-mention in the global room wakes an idle/waiting
foreign-tree member and destroys its "awaiting input" posture; the displaced
parent does not self-heal; the enqueue source is internal_agent:<author>.
```

**What stays protected, and why (status-derived, tree-blind):** `paused` ⇒ the parked lane (no interrupt); terminal ⇒ a proposal row + a parent notice, never a revive; the lane map reads ONLY `instances.status` (`repository.py:1350-1358`). The test must assert that a **paused** foreign-tree target is **not** woken.

**The Emperor question this raises (Q-XR-8):** may an @-interrupt across trees displace a foreign instance's **bus-owned** posture? The release report carries the question verbatim; the lane ships the disclosed behaviour.

**Author-exclusion is KEPT and pinned:** the tag expansion excludes the author (`room_delivery.py:189`) — the test must assert the author is **not** in the delivered set.

### T5.3 — the cross-tree delivery verification (what was verified, and the protections)

**The verification statements this phase must record in its report** (each is a checked claim, not a hope):

| Claim | How it is verified |
|---|---|
| The delivery router is **tree-blind** | `grep -cE 'parent_id\|tree_root\|root_id' daemon/services/room_delivery.py` → **0** (already verified at plan time) |
| Target resolution is **roster-scoped** | `resolve_room_targets` (`room_delivery.py:208-248`) resolves only against the room's own ACTIVE roster |
| The interrupt path carries no tree assumption | the room interrupt source is `room:{room_id}:{sender}:{seq}:author={author}` and `"room:"` ∉ `INTERNAL_STAMPED_SOURCE_PREFIXES` (`daemon/constants.py:1435-1454`) |
| The digest path carries no tree assumption | the addressed lane is tree-blind — **and** it is a **best-effort ROUTE, not a durable enqueue** (the corrected statement, D8 — see the table below) |
| Author-exclusion on `tag:<t>` holds | `room_delivery.py:189` — pinned by the T5.2 test |
| A question-paused instance is **not** interrupted | its status is `paused` → the parked lane; `question_paused` is read only by the stale-paused sweep (`daemon/repositories/instance/repository.py:1196-1311`) — **status-derived protection**, tree-blind |
| A terminal member is **never revived** by delivery | the lane map gives a proposal row + a parent notice; the totality pin (`test_room_delivery.py:81`) stays green |
| The "no direct instance message" rule | **PROMPT-ONLY** (`agents/ari/rule.md:300-318`); nothing in `daemon/` refuses a direct `send_message` (its only gates: team membership `daemon/tools/instance.py:4977-4983`, PAUSED rejection `:5077-5083`); room delivery never calls `send_message` ⇒ cross-tree delivery does not weaken the rule because the rule never depended on code |
| There is **no** protected-target concept in the room surface | `grep protected` over `room_delivery.py` / `room.py` → 0 hits ⇒ adding one would be new auth surface ⇒ **OUT OF SCOPE**. **TRUE ANSWER (B11):** `daemon/tools/instance_ops.py` DOES carry a protected-target concept (`PROTECT_MARKER_KEY` at `:194`, `GATE_TOKEN_CONFIRMATION_REQUIRED` at `:211`, `_protection_reasons` at `:357`, `_is_protected_target` at `~:373-411`), but it governs **destructive `instance_ops` acts only** — no room-post/enqueue path is in its scope, and room delivery does not consult that marker today (unchanged). The footprint never touches `instance_ops.py`. A `grep -c protect daemon/tools/instance_ops.py` unchanged-path assertion is added to G5.5 and/or G5.9. |

**The `to:` (addressed) lane — the TEXT is corrected (D8), the behaviour is unchanged.** The two statements the plan used to carry are **withdrawn** (AMD-XR-8):

| The old statement | The truth | Anchor |
|---|---|---|
| "digest routing is a durable enqueue" | **FALSE** — for an alive recipient the addressed lane returns `"digest_only"`: **no injection, no enqueue, no cursor write**. The only durable carrier is the `room_messages` row itself; boot re-derivation covers **TAGGED** rows only | `room_delivery.py:984-991`; `repository.py:1692-1715` |
| "the addressed lane never advances the delivered cursor ⇒ unread counts grow" | **FALSE causal link** — unread counts `seq > last_read_seq` while the delivered cursor writes a **different** column, `last_delivered_seq` | `repository.py:1162-1165` vs `:1183-1189` |

**The characterization that replaces them:** the digest is the **last 3 rows of the WHOLE room** (`joined_room_context.py:103`, `:855-870`; the repo filter is `seq > after_seq`, `repository.py:1136`) — **not** per-recipient, with no addressing/tag/tree filter. `to:` is therefore **best-effort by construction**: a `to:` posted into a busy room can fall out of the 3-row window before the addressee's next turn, and there is **no per-recipient unread signal** for it. The `@`/tagged lane is unaffected (a real interrupt).

**The cheap, in-scope mitigation (ADOPTED):**

1. **one prompt rule** — *a `to:` is a **ROUTE**, not a delivery — it surfaces only if it is still in the room's recent window; use `@` when the work genuinely needs the recipient now*;
2. **an `unresolved` addressing warning is a DELIVERY FAILURE TO REPORT**, not a no-op — the sender must be told that the addressed name did not resolve.

**The two scope expansions are FLAGGED, NOT ABSORBED (Q-XR-11, D8):** ⚠️ **label swap recorded** — the architect's §6 table calls them **S-1 = "make `to:` wake"** and **S-2 = "per-recipient digest scope"**; the leader names them the other way round. Unambiguous titles: **(1) "`to:`-wakes"** (a durable enqueue on the addressed lane — turns `to:` from passive to waking; a product decision) and **(2) "per-recipient digest scope"** (a new read path over `room_messages.addressed_members` JSONB, `models.py:464-467` — no schema change, but new behaviour surface, which the KEEP list forbids). **Neither is absorbed by this lane.**

### T5.4 — the prompt-artifact set + the seal re-manifest (D5 — the v0.32.15 release-commit mechanism)

**The premise correction (A-6 / U-8):** the runtime guard `check_write` (`daemon/tools/prompt_artifacts.py:265`) fires at exactly **two runtime tool wire sites** (`daemon/tools/filesystem.py:1985`, `:2466`) — it does **not** guard a **release commit**; the DB is an **overrides-only** layer with no boot seeding (`daemon/services/prompt_version_service.py:120-152`: *"the template file stays the live fallback"*) ⇒ **the file is authoritative at the release level**. The precedent is in this very tree: commit `19e4c68b1` (author `giter`, LIVE in v0.32.15) edited `rule.md` + `workflow.md` + `tools_note.md`, re-pinned both seals and regenerated the **217-row** manifest **in one commit**. **This lane repeats that mechanism.** The plan's earlier "the lane cannot complete this alone / ship stale" fallback is **WITHDRAWN**.

**ALL FOUR stale-doctrine surfaces are corrected** — fixing only `rule.md` would leave the fleet mis-taught in the surface that matters most:

**1. `agents/ari/rule.md:270-272`** — the sentence currently reads:

```
  current work, so teammates can reach me. The Ari Room is the ONE system room
  per tree; I never create my own room for Ari-to-Ari work. A room post is a
  room message, not a direct instance message.
```

**After the edit:**

```
  current work, so teammates can reach me. The Ari Room is the ONE system room
  in the whole fleet; I never create my own room for Ari-to-Ari work. A room
  post is a room message, not a direct instance message.
```

(The change is "per tree" → "in the whole fleet" — the fleet-wide truth this lane ships. ⚠️ the sentence is **split across two lines** (`:270` ends "…the ONE system room", `:271` begins "per tree; …") ⇒ a single-line grep for "ONE system room per tree" returns **nothing** — the verification greps the two halves separately, POK `grep-01`.)

**2. `agents/ari/workflow.md:381-383`** — the **LOAD-BEARING** falsehood. Currently:

```
There is ONE predefined Ari Room per tree root (tree-scoping is the
technical limit of "one room"). An Ari instance NEVER creates its own room
for Ari-to-Ari work.
```

**After the edit:**

```
There is ONE predefined Ari Room for the whole fleet (the room is not
tree-scoped; every Ari in every tree shares it). An Ari instance NEVER
creates its own room for Ari-to-Ari work.
```

**3. `agents/ari/tools_note.md:1084-1086`** — currently:

```
`room_*` is my team-room surface: one predefined Ari Room per tree root,
where I post milestones and reach teammates by what they are working on.
```

**After the edit:**

```
`room_*` is my team-room surface: one predefined Ari Room for the whole
fleet, where I post milestones and reach teammates by what they are
working on.
```

**4. `agents/ari/tools_note.md:1115-1116`** — currently:

```
- ONE predefined Ari Room per tree, system-provisioned under a durable
  marker — I never create a room to shadow it.
```

**After the edit:**

```
- ONE predefined Ari Room for the whole fleet, system-provisioned under a
  durable marker — I never create a room to shadow it.
```

**5. `docs/guidelines/guideline-ari-room.md:37`** (the operator doctrine) — currently:

```
**Tree scoping is the technical limit of "one room".** "One predefined room" is one room *per tree root*: the room belongs to the tree, its owner is the tree root instance, and a new root is a new tree — therefore a new, empty room. An operator who expects one room across every tree on a host will be surprised; that expectation is wrong.
```

**After the edit:**

```
**The Ari Room is one room for the whole fleet.** "One predefined room" is one room per *database*: the room is system-owned (the sentinel), every Ari in every tree joins it, and a new tree joins the same room. An operator who expects a per-tree room will be surprised; that expectation is wrong.
```

**6. `docs/guidelines/guideline-ari-room.md:231`** — currently:

```
What is expected to surprise: the Ari Room will exist *only* per tree root (a second tree looks empty), and the room will consume one of the tree's 8 active-room slots from the first Ari spawn onward.
```

**After the edit:**

```
What is expected to surprise: the Ari Room exists **once for the whole fleet** (a second tree joins the same room, and its roster shows the other trees' Aris), and it consumes **no** tree's 8 active-room slots — the sentinel is its own budget group.
```

**5b. The guideline's WIDENED edit list — SEVENTEEN lines, not two (AMD-XR-27 + W7).**

The plan's earlier edit list (`:37` and `:231` only) was **INCOMPLETE**: `docs/guidelines/guideline-ari-room.md` carries a per-tree claim on **eleven further lines**, so with the two-line list the file would still assert "no room row for this tree root", "owner = tree root", "the tree's Ari Room" and "the room consumes one of the tree's 8 active-room slots" ⇒ the plan's own **AC5.15** ("none carries the per-tree doctrine") and **G5.9** would have been **FALSE**. The eleven further lines and their replacements are fixed here:

⚠️ **W7 — FOUR FURTHER LINES WERE STILL MISSING (the dispatch named three; the re-derivation at base `0f63e145d` finds FOUR).** The review's needle `for that tree` matches **TWO** lines, not one:

| line | the claim | the needle that finds it |
|---|---|---|
| `:4` | "ONE system-predefined room **per agent tree**" (the feature line) | `per agent tree` |
| `:83` | "only a *new* room can exist **for that tree** afterwards" (the P-close arm row) | `for that tree` |
| `:171` | "**no Ari Room is materialized for that tree**" (the foreign-owned marker row) | `for that tree` |
| `:210` | "the reclaim path is the first producer of `room_leave` events **for the tree**" (the room-events row) | `for the tree` |

⇒ The edit list is **SEVENTEEN** lines (13 + 4). The three needles `per agent tree`, `for that tree` and `for the tree` are added to **G5.9b**'s stale list — without them the gate could not SEE these four claims, so G5.9b would have printed `True` on a file that still carried them (the exact class of defect W7 found). ⚠️ **REVISION 5:** **G5.9b**'s stale list was **EXPANDED to all SEVENTEEN** phrases — **one needle per stale line**, each a verbatim fragment of that line's BEFORE text (the three broad needles above did **not** cover every stale line: `:214` and `:231` were invisible to them ⇒ the gate could print `True` on a file that still carried those claims). The seventeen per-line fragments are checked against the flattened file.

```text
docs/guidelines/guideline-ari-room.md — THE WIDENED EDIT LIST (17 lines, one per per-tree claim)
:4    BEFORE  **Feature:** the Ari Room + working-tags surface — ONE system-predefined room per agent tree, Ari-only best-effort auto-join at spawn, per-instance self-signed `working_tags`, and the `tag:` / `@` / `to:` addressing grammar.
      AFTER   **Feature:** the Ari Room + working-tags surface — ONE system-predefined room for the whole fleet, Ari-only best-effort auto-join at spawn, per-instance self-signed `working_tags`, and the `tag:` / `@` / `to:` addressing grammar.
:83   BEFORE  everything — purged means nonexistent; only a *new* room can exist for that tree afterwards
      AFTER   everything — purged means nonexistent; only a *new* room can exist for the fleet afterwards
:171  BEFORE  The observable consequence: **no Ari Room is materialized for that tree** — the skip is a WARNING, and there is no operator purge route to clear the bad row.
      AFTER   The observable consequence: **no Ari Room is materialized for the fleet** — the skip is a WARNING, and there is no operator purge route to clear the bad row.
:210  BEFORE  the reclaim path is the first producer of `room_leave` events for the tree.
      AFTER   the reclaim path is the first producer of `room_leave` events in the room.
:37   the headline doctrine — the edit is item 5 above (one room for the whole fleet)
:231  the surprise statement — the edit is item 6 above (once for the whole fleet)
:11   BEFORE  The Ari Room is the tree's standing team room: one chat-room that the machinery — not an agent, not an operator — provisions for the agent tree, joins every Ari instance into at spawn, and never adopts from a user-created room of the same name.
      AFTER   The Ari Room is the fleet's standing team room: one chat-room that the machinery — not an agent, not an operator — provisions once for the whole fleet, joins every Ari instance into at spawn, and never adopts from a user-created room of the same name.
:52   BEFORE      Absent: ABSENT - no room row for this tree root
      AFTER       Absent: ABSENT - no room row for the fleet's Ari Room
:64   BEFORE          system_kind='ari_room', owner = tree root, reads and posts allowed, never goes to ABSENT
      AFTER           system_kind='ari_room', owner = the system sentinel, reads and posts allowed, never goes to ABSENT
:78   BEFORE  | **Auto-join ON** | `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` absent or any non-disabling value (default) | an Ari spawn best-effort joins the tree's Ari Room; the result line carries at most one `auto-join:` line | nothing inert |
      AFTER   | **Auto-join ON** | `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` absent or any non-disabling value (default) | an Ari spawn best-effort joins the fleet's Ari Room; the result line carries at most one `auto-join:` line | nothing inert |
:80   BEFORE  | **Room ABSENT** | no marker row exists for this tree root | an Ari spawn materializes the room then joins it | reads and posts have nothing to address; no room exists to read |
      AFTER   | **Room ABSENT** | no marker row exists for the fleet's Ari Room | an Ari spawn materializes the room then joins it | reads and posts have nothing to address; no room exists to read |
:81   BEFORE  | **Room ACTIVE** | the marker row exists (`system_kind='ari_room'`, owner = tree root) | roster and log are live; the room consumes 1 of the tree's 8 active-room slots | nothing inert |
      AFTER   | **Room ACTIVE** | the marker row exists (`system_kind='ari_room'`, owner = the system sentinel) | roster and log are live; the room consumes no tree's active-room slots (the sentinel is its own budget group) | nothing inert |
:169  BEFORE  - **The name `ari-room` is reserved — exactly.** `room_create` refuses it with `reserved-room-name` before any DB touch. Case matters: `Ari-Room` is a different, legal user room. And a room created under *any other* name does not become the team room: an Ari instance never creates its own room for Ari-to-Ari work — the tree's Ari Room is the one home.
      AFTER   - **The name `ari-room` is reserved — exactly.** `room_create` refuses it with `reserved-room-name` before any DB touch. Case matters: `Ari-Room` is a different, legal user room. And a room created under *any other* name does not become the team room: an Ari instance never creates its own room for Ari-to-Ari work — the fleet's Ari Room is the one home.
:172  BEFORE  - **A tree at its active-room cap has no Ari Room.** The room consumes one of the tree's **8** active-room slots. At the cap, materialization fails *silently from the spawn's point of view* — the spawn still succeeds and the result line reads `auto-join: skipped (...)` (the exception class, e.g. the cap refusal). Close a room to free a slot.
      AFTER   - **A tree at its active-room cap still has the Ari Room.** The room is system-owned and consumes **no** tree's active-room slots — the sentinel is its own budget group. The remaining cap is the **global room's own 16-member cap** (15 effective Ari seats, the sentinel owning one): at that cap the auto-join is refused *silently from the spawn's point of view* — the spawn still succeeds and the result line reads `auto-join: skipped (...)` (the exception class, e.g. the cap refusal).
:205  BEFORE  **C. The live probe (owed once the daemon side is enabled — UNVERIFIED today).** From a tree whose daemon was started with both switches ON, spawn one Ari instance and confirm, in order: (1) the spawn result line begins `Successfully spawned instance:`; (2) at most one `auto-join:` line follows it, with `outcome=joined` (or a named skip reason); (3) the tree's room list now carries exactly one room whose marker is `ari_room`; (4) the instance's roster row shows its short id; (5) after `room_set_working_tags(tags=["<t>"])` the roster row shows the tag; (6) a second live instance posting `tag:<t>` reaches the first, and the first's self-post does not reach itself. A run that stops at (2) with a skip reason is **not** a green run.
      AFTER   **C. The live probe (owed once the daemon side is enabled — UNVERIFIED today).** From a tree whose daemon was started with both switches ON, spawn one Ari instance and confirm, in order: (1) the spawn result line begins `Successfully spawned instance:`; (2) at most one `auto-join:` line follows it, with `outcome=joined` (or a named skip reason); (3) the fleet's room list now carries exactly one room whose marker is `ari_room`; (4) the instance's roster row shows its short id; (5) after `room_set_working_tags(tags=["<t>"])` the roster row shows the tag; (6) a second live instance posting `tag:<t>` reaches the first, and the first's self-post does not reach itself. A run that stops at (2) with a skip reason is **not** a green run.
:214  BEFORE  - **"Nothing happened" path.** No Ari Room after a spawn → check, in order: (a) was the spawned instance an Ari (auto-join is Ari-only)? (b) is `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` OFF? (c) does the result line carry `auto-join: skipped (<...>)` — cap, DB error, or foreign-owned marker? (d) is the tree already at its 8 active-room cap?
      AFTER   - **"Nothing happened" path.** No Ari Room after a spawn → check, in order: (a) was the spawned instance an Ari (auto-join is Ari-only)? (b) is `ENSEMBLE_ROOM_AUTO_JOIN_ENABLED` OFF? (c) does the result line carry `auto-join: skipped (<...>)` — cap, DB error, or foreign-owned marker? (d) is the global room already at its 16-member cap (15 effective Ari seats)?
:229  BEFORE  **Has not happened yet — the lane must not be relied upon until it does.** The daemon-side surface is built by the commission's phase 2; this guideline documents a surface that, at writing time, exists only as prompt text, a frozen contract, and this document. The first genuine exercise will be the first Ari instance spawned from a phase-2 tree: it should be auto-joined, post its first milestone to the tree's Ari Room, sign its `working_tags`, and appear on the roster under its short id. That event — the spawn's `auto-join:` line plus the first milestone in the room — is the activation record, and it is owed to §5C before this file moves to `reviewed`.
      AFTER   **Has not happened yet — the lane must not be relied upon until it does.** The daemon-side surface is built by the commission's phase 2; this guideline documents a surface that, at writing time, exists only as prompt text, a frozen contract, and this document. The first genuine exercise will be the first Ari instance spawned from a phase-2 tree: it should be auto-joined, post its first milestone to the fleet's Ari Room, sign its `working_tags`, and appear on the roster under its short id. That event — the spawn's `auto-join:` line plus the first milestone in the room — is the activation record, and it is owed to §5C before this file moves to `reviewed`.
```

⚠️ **`docs/guidelines/README.md` is NOT in the edit set** — this lane edits an existing guideline and **adds no new guideline document**; the README's prose clause (`docs/guidelines/README.md:155` / `:159`) describes the document's topic and its `draft` status and carries **no** per-tree claim, so it stays true as written. The precedent `19e4c68b1` touched the README because it **ADDED** the guideline — not because the guideline's content changed. **The footprint does not include it, and the containment gate must show it unchanged.**

**The SECOND SEAL (D12) — a prompt edit re-pins BOTH seals, and the leader located the constants himself.**

There are **two** seals, not one:

| Seal | File | Rows this lane touches |
|---|---|---|
| the **seal map** | `tests/test_chart_image_delivery_e2e.py` — `SEALED_SHA_BASELINES`, `:1425` (**35 rows**) | **exactly TWO** — `agents/ari/workflow.md` (`:1461`) and `agents/ari/rule.md` (`:1518`) |
| the **manifest** | `agents/.prompt-artifacts.sha256` (**217 rows**) | **THREE** — `agents/ari/rule.md` (`:30`), `agents/ari/tools_note.md` (`:32`), `agents/ari/workflow.md` (`:33`) |

```text
THE SECOND SEAL (D12) — a prompt edit re-pins BOTH seals:
  seal map   tests/test_chart_image_delivery_e2e.py :: SEALED_SHA_BASELINES (:1425, 35 rows)
             -> EXACTLY TWO rows re-pinned: agents/ari/workflow.md (:1461), agents/ari/rule.md (:1518)
             -> agents/ari/tools_note.md has NO seal-map row (manifest row only)
             -> docs/guidelines/guideline-ari-room.md has NEITHER (it is not a prompt artifact)
  manifest   agents/.prompt-artifacts.sha256 (217 rows)
             -> THREE rows re-sealed: :30 agents/ari/rule.md, :32 agents/ari/tools_note.md, :33 agents/ari/workflow.md
  NOT touched by this class of edit:
             tests/unit/test_anomaly_report_duty_prompts.py :: SEAL_REPINNED_BASE_VALUES (:148) / SEAL_UNTOUCHED_BASE_VALUES (:189)
```

⚠️ **`agents/ari/tools_note.md` has NO seal-map row** — it is in the manifest only. The plan's earlier hedge ("plus `agents/ari/tools_note.md` **if** its row is in the map") is **RESOLVED**: it is **not** in the map ⇒ the seal map re-pin is **exactly two rows**. ⚠️ **`docs/guidelines/guideline-ari-room.md` has NEITHER** — it is not a prompt artifact ⇒ editing it needs **no** re-seal at all.

**The house re-pin format (the precedent `19e4c68b1`, author `giter`, LIVE in v0.32.15).** Each re-pinned row keeps a **prior-value comment block above it**: the prior sha, the reason, and the explicit note that the other rows keep their values. The precedent re-pinned exactly two rows (`workflow.md` → `2ca3cd31…`, `rule.md` → `e906eebc…`) with that block and regenerated the manifest to 217 rows **in the same commit**.

⚠️ **Do NOT touch `SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES`** (the historic base partition, `tests/unit/test_anomaly_report_duty_prompts.py:148` / `:189`). That file only **reads** the seal map **by AST** (`:285-302`) and its duty-block pin is **content-based** (`text.endswith(DUTY_BLOCK)`, with `DUTY_BLOCK_SHA256` computed from the constant at `:76`) ⇒ an edit **above** the trailing duty block **cannot** disturb it. Re-pinning the historic bases would be a **false** claim — those bases are the *pre-prior-lane* partition, not this lane's.

**The exact re-seal procedure (by tool/script name — the implementer runs this, in this order):**

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room
# 1) EDIT the prompt surfaces (the four doctrine surfaces of T5.4 §1–§4 and §5b).
# 2) RE-PIN the seal-map rows — EXACTLY TWO — with the prior-value comment block
#    above each (prior sha + the reason + "the other 33 rows keep their values"):
#      tests/test_chart_image_delivery_e2e.py  ->  agents/ari/workflow.md (:1461)
#      tests/test_chart_image_delivery_e2e.py  ->  agents/ari/rule.md    (:1518)
#    DO NOT touch SEAL_REPINNED_BASE_VALUES / SEAL_UNTOUCHED_BASE_VALUES.
# 3) REGENERATE the manifest with the house generator (bare = regenerate):
python3 scripts/protection/generate_prompt_artifact_baseline.py
# 4) VERIFY the manifest is clean against the tree, and still 217 rows:
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
wc -l < agents/.prompt-artifacts.sha256                       # expect 217
# 5) VERIFY the PINPOINT LOOP: manifest == seal == sha256sum, for every changed artifact:
for rel in agents/ari/rule.md agents/ari/tools_note.md agents/ari/workflow.md; do
  m=$(grep -F "  $rel" agents/.prompt-artifacts.sha256 | awk '{print $1}')
  s=$(python3 -c "import ast,pathlib;print(ast.literal_eval([n.value for n in ast.parse(pathlib.Path('tests/test_chart_image_delivery_e2e.py').read_text()).body if isinstance(n,ast.AnnAssign) and getattr(n.target,'id',None)=='SEALED_SHA_BASELINES'][0])['$rel'])" 2>/dev/null || echo NONE)
  h=$(sha256sum "$rel" | awk '{print $1}')
  echo "$rel manifest=$m seal=$s sha256=$h"
done
#   Every changed artifact with a seal-map row must show manifest == seal == sha256sum.
#   agents/ari/tools_note.md has NO seal row => manifest == sha256sum only (seal=NONE).
# 6) RUN the duty / grant-pin / seal / aegis-baseline tests:
python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py -q
python3 -m pytest tests/test_chart_image_delivery_e2e.py -q
```

**The manifest (`agents/.prompt-artifacts.sha256`) is regenerated in the SAME commit** — by the house generator `scripts/protection/generate_prompt_artifact_baseline.py` (bare invocation = regenerate; `--check --tree <dir>` = read-only verify; the script's usage block states "Exit codes (--check): 0 = clean or baseline absent · 1 = drift found").

⚠️ **The row count stays 217** — the edits change **values**, not rows (no artifact is added or removed). The changed rows are `:30` (`agents/ari/rule.md`), `:32` (`agents/ari/tools_note.md`) and `:33` (`agents/ari/workflow.md`). The generator is the **single source** for the artifact set (`daemon/tools/prompt_artifacts.py`'s `VERSIONED_PROMPT_ARTIFACTS`) — the script never duplicates the set — so **never hand-edit the manifest**; regenerate it.

**The duty block is untouched:** `## Reporting Anomalies` (`agents/ari/rule.md:333-337`, block sha `da18f1f9…`, pinned by `tests/unit/test_anomaly_report_duty_prompts.py:362-395` — **note the path: `tests/unit/`, with NO `tools/` segment**) is never moved, never edited, always LAST.

**The release-note item — REPLACED (D13 / Q-XR-9 RESOLVED).** The old item (*"a read-only check is under way … if it does, the human approval lane must **select the new version post-promote**"*) is **withdrawn**: the check was run against live (read-only, 2026-12-03T23:45:15Z) and the answer is **NO** — `ari/rule` has **ZERO** `prompt_versions` rows and `ari/workflow` has **8** rows, **all** `is_selected=0`, **none** approved (the `pending_approval` v8 row is **never served**); the loader is **overrides-only** (`daemon/loader.py:430-438`) and resolves **per instance-load**. The release notes now carry, verbatim:

```
PROMPT-ARTIFACT EFFECTIVENESS — the four doctrine surfaces ship in this release and
are effective at next Ari instance load; the pending ari/workflow v8 row is unrelated
and remains unserved. No human approval-lane action is required.
```

**The loader-instantiation caveat (D13) — this is a DISCLOSURE, not a blocker.** The resolution happens **per instance load** (spawn / restore / reconstruction — `daemon/loader.py:264-300` and its four call sites `daemon/services/instance_lifecycle.py:2098`, `:4561`, `daemon/repositories/instance/…`/`daemon/persistence.py:1064`, `:1141`), **not per turn**. ⇒ **the fleet's already-running Ari instances keep the OLD per-tree doctrine until they reload.** The doctrine fix is therefore **not instantaneous at the promote** — the release notes must say so, and the operator must expect the stale doctrine to persist in the running fleet until the next load of each instance.

**The prompt rule the `to:` correction needs (D8) rides the same commit:** one sentence added to the Ari Room doctrine — *a `to:` is a **ROUTE**, not a delivery: it surfaces only if it is still in the room's recent window; use `@` when the work genuinely needs the recipient now.* (The implementer places it in the same surface as the other four edits and names the placement in the phase report.)

**S7 — THE SENTINEL IS NEVER AN ADDRESSEE (rides the same commit).** The materialization seeds the global room's owner row with `owner_member_name="system"` ⇒ the roster renders a member called **`system`**. The sentinel is **machinery, not a participant**: it has no `Instance` row, it never posts, it never decides, it never replies. ⇒ **Never address it** — neither `to: system` nor `@system` — and the Ari Room doctrine says so explicitly: *the `system` row in the roster is the machinery's own seat; it is not a participant — never address it.* The sentence lands in the same four prompt surfaces + the operator guideline as the other D5 edits (the guideline's `:11` replacement carries it — so the guideline's edit-list stays at **SEVENTEEN** lines; no new line is added).

**Placement constraint (B9-cheap / G5.9 exact count):** the S7 sentence must be authored WITHOUT the phrase "for the whole fleet" (and without "in the whole fleet"), so it does not inflate G5.9's `flat(...).count('for the whole fleet')` expectation (tools_note.md expects exactly **2**). If a surface's S7 wording needs the fleet-wide qualifier, it must use a different phrasing (e.g. "the fleet-wide room's `system` seat") that does not contain the counted substring.


### T5.5 — the changed-path containment check (W8 — the EXPLICIT declared set)

**The gate's input is the EXPLICIT declared set below** — the union of the five
phases' footprints. ⚠️ **W8 — the earlier form was a WILDCARD regex**
(`grep -vE '^(A|M)\s+(…|tests/)'`): it whitelisted the **whole `tests/` tree**
and the **planning directory**, so a stray test file (or a stray file in the
plan's own directory) could never be reported as a leak ⇒ the gate was
**vacuous** exactly where it was supposed to be strict. The form below matches
the changed paths against the **EXPLICIT list**, one path per line — a test
path is only allowed if it is **declared by name**.

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room
PRE_CUT_TIP="780d467e6"   # the origin/latest tip RECORDED at cut time (SUBSTITUTED by the giter)
TAG_OR_HEAD="<THE-INTEGRATION-TIP-M>"   # the `--no-ff` MERGE sha (SUBSTITUTED by the giter)
#   ⚠️ REVISION 11 (R11-1) — THE COMPARISON IS SCOPED TO **THE LANE'S OWN COMMITS**.
#   FOREIGN commit `9652bab8c` (another lane's test-hygiene fix; it sits BETWEEN this
#   lane's P2 and P3) RODE this branch mid-lane. Its two own paths
#   (`tests/test_prompt_approval_service.py` + `tests/test_prompt_version_resolution.py`)
#   are EXCLUDED from this lane's containment: declaring them as this lane's work would
#   be dishonest, and the commit's drop-vs-carry resolution belongs to the RELEASE-CUT
#   (`decisions.md` §7's revision-11 line), NOT to this gate.
#   ⚠️ REVISION 12b (AMD-XR-67) — THE CONTAINMENT COMPARISON IS THE **CUT-TIME FORM**.
#   The lane's base moves TWICE more before the release cut (a REPLAY of the lane's commits
#   onto the fresh `origin/latest`, then a `--no-ff` MERGE commit), so the literal lane-tip
#   anchor `391be635c` is STALE, and the merge-base form goes VACUOUS after the merge
#   (`merge-base(origin/latest, HEAD) == HEAD` then ⇒ an EMPTY diff ⇒ an EMPTY leak list
#   that proves NOTHING — the revision-5 R1 vacuity class, one level up).
#   ⚠️ `<PRE_CUT_TIP>` AND `<TAG_OR_HEAD>` ARE **SUBSTITUTION TOKENS, NOT SHELL SYNTAX**.
#   The giter RECORDS the `origin/latest` tip at cut time and substitutes it for
#   `<PRE_CUT_TIP>`; it substitutes the integration tip M (the `--no-ff` merge sha) for
#   `<TAG_OR_HEAD>`; and it REPORTS both substituted shas with the result. NO plan-held sha
#   may stand in for either token — a placeholder that can be satisfied vacuously is
#   forbidden (the R1 class).
#   ⚠️ `<TAG_OR_HEAD>` = **M, the INTEGRATION TIP** — the `--no-ff` merge commit. The
#   post-tip version-BUMP commit B (the house 4-file version convention) is NOT part of the
#   lane's feature footprint: including it would report `daemon/__init__.py`,
#   `pyproject.toml`, `tests/test_api.py` and `uv.lock` as FOUR false leaks — the R1
#   false-leak defect class verbatim. The bump's own fileset is the ceremony lane's check.
#   ⚠️ REVISION 12b (AMD-XR-67) — **THREE EXEMPTION CLASSES**, all of them LANE
#   DOCUMENTATION / EVIDENCE, NEVER feature paths:
#     (i)   the plan's OWN directory (`.agents/shared/planning/`);
#     (ii)  the approver's own liveness pointer (`.agents/approver/`);
#     (iii) the tester's THREE lane-EVIDENCE files (tracked by convention — the repo
#           carries 2574 RESULTS + 498 LESSONS files — but NOT feature paths):
#           `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`,
#           `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md`,
#           `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md`.
#   NONE of the three is a deliverable ⇒ **THE DECLARED SET STAYS 33** (the feature paths).
PRE_CUT_TIP="780d467e6"   # the origin/latest tip RECORDED at cut time (SUBSTITUTED by the giter)
TAG_OR_HEAD="<THE-INTEGRATION-TIP-M>"   # the `--no-ff` MERGE sha (SUBSTITUTED by the giter)
git diff --name-status "$PRE_CUT_TIP" "$TAG_OR_HEAD" -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' '.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md' > /tmp/changed_paths.txt
#   ⚠️ THE **PRE-CUT EQUIVALENT** — VALID TODAY, NON-VACUOUS NOW (the RECORDED merge-base):
#   `9a08a2c10` is the recorded merge-base of `origin/latest` and `HEAD` (the origin/latest
#   tip at this lane's rebase point) ⇒ the diff is the lane's OWN commits ONLY.
#   ITS EXPECTED OUTPUT: **36 changed paths BEFORE the three evidence exclusions, 33 after**
#   (the three evidence files land with the giter's copy + commit). TODAY, before that copy,
#   the same command reads **33 = 33, LEAKS EMPTY**.
git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' '.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
#   ⚠️ R9-1 — THE EXPLICIT DECLARED SET GREW TO **29** ENTRIES (was 28).
#   The added entry is `tests/unit/tools/test_room_default_system_room.py`
#   (Phase 4's **CREATE** — declared at phase4-plan.md §2 and run by G4.6):
#   it appears in the release diff, so it MUST be declared or the containment
#   gate reads it as a LEAK. It was the ONLY path in the union that no
#   declared set carried (the union-minus-declared check returned exactly it).
#   ⚠️ R10-1 — THE EXPLICIT DECLARED SET IS NOW **30** ENTRIES (was 29).
#   The added entry is `tests/unit/tools/fixtures/module_level_inputs_c_base.json`
#   (Phase 4's **T4.3 INVALIDATES** it — the three `room_id` inputs become OPTIONAL,
#   so the fixture's `room` factory entry must be REGENERATED in the SAME COMMIT as
#   the schema change). It is in the release diff ⇒ it MUST be declared or the
#   containment gate reads it as a LEAK.
#   FLAT SORTED POSITION: after `tests/unit/services/test_room_delivery.py` and
#   BEFORE `tests/unit/tools/test_instance_auto_join.py`.
#   ⚠️ REVISION 12a (AMD-XR-65) — THE EXPLICIT DECLARED SET IS NOW **33** ENTRIES (was 30).
#   The THREE added entries are the tester's POST-FREEZE re-stamp: the two room packs
#   (`EXPECTED_NODES` a1a **119→122** at `:58`; a1b **161→160** at `:62` — the −1 is the
#   legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip`) plus the pack
#   ledger `.agents/tester/PACKS.md` (rows 323/337). The functional gate PASSED
#   (NET-NEW = ∅); the packs failed their SLICING PROOF only because the lane added and
#   removed tests. FLAT SORTED POSITION: `.agents/tester/PACKS.md` sorts FIRST (a leading
#   dot sorts before letters) and the two `test/packs/…` paths sort BEFORE every `tests/…`
#   path (`test/` < `tests/`).
cat > /tmp/declared_paths.txt <<'EOF'
.agents/tester/PACKS.md
daemon/manager.py
daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql
daemon/repositories/room/membership.py
daemon/repositories/room/models.py
daemon/repositories/room/repository.py
daemon/repositories/room/service.py
daemon/services/joined_room_context.py
daemon/services/room_delivery.py
daemon/services/room_gc.py
daemon/tools/instance.py
daemon/tools/room.py
agents/.prompt-artifacts.sha256
agents/ari/rule.md
agents/ari/tools_note.md
agents/ari/workflow.md
docs/guidelines/guideline-ari-room.md
test/packs/group_chat_room_a1a_repo_pins_unit_test.sh
test/packs/group_chat_room_a1b_router_service_tool_pins_unit_test.sh
tests/helpers/migration_execution.py
tests/test_chart_image_delivery_e2e.py
tests/unit/repositories/test_room_membership.py
tests/unit/repositories/test_room_migration_runner_execution.py
tests/unit/repositories/test_room_models_and_migration.py
tests/unit/repositories/test_room_repository.py
tests/unit/repositories/test_room_system_room_global.py
tests/unit/repositories/test_room_system_room_index_guard.py
tests/unit/services/test_joined_room_context.py
tests/unit/services/test_room_delivery.py
tests/unit/tools/fixtures/module_level_inputs_c_base.json
tests/unit/tools/test_instance_auto_join.py
tests/unit/tools/test_room_default_system_room.py
tests/unit/tools/test_spawn_room_join.py
EOF
# ⚠️ REVISION 12b (AMD-XR-67) — **THREE EXEMPTION CLASSES**: (i) the plan's OWN
#   directory (its content is the plan); (ii) the approver's own liveness pointer
#   (`.agents/approver/`); (iii) the tester's THREE lane-EVIDENCE files (lane
#   documentation/evidence — tracked by convention, NEVER a deliverable). The cut-time
#   pathspec above already excludes ALL THREE (that is why /tmp/changed_planning.txt is
#   EMPTY by construction); the `grep -vE` below is the belt-and-braces form of the SAME
#   exemption.
#   ⚠️ REVISION 5 (R1) — the migration filename was MISSPELLED here
#   ('…_add_chatrooms_system_kind_active.sql', missing the 'uq_' segment) while every
#   other site spells '…_add_chatrooms_uq_system_kind_active.sql' => the comm -23 below
#   would have printed a FALSE LEAK on a CORRECT implementation. Corrected.
grep -E '^\.agents/shared/planning/cross-tree-ari-room/' /tmp/changed_paths.txt \
  | awk '{print $2}' | sort -u > /tmp/changed_planning.txt
awk '{print $2}' /tmp/changed_paths.txt \
  | grep -vE '^(\.agents/shared/planning/cross-tree-ari-room/|\.agents/approver/|\.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate\.md|\.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check\.md|\.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps\.md)' | sort -u > /tmp/changed_sorted.txt
sort -u /tmp/declared_paths.txt > /tmp/declared_sorted.txt
echo "--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---"
comm -23 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
echo "--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---"
comm -13 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
# EMPTY leak list = the footprint is exactly as declared. Any leak line = an
# undeclared path (R-XR-18).
```

**The rule:** an undeclared path fails the gate. The plan documents the
footprint; the implementer declares any **split** of the security-leg test file
in the containment report (the analysis §10 allows the implementer's choice,
provided it is declared).



**The widened paths and WHY each one is in the set** (the reviewer reads this table — the plan's earlier footprint was unsatisfiable with its own acceptance criteria):

| Path | Why it is in the footprint |
|---|---|
| `daemon/services/room_delivery.py` | **D4** — the terminal-member notice target (`:909`) re-pointed at the member's own tree root |
| `daemon/tools/room.py` | **D4** — the `room_task_decision` owner gate (`:1210`); (Phase 4 also owns the three input classes + the resolver here) |
| `agents/ari/workflow.md` | **D5** — the load-bearing stale doctrine (`:381`) |
| `agents/ari/tools_note.md` | **D5** — `:1085` and `:1115` |
| `docs/guidelines/guideline-ari-room.md` | **D5** — the **widened** per-tree edit list: `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:169`, `:172`, `:205`, `:214`, `:229`, `:231` (T5.4 §5b; AMD-XR-27). **Not a prompt artifact ⇒ no seal row, no manifest row.** |
| `agents/.prompt-artifacts.sha256` | **D5** — the re-seal (rows `:30`, `:32`, `:33`; the count stays 217) |
| `tests/unit/test_anomaly_report_duty_prompts.py` | **NOT MODIFIED** — the historic base partition (`SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES`, `:148` / `:189`) is **not** re-pinned by this class of edit; the file only reads the seal map by AST (`:285-302`) and its duty-block pin is content-based |
| `tests/test_chart_image_delivery_e2e.py` | **D5** — the **seal map** (`:1425`, `:1461`, `:1518`) — without it the legitimate change reads as a LEAK |
| `docs/guidelines/README.md` | **NOT MODIFIED** — this lane edits an existing guideline and adds **no** new guideline document; the README's clause (`:155` / `:159`) stays true and carries no per-tree claim. The containment gate must show it **unchanged** |
| `tests/unit/tools/test_instance_auto_join.py`, `tests/unit/repositories/test_room_repository.py` | **A-7** — the SQLite test-DB re-pins (Phase 1's T1.11) |
| `tests/unit/tools/test_room_default_system_room.py` | **Phase 4's CREATE** — the default-room resolver's behavioural tests (B7(c)). It is a **NEW** file in the release diff ⇒ it must be **DECLARED** (R9-1) or the containment gate reads it as a leak. **Declared here, and only here** — the sibling's copies (overview §2.3, the ledger's XR-C-30) must mirror this exact path. |
| `tests/unit/tools/fixtures/module_level_inputs_c_base.json` | **Phase 4's T4.3** — the fixture that pins the room tool's **agent-visible** input schema is **INVALIDATED** by T4.3 (the three `room_id` inputs become OPTIONAL) and is **REGENERATED in the SAME COMMIT** as the schema change (the repo's own precedent; the landed implementation regenerated exactly the **three** `room_id`-carrying verbs). It is in the release diff ⇒ it must be **DECLARED** (R10-1) or the containment gate reads it as a leak. **Declared here, and only here** — the sibling's copies (overview §2.3, the ledger's XR-C-30) must mirror this exact path. |
| `daemon/manager.py` | **D2** — the **guarded** index creation (Phase 1's T1.9), **not** a shared-list statement |
| `daemon/repositories/room/repository.py` | the scope-keyed APIs (Phase 1's T1.8) + the room-state filter (Phase 3's T3.7) + the payload's `system_kind` (Phase 2's T2.10) |

### T5.6 — the retention statement (D-XR-12) — the release report must contain it

The report states, in these terms:

1. **Room-row accumulation dissolves** — at most one ACTIVE system room per `system_kind` is representable (the Phase-1 index), so the per-tree accumulation concern is **bounded by construction**.
2. **The remaining unbounded surface is the global room's append-only `room_messages`** — there is **no per-room message cap and no message-history sweeper** for ANY room; the whole-room purge (`repository.py:1212-1307`) is the only bound. ⚠️ **R-W12 CHANGED THIS ITEM — the purge-immunity is now STRUCTURAL, not CONDITIONAL.** Before R-W12 the immunity was an accident: P-idle's participant set treats a **MISSING** `Instance` row as **not alive** (`daemon/services/room_gc.py:476-486`) and the sentinel has **no** row ⇒ the global room **was** purge-eligible once no Ari was alive, and only the *cursor guard* (`repository.py:1645-1688`) kept it alive — a data accident, not a guarantee. **R-W12 adds a structural skip (T5.8): a room with `system_kind IS NOT NULL` never becomes a P-idle candidate** ⇒ the global room is **structurally** immune to P-idle, and (never being closed) to P-close as well. ⇒ **The consequence is that the global room's message history is UNBOUNDED** — it is never purged and never capped. **Q-XR-4 stays DEFERRED** (the commission: "don't build a purge unprompted"); the escalation is recorded as **Q-XR-14** in `decisions.md`. ⚠️ **A retired legacy system room is NOT immune**: it is `closed` and the **P-close** arm purges it 14 days later — that is how the retired rows are reclaimed.
3. **A bound is DEFERRED, not built** (Q-XR-4) — the commission says "don't build a purge unprompted". Reads stay bounded: digest 3 × 160 chars, read limit 200, post body ≤ 4000, per-turn post budget. ⚠️ **R-W12 MAKES THIS ITEM LOAD-BEARING:** the structural GC skip means the global room's history is now unbounded **by construction** ⇒ the deferred bound is the only thing standing between the fleet and an unbounded log. **Q-XR-14** (new) escalates it as an Emperor item; it is **not** built in this lane.
4. **Terminal-member reclaim is KEPT unchanged** — and it is now the **only** roster bound, which makes it load-bearing: the 16-cap conjunct and the reclaim are what keep the global roster ≈ live Aris. ⚠️ **The effective capacity is 15 Ari seats (D10)** — `ROOM_MAX_MEMBERS=16` counts ACTIVE rows **owner included** (`membership.py:11`, `:39`) and the sentinel's permanent owner row consumes one ⇒ **15 live Ari seats**, disclosed, no change.
5. ⚠️ **REVISION 12 — the steady-state COST WINDOW (the retention statement's cost clause).** Until P-close purges the retired legacy rows (**≤14d**), **every Ari spawn pays N legacy member-row reads + a batched agent-id query + per-member status lookups under the global lock**; the **"free steady state" claim covers only the index probe**.


**The RELEASE-NOTE FRAGMENTS (revision 12a — the functional gate's results; AMD-XR-65).** ⚠️ **Four fragments, each verbatim-able into the release notes:**

**(a) The protected-target REFUTATION — ship as DISCLOSED, an Emperor item:**

```
CROSS-TREE WAKE vs PROTECTED TARGETS — no room-surface protection concept
exists (grep -c protect: room_delivery.py = 0, room.py = 0; instance_ops.py
= 106, and its protected-target concept governs destructive instance_ops
acts only) — a cross-tree @-mention therefore DOES wake a protected
idle/waiting instance. DISCLOSED; escalated to the Emperor.
```

**(b) The D4 refusal-token nuance:**

```
D4 REFUSAL TOKENS — a non-Ari root HOLDING a membership row in the global
room is refused `not-the-owner` (the membership gate is structural; it
carries no agent-id conjunct), NOT `not-a-member`; both refusals leave
ZERO state change.
```

**(c) The dual-side verdict (the tester's functional gate):**

```
DUAL-SIDE VERDICT (tests/unit) — HEAD 31,798 vs BASE 31,698 collected
nodes; COMMON 249 reds; BASE-only 204 (archive artefacts); HEAD-only 6
(3 flaky, 3 out-of-lane with empty diffs); all five red families are
base-attributable by execution — NET-NEW = 0.
```

**(d) The two base-inherited seal-gate FAILs:**

```
BASE-INHERITED SEAL GATE FAILS — the G5.4 duty leg and the G5.9 seal leg
are red at BASE too; carried as the FRONT DOOR's ceremony decision.
```

### T5.7 — the rollback runbook item (A-14.7)

**The hazard:** rolling back to the **old** binary **with the index live** makes the old per-tree `create_room` violate `uq_chatrooms_system_kind_active` ⇒ the old auto-join degrades to a **stamped skip** (`joined_room_context.py:308-319`: `auto-join: skipped (RoomError)`) — **fail-closed, no crash** — but the fleet silently loses its Ari Room until the new binary returns.

**The runbook item (the release notes carry it verbatim):**

```
ROLLBACK NOTE — the system-room unique index (uq_chatrooms_system_kind_active)
survives a binary rollback: the OLD per-tree create_room violates it, so
auto-join degrades to a stamped skip (fail-closed, no crash). If a rollback
must be clean, drop the index FIRST:
  DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
(That is the Phase-1 DOWN — additive-only, safe at any time.) The index is
re-created by the guarded path at the next boot.
```

**The check that must pass before the promote:** the operator confirms the index's presence/absence state on the live DB (read-only), so the rollback decision is informed.

---

### T5.8 — the GC immunity for the SYSTEM rooms (leader ruling **R-W12**)

**Path:** `daemon/services/room_gc.py` — the P-idle candidate assembly.

**The ruling (R-W12, APPROVED):** the global system room must be **structurally
immune** to the P-idle GC. Today it is only **conditionally** immune (A-13):
the sentinel's owner is the sentinel, which has **no** `Instance` row ⇒ the
liveness predicate ("non-terminal participants among members ∪ owner ∪
owner-ancestry") finds nothing alive ⇒ the global room **is** purge-eligible
once no Ari is alive, and only the *cursor guard* (one undelivered tagged row)
keeps it alive. That is a **conditional** guarantee resting on a data accident.

**BOTH candidate sites are verified here — and the reviewer's "one line" is
CONFIRMED, with the reason:**

| # | Site (re-derived at base `0f63e145d`) | What it does | Does it need the skip? |
|---|---|---|---|
| 1 | `room_gc.py:377-383` — the **P-idle candidate append** (`for room in active_rooms:` … `idle_candidates.append({…})`) | decides WHICH rooms become P-idle candidates | **YES — ONE LINE, load-bearing.** The skip goes here: a system room never becomes a candidate ⇒ it is never purged, and it never even reaches the liveness map. |
| 2 | `room_gc.py:467-520` — `_liveness_map` | computes the alive-participant set **for the candidates only** (`wanted = {c["room_id"] for c in candidates}` at `:487-488`, where `candidates` is the `idle_candidates` list) | **NO — no change needed.** A system room skipped at site 1 is **never** in `idle_candidates`, hence never in `wanted`, hence never reaches this function. A defensive guard here would be harmless but is **not** load-bearing and is **not** added. |

⇒ **The skip is ONE line, at site 1.** (The reviewer's "one line" is confirmed;
the plan records WHICH line, and why site 2 needs none.)

**The code (verbatim — ONE line, plus its comment):**

```python
        # ── P-idle ────────────────────────────────────────────────────
        idle_candidates: list[dict[str, Any]] = []
        for room in active_rooms:
            # SYSTEM-LEVEL COMMISSION #2 (R-W12): a SYSTEM room is never
            # P-idle-purgeable. The global room's owner is the sentinel,
            # which has no Instance row => the liveness predicate would
            # find nothing alive => the global room would be purged as
            # soon as no Ari is alive. ONE line, at the candidate-append
            # site (the _liveness_map site needs no change: it only ever
            # sees rooms that already became candidates).
            if room.get("system_kind") is not None:
                continue
            activity = _parse_iso(room.get("last_post_at")) or _parse_iso(
                room.get("created_at")
            )
```

**Why `room.get("system_kind")` works:** `list_rooms_by_state` returns
`room_payload(r)` (`daemon/repositories/room/repository.py:1465-1477`), and
**Phase 2's T2.11 adds `system_kind` to `room_payload`** ⇒ the GC's room rows
carry the kind from Phase 2 onward. ⚠️ **The implementer verifies this at the
code** (the `system_kind` key is present in the payload the GC receives) and
states it in the phase report — if the key is absent, the skip is a **silent
no-op** and the whole ruling is void.
⚠️ **REVISION 5 — THE ORDERING IS ENFORCED (the GC-ordering hazard).** The skip
**no-ops** if it is applied **before** `room_payload` carries `system_kind`
(Phase 2's addition) — the key would simply be absent and the ruling would be
void. ⇒ **Phase 2 → Phase 3/5 is strict:** this task lands **after** Phase 2's
T2.11 (`room_payload` gains `system_kind`) **and after** Phase 3's reconcile
(the legacy ACTIVE rows are retired, which is what bounds the kind-only
widening above). The enforcement is recorded in `plan-overview.md` §6.1's
strict-ordering list, in this phase's §5 **Depends on**, and in the GC proof
(the normal idle room is still purged ⇒ the skip discriminates, it does not
blank the arm).

**The P-close path is DELIBERATELY NOT skipped.** A **retired** legacy system
room is `state='closed'` and is purged by the **P-close** arm 14 days later —
that is how the retired rows are finally reclaimed. The **global** room is never
closed (`close_room`'s owner-equality check is unreachable for the sentinel) ⇒
it is never P-close-purged either. ⇒ **The global room is not reclaimed by
EITHER arm — it is never closed, so P-close never reaches it — and P-close
STILL reclaims CLOSED system rooms BY DESIGN (INTENDED).** ⚠️ **REVISION 5
(N10) — the earlier "immune to BOTH arms" phrasing is SOFTENED:** the immunity
is structural against the **P-idle** arm; the P-close arm's reclamation of
**CLOSED** system rooms is intended behaviour (that is how the retired legacy
rows are reclaimed), not a gap in the ruling.

⚠️ **REVISION 5 (N10) — THE WIDENING IS DISCLOSED.** The skip is **kind-only**
(`room.get("system_kind") is not None`), so it is **not** scoped to the global
room: a **still-ACTIVE legacy per-tree** `ari_room` row is **also** P-idle-immune
until the reconcile retires it. That is **bounded** (Phase 3's N-general
reconcile retires **every** legacy ACTIVE row — D11), **fail-closed** (the room
is kept, never dropped), and it **protects the legacy tag metadata** from a
P-idle purge before the reconcile can disclose it. It is **disclosed**, not
fixed: narrowing the skip to the sentinel-scoped room would need the scope key
in the GC's candidate row, and the GC's candidate assembly is deliberately kept
to **ONE line** (R-W12 / D17 — the leader's ruling).

**The named proof (R-W12):** **"P-idle GC with zero live members does NOT purge
the global system room; a normal idle room IS still purged."** The fixture: two
rooms — the global system room (sentinel-owned, **zero** live members, idle
beyond the 72h cutoff) and a normal room with the same idle age and zero live
members ⇒ a P-idle sweep leaves the global room **in place** and purges the
normal one.

**The gate:** **G5.11** (in §4).

**The CONSEQUENCE — disclosed, and it is an Emperor item:** the global room's
**message history is now unbounded** — no GC, no purge, no cap. That is
**Q-XR-4**'s question ("if room rows or message history need a bound, say so")
and the commission's instruction was **"don't build a purge unprompted"** ⇒
**Q-XR-4 stays DEFERRED**, the consequence is disclosed here and in the
retention statement (T5.6), and the escalation is recorded as **Q-XR-14** in
`decisions.md`. **The R-W12 ruling creates this residual; it does not resolve
it.**


## 4. Verification steps

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room

# G5.1 — the ten named proofs exist and pass
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \
  | grep -E 'test_non_ari_cannot_read_global_room|test_non_member_ari_cannot_read_global_room|test_non_ari_cannot_join_global_room|test_member_ari_cross_tree_reads_and_posts|test_owner_ancestry_grants_nothing_on_system_room|test_no_other_room_predicate_moved|test_tree_lists_never_contain_system_room|test_unresolvable_root_still_fails_closed_on_system_room|test_reconcile_carries_only_live_ari_members|test_global_room_cannot_be_closed'
# expect EXACTLY TEN names, one each

# G5.2 — the cross-tree wake test (+ C2's PER-SITE tagged-terminal notice proof)
python3 -m pytest tests/unit/services/test_room_delivery.py -q -k cross_tree
python3 -m pytest tests/unit/services/test_room_delivery.py --collect-only -q \
  | grep -cE 'test_tagged_terminal_notice_at_'   # expect 4 (C2 — one per site)
#   ⚠️ REVISION 8a — the command COUNTS (`grep -cE`); the old `grep -E` printed
#   the matching LINES, so the gate asserted nothing (a reviewer had to count
#   them by eye). ⚠️ E12 — the collection source is the NAMED HOST FILE
#   `tests/unit/services/test_room_delivery.py` (Phase 3 owns the four proofs
#   there); the count stays 4.
#   C2: the notice target is re-pointed at ALL FOUR live sites
#   (room_delivery.py:498-503, :733-741, :909, :1435-1442) and the proof is
#   asserted PER SITE — one assertion per site, not one for the family.
#   Named proofs (B9): test_tagged_terminal_notice_at_tagged_lane,
#   _at_cas_miss_reroute, _at_addressed_terminal, _at_boot_pass
#   (shared prefix `test_tagged_terminal_notice_at_`).

# G5.3 — the prior lane's delivery pins are UNMODIFIED and green
git diff 0f63e145d -- tests/unit/services/test_room_delivery.py | grep -E '^-[^-]' | head   # expect EMPTY (additions only)
python3 -m pytest tests/unit/services/test_room_delivery.py -q

# G5.4 — the prompt artifact (approval-lane gated)
grep -n 'The Ari Room is the ONE system room' agents/ari/rule.md     # expect 1
grep -n 'per tree' agents/ari/rule.md                                # expect EMPTY
grep -c 'agents/ari/rule.md' agents/.prompt-artifacts.sha256         # expect 1
python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py -q   # NOTE: tests/unit/, NO tools/ segment (AMD-XR-20)

# G5.5 — the containment check (W8 — the EXPLICIT declared set; §3.5's block)
#   ⚠️ W8 — the BASE is the RECORDED pre-cut tip (an unset base would make the
#   comparison vacuous), and the filter is §3.5's EXPLICIT declared set — not a
#   wildcard regex over tests/ and the planning directory.
#   ⚠️ REVISION 11 (R11-1) — THE COMPARISON IS SCOPED TO **THE LANE'S OWN COMMITS**.
#   FOREIGN commit `9652bab8c` (another lane's test-hygiene fix; it sits BETWEEN this
#   lane's P2 and P3) RODE this branch mid-lane. Its two own paths
#   (`tests/test_prompt_approval_service.py` + `tests/test_prompt_version_resolution.py`)
#   are EXCLUDED from this lane's containment: declaring them as this lane's work would
#   be dishonest, and the commit's drop-vs-carry resolution belongs to the RELEASE-CUT
#   (`decisions.md` §7's revision-11 line), NOT to this gate.
#   ⚠️ REVISION 12b (AMD-XR-67) — **THREE EXEMPTION CLASSES**, all of them LANE
#   DOCUMENTATION / EVIDENCE, NEVER feature paths:
#     (i)   the plan's OWN directory (`.agents/shared/planning/`);
#     (ii)  the approver's own liveness pointer (`.agents/approver/`);
#     (iii) the tester's THREE lane-EVIDENCE files (tracked by convention — the repo
#           carries 2574 RESULTS + 498 LESSONS files — but NOT feature paths):
#           `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`,
#           `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md`,
#           `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md`.
#   NONE of the three is a deliverable ⇒ **THE DECLARED SET STAYS 33** (the feature paths).
#   ⇒ THE AUTHORITATIVE CUT-TIME COMPARISON (the SAME command as §7's G5.5 row):
#   ⚠️ REVISION 12b (AMD-XR-67) — THE CONTAINMENT COMPARISON IS THE **CUT-TIME FORM**.
#   The lane's base moves TWICE more before the release cut (a REPLAY of the lane's commits
#   onto the fresh `origin/latest`, then a `--no-ff` MERGE commit), so the literal lane-tip
#   anchor `391be635c` is STALE, and the merge-base form goes VACUOUS after the merge
#   (`merge-base(origin/latest, HEAD) == HEAD` then ⇒ an EMPTY diff ⇒ an EMPTY leak list
#   that proves NOTHING — the revision-5 R1 vacuity class, one level up).
#   ⚠️ `<PRE_CUT_TIP>` AND `<TAG_OR_HEAD>` ARE **SUBSTITUTION TOKENS, NOT SHELL SYNTAX**.
#   The giter RECORDS the `origin/latest` tip at cut time and substitutes it for
#   `<PRE_CUT_TIP>`; it substitutes the integration tip M (the `--no-ff` merge sha) for
#   `<TAG_OR_HEAD>`; and it REPORTS both substituted shas with the result. NO plan-held sha
#   may stand in for either token — a placeholder that can be satisfied vacuously is
#   forbidden (the R1 class).
#   ⚠️ `<TAG_OR_HEAD>` = **M, the INTEGRATION TIP** — the `--no-ff` merge commit. The
#   post-tip version-BUMP commit B (the house 4-file version convention) is NOT part of the
#   lane's feature footprint: including it would report `daemon/__init__.py`,
#   `pyproject.toml`, `tests/test_api.py` and `uv.lock` as FOUR false leaks — the R1
#   false-leak defect class verbatim. The bump's own fileset is the ceremony lane's check.
PRE_CUT_TIP="780d467e6"   # the origin/latest tip RECORDED at cut time (SUBSTITUTED by the giter)
TAG_OR_HEAD="<THE-INTEGRATION-TIP-M>"   # the `--no-ff` MERGE sha (SUBSTITUTED by the giter)
git diff --name-status "$PRE_CUT_TIP" "$TAG_OR_HEAD" -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' '.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
#   ⚠️ THE **PRE-CUT EQUIVALENT** — VALID TODAY, NON-VACUOUS NOW (the RECORDED merge-base
#   `9a08a2c10`): the lane's OWN commits only. ITS EXPECTED OUTPUT: **36 changed paths
#   BEFORE the three evidence exclusions, 33 after**; TODAY (before the giter's evidence
#   copy) the same command reads **33 = 33, LEAKS EMPTY**.
git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' '.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'
#   then run §3.5's block verbatim — it materialises the SAME diff into
#   /tmp/changed_paths.txt and performs the `comm -23` against the 33-path declared set.
#   ⚠️ REVISION 12a (AMD-XR-65): the declared set grew 30 → 33 (the tester's post-freeze
#   re-stamp: the two room packs + .agents/tester/PACKS.md).
#   ⚠️ REVISION 12b (AMD-XR-67): the lane range is NO LONGER anchored on the literal
#   `391be635c` (STALE — the lane was rebased onto `9a08a2c10`) and the merge-base form
#   would go VACUOUS after the `--no-ff` merge ⇒ the gate is the CUT-TIME form above.
#   EXPECTED RESULT: the leak list is EMPTY — all 33 declared paths appear in the
#   lane-only diff and NOTHING else does.
# B11 — instance_ops.py is an UNCHANGED path (the protected-target concept lives
#   there but governs destructive instance_ops acts only; this lane never touches it):
git diff --name-only 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' '.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' '.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md' | grep -c '^daemon/tools/instance_ops.py$'   # expect 0   (PRE-CUT form; at cut time substitute the recorded pre-cut tip + the integration tip M)

# G5.6 — POST-PROMOTE CEREMONY GATE — **FRONT-DOOR-OWNED (NOT a lane gate)**
#   ⚠️ REVISION 8a — this block is OWNED BY THE FRONT DOOR and runs against LIVE
#   prod AFTER the promote, NOT against the stage DB. It is NOT executed by the
#   lane's own verification run; the lane's gates are G5.1–G5.5 and G5.7–G5.11.
#   The stage-only lane NEVER demands the promote end-state (B10): live prod holds
#   FOUR conflicting per-tree rows and NO index, and the old materializer keeps
#   adding rows. Expectations AFTER promote:
#   - the boot warning is ABSENT OR names the reconcile;
#   - exactly ONE ACTIVE sentinel-scoped `ari_room` row after the first Ari spawn;
#   - the index is present.
#   Q-XR-13 (pre-promote, operator-run READ gate — INFORMATIONAL, NEVER BLOCKING):
#     ACTIVE `ari_room` rows grouped by `tree_root_id` + index presence (runbook item).
set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a
export PGPASSWORD="$POSTGRES_PASSWORD"
# Post-promote ceremony (front door) — run against LIVE prod:
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT count(*) FROM chatrooms WHERE system_kind='ari_room' AND state='active' AND tree_root_id='00000000-0000-0000-0000-000000000000';"   # expect 1 (after first Ari spawn — the REAL sentinel)
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT indexname FROM pg_indexes WHERE indexname='uq_chatrooms_system_kind_active';"   # expect 1
# Q-XR-13 (pre-promote, operator-run, INFORMATIONAL — never blocking):
psql -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
  "SELECT tree_root_id, count(*) FROM chatrooms WHERE system_kind='ari_room' AND state='active' GROUP BY tree_root_id;"   # informational
#   The lane's OWN gates run against the STAGE's target DB, not live prod.

# G5.7 — the review's P-11..P-20 exist and pass
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \
  | grep -E 'test_operator_list_all_shows_system_room|test_operator_messages_read_via_owner_scope|test_room_task_decision_refused_on_system_room|test_membership_not_hereditary|test_sentinel_id_is_unmintable|test_concurrent_materializer_adopts|test_index_creation_survives_legacy_rows|test_reconcile_never_carries_non_ari|test_non_ari_post_existence_oracle|test_spawn_team_gate_precedes_ari_claim'
# expect EXACTLY TEN names, one each
#   ⚠️ S8 — P-15 is a DOCUMENTATION PIN, not a behavioural proof: it asserts the
#   doctrine's TEXT, so it is collected and run with the rest, but a failure of
#   P-15 means a PROSE regression (never a security regression). It is labelled
#   as such here so the reviewer does not read it as one of the behavioural legs.

# G5.8a — the D4 proposal-authority trio + the D7 operator-lane duo (5 names)
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \
  | grep -E 'test_system_room_decision_authority_is_the_target_tree_root|test_sentinel_cannot_decide_in_system_room|test_normal_room_decision_gate_unchanged|test_operator_lane_is_disclosed_not_filtered|test_security_enumeration_states_the_operator_lane'
# expect EXACTLY FIVE names, one each
#   (D4-a/b/c = the proposal-authority trio; D7 duo = operator-lane disclosed + enumeration states it)

# G5.8b — C1 + R-W11 + the E1…E4 fail-closed proofs (6 names)
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \
  | grep -E 'test_foreign_tree_root_refused_on_foreign_proposal|test_non_ari_tree_root_refused_not_a_member|test_system_room_missing_member_name_fails_closed|test_system_room_left_renamed_member_fails_closed|test_system_room_non_root_child_target_fails_closed|test_system_room_non_ari_target_fails_closed'
# expect EXACTLY SIX names, one each
#   ⚠️ C1 adds test_foreign_tree_root_refused_on_foreign_proposal (a root of a
#   DIFFERENT tree is refused TOKEN_NOT_OWNER for a proposal about another
#   tree's member) and R-W11 adds test_non_ari_tree_root_refused_not_a_member
#   (a non-Ari tree root is refused not-a-member, no state change).
#   ⚠️ REVISION 5 — the FOUR C1 EDGE CASES (E1…E4, the fail-closed proofs) are
#   added here: a missing member name, a LEFT-and-renamed member, a non-root
#   child target and a non-Ari target each FAIL CLOSED BY DESIGN.
#   ⚠️ REVISION 10 (R10-2) — for E2 and E4 the refusal comes from the CALLER-side
#   membership gate; the resolver's true guarantee is "the decider is the root of
#   the target's tree" (it does NOT re-check the target's membership state or
#   agent_id). The two residuals are DISCLOSED as R-XR-45 / R-XR-46.

# G5.9 — the prompt set: ALL FOUR surfaces + the seal map + the 217-row manifest
grep -c 'in the whole fleet' agents/ari/rule.md                       # expect 1
grep -c 'for the whole fleet' agents/ari/workflow.md                  # expect >= 1
grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md          # expect >= 2
#   ⚠️ tools_note.md's replacement wraps across a line break
#   ("...Ari Room for the whole\nfleet, where I post milestones...") ⇒ a
#   single-line grep for 'for the whole fleet' returns 0 on a CORRECT tree.
#   The house multi-line-tolerant form (POK grep-01) is used instead:
python3 - <<'PY'
import pathlib, re
flat = lambda p: re.sub(r'\s+', ' ', pathlib.Path(p).read_text(encoding='utf-8'))
print("FLEET DOCTRINE IN tools_note:", flat('agents/ari/tools_note.md').count('for the whole fleet'))   # expect 2
print("FLEET DOCTRINE IN workflow:", flat('agents/ari/workflow.md').count('for the whole fleet'))       # expect >= 1
print("FLEET DOCTRINE IN rule:", flat('agents/ari/rule.md').count('in the whole fleet'))                 # expect 1
print("FLEET DOCTRINE IN guideline:", flat('docs/guidelines/guideline-ari-room.md').count('whole fleet')) # expect >= 2
PY
grep -c 'per tree' agents/ari/rule.md                                 # expect 0
grep -c 'per tree root' agents/ari/workflow.md                        # expect 0
grep -c 'per tree' agents/ari/tools_note.md                           # expect 0
wc -l < agents/.prompt-artifacts.sha256                               # expect 217
python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q -k seal   # S5 — the SEAL leg only (the seal map + the manifest)

# G5.9b — ZERO per-tree doctrine in ALL FOUR surfaces (the WIDENED edit list,
#   AMD-XR-27). The check FLATTENS whitespace, so a wrapped line cannot hide a
#   stale claim. Every listed string is a FALSE claim under the global room.
python3 - <<'PY'
import pathlib, re
def flat(p):
    return re.sub(r'\s+', ' ', pathlib.Path(p).read_text(encoding='utf-8'))
stale = {
    'agents/ari/rule.md': ['per tree'],
    'agents/ari/workflow.md': ['per tree root'],
    'agents/ari/tools_note.md': ['per tree root', 'per tree'],
    'docs/guidelines/guideline-ari-room.md': [
        # ⚠️ REVISION 5 — the needle list is EXPANDED to ALL SEVENTEEN stale
        # phrases: ONE needle per stale line, each a VERBATIM fragment of that
        # line's BEFORE text (T5.4 §5b). The earlier list was a set of broad
        # fragments and did NOT cover every stale line (e.g. :214 and :231
        # were invisible to it) ⇒ G5.9b could print True on a file that still
        # carried a per-tree claim on those lines. The fragments are checked
        # against the FLATTENED file, so a wrapped line cannot hide a claim.
        ':4',   'ONE system-predefined room per agent tree',
        ':11',  "The Ari Room is the tree's standing team room",
        ':37',  '**Tree scoping is the technical limit of "one room".**',
        ':52',  'no room row for this tree root',
        ':64',  'owner = tree root',
        ':78',  "an Ari spawn best-effort joins the tree's Ari Room",
        ':80',  'no marker row exists for this tree root',
        ':81',  "the room consumes 1 of the tree's 8 active-room slots",
        ':83',  "only a *new* room can exist for that tree afterwards",
        ':169', "the tree's Ari Room is the one home",
        ':171', "no Ari Room is materialized for that tree",
        ':172', 'A tree at its active-room cap has no Ari Room',
        ':205', "the tree's room list now carries exactly one room",
        ':210', "the reclaim path is the first producer of `room_leave` events for the tree",
        ':214', "is the tree already at its 8 active-room cap?",
        ':229', "post its first milestone to the tree's Ari Room",
        ':231', "the room will consume one of the tree's 8 active-room slots",
        # NOTE: the bare needle 'the tree' is NOT used — it is a false
        # positive: the guideline legitimately refers to "the tree" in its
        # prose (e.g. "does not exist in the tree this guideline was written
        # against"). The seventeen per-line fragments above catch every stale
        # claim precisely.
    ],
}
ok = True
for path, needles in stale.items():
    t = flat(path)
    for n in needles:
        if n in t:
            ok = False
            print("STALE PER-TREE DOCTRINE:", path, "->", n)
print("ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES:", ok)
PY

# G5.9c — the SECOND SEAL (D12): exactly TWO seal-map rows re-pinned, the
#   217-row manifest regenerated by the house generator, and the historic
#   base partition untouched.
grep -c '"agents/ari/workflow.md"' tests/test_chart_image_delivery_e2e.py   # expect 1 (the seal-map row)
grep -c '"agents/ari/rule.md"' tests/test_chart_image_delivery_e2e.py       # expect 1 (the seal-map row)
grep -c '"agents/ari/tools_note.md"' tests/test_chart_image_delivery_e2e.py # expect 0 (tools_note has NO seal row)
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # expect exit 0 (no drift)
wc -l < agents/.prompt-artifacts.sha256                               # expect 217
#   and the PINPOINT LOOP as a gate: seal == manifest == sha256sum, for the two
#   artifacts that have a seal row (tools_note.md has NONE — manifest only):
python3 - <<'PY'
import ast, hashlib, pathlib
src = pathlib.Path('tests/test_chart_image_delivery_e2e.py').read_text()
seal = None
for node in ast.parse(src).body:
    if isinstance(node, ast.AnnAssign) and getattr(node.target, 'id', None) == 'SEALED_SHA_BASELINES':
        seal = ast.literal_eval(node.value)
        break
manifest = {}
for line in pathlib.Path('agents/.prompt-artifacts.sha256').read_text().splitlines():
    if line.strip():
        digest, path = line.split('  ', 1)
        manifest[path] = digest
ok = True
for rel in ('agents/ari/workflow.md', 'agents/ari/rule.md'):
    h = hashlib.sha256(pathlib.Path(rel).read_bytes()).hexdigest()
    good = seal.get(rel) == h == manifest.get(rel)
    ok = ok and good
    print(rel, "seal==manifest==sha256:", good)
print("SEAL MAP AND MANIFEST AGREE:", ok)
PY
#   W8 — the BASE sha is the LITERAL 0f63e145d in BOTH commands below (an unset
#   $BASE made the comparison vacuous — it is the same defect the containment
#   gate had).  and the historic base partition is NOT re-pinned by this class of edit:
git diff --name-only 0f63e145d -- tests/unit/test_anomaly_report_duty_prompts.py   # expect EMPTY (unmodified)
#   and the guidelines README is NOT touched (this lane adds no guideline doc):
git diff --name-only 0f63e145d -- docs/guidelines/README.md              # expect EMPTY

# G5.10 — the rollback runbook item (A-14.7) is in the release notes
#   the operator exports RELEASE_NOTES (the release-notes file) before running this gate:
#   (B9-cheap: the release-notes PRODUCER is unspecified — bump/tag/push/stage mechanics
#   are OUTSIDE this plan set; G5.10 takes an operator-supplied $RELEASE_NOTES.)
: "${RELEASE_NOTES:?set RELEASE_NOTES to the release-notes file path}"
grep -c 'DROP INDEX IF EXISTS uq_chatrooms_system_kind_active' "$RELEASE_NOTES"   # expect >= 1

# G5.11 — the GC immunity for the SYSTEM rooms (R-W12): the P-idle skip is
#   EXACTLY ONE line at the candidate-append site, and the normal idle room is
#   STILL purged.
python3 - <<'PY'
import ast, pathlib
src = pathlib.Path('daemon/services/room_gc.py').read_text()
#   ⚠️ REVISION 5 (XR-C-87) — the AUTHORITATIVE check is FUNCTIONAL. The skip's test
#   expression is EXTRACTED and CALLED on a dict with and without 'system_kind'.
#   A text grep for the literal 'system_kind IS NOT NULL' cannot see a functional
#   Python skip ('room.get("system_kind") is not None') and printed 0 on a
#   CORRECT implementation. The skip must be FUNCTIONAL, never a comment.
skip = None
for node in ast.walk(ast.parse(src)):
    if isinstance(node, ast.If) and 'system_kind' in ast.unparse(node.test):
        skip = node.test
        break
assert skip is not None, 'NO SYSTEM-KIND SKIP IN room_gc.py'
def calls(row):
    return eval(compile(ast.Expression(body=skip), '<skip>', 'eval'),
                {'__builtins__': {}}, {'room': row})
sys_room = calls({'system_kind': 'ari_room'})
normal = calls({'system_kind': None})
missing = calls({})
print("SKIP SKIPS A SYSTEM ROOM:", sys_room is True)
print("SKIP KEEPS A NORMAL ROOM:", normal is False)
print("SKIP KEEPS A ROOM WITHOUT THE KEY:", missing is False)
print("SKIP DISCRIMINATES:", sys_room is True and normal is False and missing is False)
#   ⚠️ REVISION 8a — the SECOND-SKIP conjunct counts AST `If` NODES, not the
#   TEXTUAL occurrences of the string 'system_kind'. The textual count is
#   brittle: a comment, a docstring, or a payload key ANYWHERE in the file
#   breaks it, while the invariant actually means "EXACTLY ONE conditional
#   discriminates on system_kind, and it is the candidate-site skip".
tree = ast.parse(src)
skip_ifs = [n for n in ast.walk(tree)
            if isinstance(n, ast.If) and 'system_kind' in ast.unparse(n.test)]
def enclosing_fn(node):
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(x is node for x in ast.walk(fn)):
                return fn.name
    return None
append_at = src[:src.index('idle_candidates.append(')].count('\n') + 1
print("EXACTLY ONE SYSTEM-KIND If NODE:", len(skip_ifs) == 1)
print("SKIP IS AT THE CANDIDATE SITE:",
      len(skip_ifs) == 1 and skip_ifs[0].lineno < append_at)
print("NO SECOND SKIP IN THE LIVENESS MAP:",
      all(enclosing_fn(n) != '_liveness_map' for n in skip_ifs))
print("THE ONLY SYSTEM-KIND If IS THE CANDIDATE-SITE SKIP:",
      len(skip_ifs) == 1 and enclosing_fn(skip_ifs[0]) == 'sweep')
PY
python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k gc
```

---

## 5. Dependencies, rollback, test obligations

- **Depends on:** Phases 1–4 — **strictly ordered**: this phase's **GC skip (T5.8)** MUST land **after Phase 2's T2.11** (`room_payload` carries `system_kind` — otherwise the skip is a **silent no-op**) **and after Phase 3's reconcile** (the legacy ACTIVE rows are retired — that is what bounds the kind-only widening). The GC-ordering hazard is the reason this phase is not parallelisable with Phases 2/3.
- **Blocks:** the release cut.
- **Rollback:** the test files are additive (reverting removes the proofs — the code would then be unproven, which is why the release gate requires them); the prompt edit is reverted with the manifest row (the prompt reverts to the stale text — acceptable, and the stale text is the base state).
- **Test obligations (this phase owns):** the ten named proofs; the review's **P-11…P-20**; the **D4** proposal-authority trio; the **D7** operator-lane duo; the cross-tree wake test (with the paused-target protection and the consequence list); the author-exclusion assertion; the disclosure assertions; the enumeration output (with the operator-lane row).
  - **R-W12's named proof — "P-idle GC with zero live members does NOT purge the global system room; a normal idle room IS still purged"** (T5.8);
  - **C2's per-site tagged-terminal notice proof** (four sites);
  - **C1's foreign-root-decider proof** and **R-W11's fail-closed proof** (both named in Phase 2's G2.12);
- **Test obligations (inherited, must stay green unmodified):** `tests/unit/services/test_room_delivery.py` (`:81/:858/:990/:711/:327/:167`); `tests/unit/repositories/test_room_gc_repository.py:52`; `tests/unit/tools/test_pok_gate_tool_unit.py:1009`;
- ⚠️ **R9-3 — the THREE auto-join tests that are NOT green-unmodified (this phase does not claim them):** `tests/unit/tools/test_instance_auto_join.py` — **`:243`** (`test_reclaim_terminal_member`) is **re-scoped to the GLOBAL room by Phase 3** (T3.6-8: `retire` touches only `chatrooms.state/closed_at/updated_at` and a skipped member is never LEFT ⇒ the base's legacy-room assertion cannot hold ⇒ it is **NOT** green-unmodified); **`:280`** (`test_foreign_owned_marker_skip`) is **superseded at Phase 2** (T2.9 deletes the foreign-owned probe and its skip reason — AC2.6 ⇒ the asserted string is unproducible; it was green at the Phase-1 boundary and is removed at the Phase-2 boundary, replaced by Phase 3's reconcile-retire proof); **`:306`** (`test_duplicate_markers_newest_wins`) is **adapted at Phase 1** (its `len(active) == 2` assertion is broken by Phase 1's own re-pin ⇒ it is rewritten to the kind-based lookup per `technical-analysis.md:558`). ⇒ **None of the three may be cited as "green unmodified"** by this phase or any other. (`:506` remains listed: it is green — but **only coincidentally**; the cap now fires against the GLOBAL room ⇒ it must not be cited as "unchanged semantics".) `tests/unit/tools/test_instance_auto_join.py` (`:91/:96/:103/:113/:195/:506` — ⚠️ **`:243` is NOT in this list**, see the carve-out below); `tests/unit/repositories/test_room_membership.py` (`:167/:173/:181/:300/:328`); `tests/unit/tools/test_spawn_room_join.py` (`:430/:441/:501/:163-171`).
- **Phase-local risks (carried into the program risk table):** R-XR-2 (the legacy-room carve-out window — **narrowed by D1**), R-XR-14 (the cross-tree CAS wake — now disclosed at consequence level, D9), R-XR-16 (the prompt edit not shipped — **withdrawn as a fallback**: the release-commit mechanism IS the mechanism, D5), R-XR-17 (the seal not re-pinned — now covers **all four** surfaces + the seal map), R-XR-18 (the footprint leaks — the gate now runs against the **widened** set), R-XR-21 (a tree assumption outside `room_delivery.py`).

---

## 6. Acceptance criteria

| ID | Criterion |
|----|-----------|
| **AC5.1** | The ten named tests exist, are named exactly as specified, and pass. |
| **AC5.2** | The enumeration (READ / JOIN / POST / CLOSE / working-tags write / normal rooms) is asserted in the test output. |
| **AC5.3** | Proof 6 uses AST or multi-line-tolerant assertions and proves both the `elif` text and `_room_readable`'s source are byte-identical to the base. |
| **AC5.4** | The cross-tree wake test passes and the tag expansion still excludes the author. |
| **AC5.5** | The **nine** delivery-verification claims of §3.3 are each recorded in the phase report with its evidence. |
| **AC5.6** | `agents/ari/rule.md` no longer contains "per tree" and still contains "The Ari Room is the ONE system room"; the duty block is untouched; the manifest row is re-sealed **in the same commit**; the manifest is still exactly 217 rows; and the **seal-map row** for `agents/ari/rule.md` is re-pinned **in the same commit** (the second seal, D12). |
| **AC5.7** | The changed-path list matches `plan-overview.md` §2.3 exactly — no undeclared path. |
| **AC5.8** | **POST-PROMOTE / FRONT-DOOR SCOPED (B10 — the lane's own gates NEVER demand the promote end-state).** After the promote, the live database ends with **exactly one** ACTIVE `ari_room` row whose `tree_root_id` and `owner_instance_id` are both the sentinel (`00000000-0000-0000-0000-000000000000`), and the index `uq_chatrooms_system_kind_active` is present. **The evidence is G5.6** — the post-promote ceremony gate, run by the **front door** against LIVE prod AFTER the promote — **not** any lane gate. Pre-promote, the informational read gate is **Q-XR-13** (operator-run, never blocking). |
| **AC5.9** | The retention statement of §3.6 appears verbatim in the release report. |
| **AC5.10** | Every inherited "must stay green unmodified" test file listed in §5 has **zero** modification lines **FROM THIS PHASE** — i.e. the phase's OWN diff (`git diff <this phase's base> -- <file>`) touches none of them, and any change to them is an **addition** only. ⚠️ **R9-3 — and the list itself no longer claims the THREE superseded auto-join tests:** `test_instance_auto_join.py:243` (re-scoped to the GLOBAL room by **Phase 3**), `:280` (superseded at **Phase 2**), `:306` (adapted at **Phase 1**) are **NOT** green-unmodified ⇒ they are carved out of §5's list and are **not** covered by this criterion. ⚠️ **The earlier wording ("zero modification lines in the RELEASE diff") was self-contradictory** (S6): the release diff is taken against `0f63e145d` and therefore **contains** the earlier phases' re-pins (Phase 1's A-7 re-pins, Phase 2's additions, Phase 4's root-line pins) — so the criterion as written was FALSE on a correct tree. The criterion is now scoped to **this phase's** diff, and the release-diff direction is asserted by **G5.9c** instead (the specific files that must be unchanged against the base: `tests/unit/test_anomaly_report_duty_prompts.py` and `docs/guidelines/README.md`). |
| **AC5.11** | The review's **P-11…P-20** exist under their exact names and pass — including **P-16** (the loser's `create_room` raises the base `RoomError`, never `MemberNameCollisionError`) and **P-17** (a DB with ≥2 active `ari_room` rows does not abort the boot). |
| **AC5.12** | The **D4** trio passes: only the target member's own tree root may decide in a system room; the **sentinel path is unreachable**; a normal room's decision gate is byte-identical to the base. |
| **AC5.13** | The **D7** duo passes: the operator lane is **disclosed, not filtered** (the global room IS visible on the anchor-less route and stays visible), and the printed enumeration carries the operator-lane row. |
| **AC5.14** | The delivery claims are the **corrected** ones: "digest routing is a durable enqueue" and "the addressed lane never advances the delivered cursor ⇒ unread counts grow" appear **nowhere** in the plan set or the release report; the digest is the last 3 rows of the **whole** room; the `to:` route rule and the "unresolved warning = delivery failure" rule are stated. ⚠️ **REVISION 12 (W9) — the CROSS-TREE-WAKE CONSEQUENCES (D9) are in the RELEASE-NOTE FRAGMENT (T5.2), not only in a test docstring:** a bare **@-mention wakes an idle/waiting foreign-tree member** and **destroys its "awaiting input" posture**; the **displaced parent does not self-heal**; the enqueue source is **`internal_agent:<author>`**. |
| **AC5.15** | **All four** prompt surfaces carry the fleet-wide doctrine (`rule.md`, `workflow.md`, `tools_note.md` ×2, `guideline-ari-room.md` — the **widened** SEVENTEEN-line edit list of T5.4 §5b ⚠️ **revision 5**: the earlier "13-line" count was stale (AMD-XR-39 widened the list to SEVENTEEN)) and **none** carries the per-tree doctrine (the flattened zero-doctrine gate **G5.9b**); the seal map is re-pinned for **exactly the two** artifacts that have a seal row (`agents/ari/workflow.md`, `agents/ari/rule.md`); `agents/.prompt-artifacts.sha256` is regenerated by `scripts/protection/generate_prompt_artifact_baseline.py` in the same commit and is still exactly **217** rows; the duty block at `agents/ari/rule.md:333-337` is byte-unchanged. |
| **AC5.16** | The release notes carry the **REPLACED prompt-artifact item** (*"effective at next Ari instance load; the pending `ari/workflow` v8 row is unrelated and remains unserved"* — D13/Q-XR-9 RESOLVED; **no** human approval-lane action) and the **rollback note** (A-14.7: the index survives a binary rollback ⇒ auto-join degrades to a stamped skip; the DOWN is the escape). The **withdrawn** wording (*"the human approval lane must select the new version post-promote"*) appears **nowhere** in the release notes or the plan set. |
| **AC5.17** | The retention statement uses the **structural** purge-immunity wording (R-W12 / AMD-XR-44) — the words "effectively purge-immune while alive" do not appear; the structural truth (a `system_kind IS NOT NULL` room never becomes a P-idle candidate), the **kind-only widening** (a still-ACTIVE legacy per-tree row is also P-idle-immune until the reconcile retires it) and the **P-close-still-reclaims-CLOSED-system-rooms-by-design** qualification all do. |
| **AC5.18** | **The loader-instantiation caveat is disclosed (D13).** The release notes state that the prompt resolution happens **per instance load** (spawn / restore / reconstruction), **not per turn**, so **already-running Ari instances keep the old per-tree doctrine until they reload** — the doctrine fix is **not instantaneous at the promote**. The caveat is a **disclosure**, not a blocker, and the plan set states it in the same terms. |
| **AC5.19** | **The widened guideline edit list is executed and proved (AMD-XR-27).** All **SEVENTEEN** per-tree lines of `docs/guidelines/guideline-ari-room.md` carry the replacement text of T5.4 §5b ⚠️ **revision 5**: the earlier "thirteen" count was stale (AMD-XR-39 widened the list to SEVENTEEN), the flattened zero-doctrine gate (**G5.9b**) prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`, and **`docs/guidelines/README.md` is UNCHANGED** in the release diff (this lane adds no guideline document). |

---

## 7. Gates

| ID | Gate | Passes when |
|----|------|--------------|
| **G5.1** | The ten named proofs | the collect-only run lists **exactly ten** names, one each, and the file passes |
| **G5.2** | The cross-tree wake | `pytest -k cross_tree` passes |
| **G5.3** | The prior delivery pins are untouched | G5.3's diff shows **no** removed lines and the file passes |
| **G5.4** | The prompt artifact + seal | G5.4's greps and the duty-block test pass |
| **G5.5** | The containment check — **the comparison is scoped to THE LANE'S OWN COMMITS** (FOREIGN commit `9652bab8c` is EXCLUDED; the plan's own directory, the approver's own liveness pointer AND the tester's THREE lane-EVIDENCE files are the THREE EXEMPTION CLASSES — none is a deliverable, and **the declared set stays 33**) | §4's G5.5 block — the **CUT-TIME form**: `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — the two tokens are SUBSTITUTED by the giter (the recorded `origin/latest` tip, and the integration tip M) and REPORTED with the result ⇒ then §3.5's `comm -23` prints the **leak list — EMPTY** (all **33** declared paths appear; **nothing else** does — ⚠️ **revision 12a (AMD-XR-65): 30 → 33**, the tester's post-freeze re-stamp; ⚠️ **revision 12b (AMD-XR-67): the literal `391be635c` anchor is STALE and the merge-base form would go VACUOUS after the merge** — the PRE-CUT equivalent against the recorded merge-base `9a08a2c10` is kept alongside it, and reads **36 changed paths before the three evidence exclusions, 33 after**) |
| **G5.6** | The live end-state — **post-promote ceremony gate (FRONT-DOOR-OWNED; not a lane gate)** | post-promote: boot warning absent OR names the reconcile; exactly one ACTIVE sentinel-scoped `ari_room` row after first Ari spawn (`tree_root_id='00000000-0000-0000-0000-000000000000'` — the REAL sentinel, not a placeholder); index present. Pre-promote: Q-XR-13 operator-run READ gate (informational, never blocking) |
| **G5.7** | The review's P-11…P-20 | the collect-only run lists **exactly ten** names, one each, and the file passes |
| **G5.8a** | The D4 trio + the D7 duo | the collect-only run lists **exactly five** names, one each, and the file passes |
| **G5.8b** | C1 + R-W11 + the E1…E4 fail-closed proofs | the collect-only run lists **exactly six** names, one each, and the file passes |
| **G5.9** | The prompt set + the SECOND SEAL — **G5.9b / G5.9c are SUB-GATES of G5.9** (one gate family; G5.9b and G5.9c now carry their own §7 rows below, each with its own §4 block) | G5.9's greps show the fleet-wide doctrine in all four surfaces (multi-line-tolerant), a **217**-row manifest, and the duty + seal-map tests pass; **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`; **G5.9c** shows exactly **two** seal-map rows re-pinned (`tools_note.md` has none), the generator's `--check --tree .` exits 0, and `tests/unit/test_anomaly_report_duty_prompts.py` + `docs/guidelines/README.md` are **unchanged** in the diff |
| **G5.9b** | ZERO per-tree doctrine in ALL FOUR surfaces (the WIDENED edit list, AMD-XR-27) | §4's G5.9b block: `python - <<'PY'` (flattened zero-doctrine gate) prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True` and no `STALE PER-TREE DOCTRINE:` line |
| **G5.9c** | The SECOND SEAL (D12): exactly TWO seal-map rows re-pinned, the 217-row manifest regenerated, historic base partition untouched | §4's G5.9c block: `grep -c '"agents/ari/workflow.md"' tests/test_chart_image_delivery_e2e.py` == 1, `grep -c '"agents/ari/rule.md"'` == 1, `grep -c '"agents/ari/tools_note.md"'` == 0, `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` exits 0, `wc -l < agents/.prompt-artifacts.sha256` == 217, pinpoint loop prints `SEAL MAP AND MANIFEST AGREE: True`, and `tests/unit/test_anomaly_report_duty_prompts.py` + `docs/guidelines/README.md` are **unchanged** in the diff |
| **G5.10** | The rollback runbook item | the release notes carry the `DROP INDEX IF EXISTS uq_chatrooms_system_kind_active` escape |
| **G5.11** | The GC immunity for the SYSTEM rooms (R-W12) | §4's G5.11 block: the P-idle skip is **EXACTLY ONE line** at the candidate-append site, it precedes the `idle_candidates.append(` call, and the file carries **EXACTLY ONE AST `If` node** whose test mentions `system_kind` (the textual `src.count('system_kind') == 1` form was brittle — a comment or a payload key anywhere in the file broke it; the AST count is what the invariant means, and the `_liveness_map` site needs none); and the R-W12 proof passes — **P-idle GC with zero live members does NOT purge the global system room; a normal idle room IS still purged** |
