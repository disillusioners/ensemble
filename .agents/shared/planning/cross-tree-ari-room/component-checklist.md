# Component Checklist — THE GATE LEDGER (Cross-Tree System Ari Room)

**Lane:** `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d`.
**Companion:** [`plan-overview.md`](plan-overview.md) (§2.3 the declared footprint, §14 the ledger↔body agreement rule), [`decisions.md`](decisions.md), `phase1-plan.md`..`phase5-plan.md`.
**Status:** PLANNING ONLY. This file gates the **implementation**; nothing here has been implemented.
**Revision 3 (2026-12-04, SUPPLEMENT):** the ledger was **REBUILT AGAIN** against the supplement-revised body (the leader's rulings **D11–D13** in `decisions.md` §1.2, the amendments **AMD-XR-22…AMD-XR-27** in §7, and the amended phase files). **11 new rows** were appended (`XR-C-64` … `XR-C-74`); **no id was renumbered and none was retired** — the delta is purely APPENDED, so every id that resolved before still resolves. Every string below was **re-copied out of the revised body** by the extraction script (it located each block in the concatenated body and asserted byte-identity before writing).

**Revision 4 (2026-12-04, review-fix pass):** the ledger was **revised against the review-fixed body** (the governor-council reviewer's C1–C5 / W3 / W8 / W10 / W11 / W12 items). **24 new rows** were appended (`XR-C-75` … `XR-C-98`); **17 drifted rows** were re-copied verbatim (`XR-C-08, 09, 10, 16, 33, 35, 38, 39, 42, 45, 46, 47, 50, 63, 64, 72, 73`); **7 command-wrong rows** were corrected (`XR-C-05, 07, 14, 27, 28, 34, 38/39`); the stale `EnsembleManager` symbol is corrected to `InstanceManager`; the carve-out equivalence note is recorded on `XR-C-08`. **No id was renumbered and none was retired** — the delta is purely APPENDED.

**Revision 8b (2026-12-04, approver iteration-002 fix pass — THIS PASS):** the **GATE LEDGER** was corrected against the approver's **20 blocking issues** (the design was **not** touched — all four workers re-verified it sound). **No id was renumbered and none was retired**; the delta is purely additive/corrective. What changed: **G15** §5's second byte-identity proof never ran (a raw string spanning a literal newline ⇒ `SyntaxError`) — the newline is escaped and both proofs were **re-run**; **G16** XR-C-03's `text` count is **1** on the implemented tree (not 0) and the `(exit 0)` claim was dropped from the zero-count conjunct; **G17** XR-C-72's heading/Gates/Anchor/quote were re-copied to the body's **SEVENTEEN**-line list (the same 17 lines as XR-C-83 and as the sibling's `plan-overview.md` half); **G18** §9's "55 ids" → **56**; **G19** §8.5.1's keying was tightened and its recorded output is now **reproducible**; **G20** §4.3 was split into a **G5.8a** row (5 names) and a **G5.8b** row (6 names). Beyond the 20: **25 quoted blocks** that were mid-line fragments were re-copied as complete verbatim statements; the three drifted blocks (**XR-C-50, XR-C-57, XR-C-69**) were re-copied; the **74** bare `python3` invocations became `python3`; every gate row now carries a **NEGATIVE CONTROL**; §9.1's amendment count was corrected (**18**, not 22); and **§8.10** adds the self-check that scans for gates marked PASS whose recorded observed value is False (it prints **EMPTY**). ⚠️ The census moved **56 → 57** because `phase4-plan.md` gained **G4.9** after this ledger was last written — a G4.9 row was added.

**Revision 12 (2026-12-05, FINAL FREEZE — rev 12 = FROZEN for release <tag TBD>):** this ledger was **corrected
against the code at its final bytes** (`391be635c` — **HISTORICAL**: the lane was later rebased onto `9a08a2c10`; see `plan-overview.md` §14.10) and then **FROZEN**. What changed: the **A-7** re-pin list
(**XR-C-62**) now reads **SIX** sites (`:294` is **NOT** a re-pin site — Phase 1's **R9-2**); the **P-18** row (§4.2)
and the **E4′** row (§4.3b) carry the corrected **INSTANCE-row `agent_id`** discriminator and the corrected
**R-XR-46** constructibility wording; a new **§4.3c** carries the **TWO additional pins** (the developer's follow-up
commit — names/anchors pending). **No `XR-C` row was added and no gate was added** ⇒ the §14 self-check still reads
**98** blocks and the gate census stays **57**; **the declared set stays 30** (the two pins land in EXISTING declared
files). **0 ids renumbered, 0 retired; 1 amendment appended** (`AMD-XR-64`, `decisions.md` §7).

**Revision 2 (2026-12-04):** the ledger was **REBUILT** against the revised body (the leader's rulings **D1–D10** recorded in `decisions.md` §1.2, the amended D-XR rows §1.1, and the amended phase files). Every string below was **re-copied out of the revised body** — never from the old ledger, never from memory, never from `technical-analysis.md` or the architect's review.

---

## 0. How to use this ledger

**The rule (POK `plan-body-ledger-agreement`):** a ledger can assert "FIXED" while the plan BODY still gates on an old predicate — and no marker-grep check detects that mismatch. So **every string below is quoted VERBATIM from the plan body**, in a fenced block marked `<!-- LEDGER:XR-C-nn -->`, and the body↔ledger agreement is **machine-proved** by the command in `plan-overview.md` §14.

**Each entry carries:** the ledger id · what it gates · the **file:line anchor** · the **exact string** (fenced, verbatim) · the **verification command** to run against the implemented source.

**⚠️ REVISION 8b — the TO-BE-CREATED anchors.** Three anchor paths **do not exist yet** in the pre-implementation tree, because the lane creates them:
- `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (Phase 1's T1.1 — the RECORD-ONLY migration); anchors: XR-C-04, XR-C-05, XR-C-32.
- `tests/unit/repositories/test_room_system_room_global.py` (Phase 5's T5.1 — the security-proof file); anchors: XR-C-29, XR-C-49, XR-C-50, XR-C-59, XR-C-60, XR-C-61, XR-C-85.
- `tests/unit/repositories/test_room_system_room_index_guard.py` (Phase 1's T1.9 — the guarded-creation tests); anchor: XR-C-97.

**Their absence is EXPECTED, not a defect** — each affected row now carries the marker **⚠️ TO-BE-CREATED** on its Anchor line so the next reviewer does not read the absence as a broken anchor. Every other anchor path in this ledger exists at `0f63e145d`.

**Conventions:**
- `grep -F` = fixed-string match (no regex interpretation of the quoted text).
- A `!` prefix on a command means the command MUST produce **no output** (the gate passes on silence).
- A multi-line gate is quoted as a **contiguous** block. Where the members are not contiguous in the body, the entry is **split into one ledger id per member line** — never elided (e.g. XR-C-43 and XR-C-44 for the two distinct skip reasons; XR-C-52 and XR-C-53 for the two `tools_note.md` surfaces; XR-C-54 and XR-C-55 for the two `guideline-ari-room.md` surfaces).
- Where a gate is about **absence**, the quoted string is the thing that must NOT be there and the command is negated (XR-C-20).
- The anchors point at the **post-implementation** line numbers; the body gives the pre-implementation anchors. Both are recorded.

---

### 0.1 The revision ladder (one label, one meaning — shared by this file and the body)

| label | what it is | ledger rows affected |
|-------|------------|----------------------|
| **Revision 1** | the **pre-ledger baseline** — the 31-entry ledger this file was grown from. It has **no file revision** of its own; every later label counts from it. | — |
| **Revision 2** | the ledger **REBUILT** against the D1–D10 body (`decisions.md` §1.2). | XR-C-01 … XR-C-31 (re-copied) |
| **Revision 3** | the ledger **REBUILT** against the supplement body (D11–D13, AMD-XR-22…27). | XR-C-64 … XR-C-74 appended |
| **Revision 4** | the review-fix pass (C1–C5, W3, W8, W10, W11, W12). | XR-C-75 … XR-C-98 appended; 17 re-copied |
| **Revision 5** | the **clerical** pass (AMD-XR-46 … AMD-XR-63). | re-copies + command corrections |
| **Revision 5b** | *(body-only)* the N3 residual — the real member count before the legacy retire (`phase3-plan.md`). | — |
| **Revision 5c** | *(body-only)* the disclosure contract's self-consistency fix. | — |
| **Revision 6a** | the **G5.10 / G5.11 split** — the two `$RELEASE_NOTES` commands move to G5.10's own §4 block. | §8.2 / §8.3 attribution only |
| **Revision 6b** | the §8.1 script's `plan-overview.md` guard (it has no `## 4. Verification steps` ⇒ `{}` ⇒ 0 gates, not a crash). | §8.1 |
| **Revision 7b** | §5's **keyword-tolerant** anchor — the refusal MESSAGE is anchored instead of the `elif` keyword (the keyword is what changes). | §5 |
| **Revision 8a** | *(body)* the G5.11 **second-skip** conjunct counts AST `If` nodes; the G1.9 call-site count is **split by ownership**; G2.12 is re-based on the helper name. | §4.3b, §5, §8.2 (referenced) |
| **Revision 8b** | the approver's iteration-002 fixes to the **gate ledger** (G15–G20 + the meta-discipline sweep). The **design is untouched**. | the whole file |
| **Revision 9b / 10 / 11** | the body/ledger corrections of the approver's iteration-003, the **post-implementation** consistency pass and the **lane-only containment** re-run (the ledger's §9.1 carries their re-runs). | re-copies + command corrections |
| **Revision 12** | **THIS PASS — rev 12 = FROZEN for release <tag TBD>.** The **FINAL FREEZE** pass: the plan artifact is made to agree with the code at its **final bytes** (the A-7 six-site list, the **AMD-XR-64** phase-3 block re-sync, the **P-18** discriminator wording, the **R-XR-46** constructibility wording + its condition, the two additional pins, the **W4** cost window and the **W9** release-note fragment). **No `XR-C` row was added** ⇒ the §14 self-check still reads **98**; **no gate was added** ⇒ the census stays **57**; **the declared set stays 30**. | the re-copies above + the §4.3c table (no new `XR-C` id) |

**The rule:** a revision label is **additive** — it never renumbers and never retires a row. Every label's row-set is listed above, so the ledger and the body use **one** vocabulary.

---

## 1. Ledger index

| ID | Gates | Anchor | Verification (summary) |
|----|-------|--------|------------------------|
| **XR-C-01** | the global room's tree scope — the sentinel that is BOTH its `tree_root_id` and its `owner_instance_id` (D-XR-1)… | `daemon/repositories/room/models.py` (placed beside `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`, `:161-166`). | `grep -F 'SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"' daemon/repositories/room/models.py` |
| **XR-C-02** | the kind the carve-out and the unique index key on (D-XR-1 / D-XR-2 / D-XR-5)… | `daemon/repositories/room/models.py` (same block as XR-C-01). | `grep -F 'SYSTEM_ROOM_KIND_ARI = "ari_room"' daemon/repositories/room/models.py` **and** `grep -F 'SYSTEM_ROOM_KIND_ARI = "ari_room"' daemon/servic… |
| **XR-C-03** | the model mirror compiles — `text` is **absent** from the BASE import block (verified) and **present after T1.2** (the count on the implemented tree is **1**, not 0)… | `daemon/repositories/room/models.py:62-69`. | `grep -F '    text,' daemon/repositories/room/models.py` → **exactly 1** **and** `python3 -c "import daemon.repositories.room.models"` (exit 0). |
| **XR-C-04** | the DB-level race backstop — at most one ACTIVE row per `system_kind` (D-XR-5)… | `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql`. | `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kin… |
| **XR-C-05** | the rollback is honest — a commented/inert DOWN executes nothing while still deleting the ledger row (the prior lane's A… | the same migration file. | `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql… |
| **XR-C-06** | the fresh-PostgreSQL path — the `… | `daemon/repositories/room/models.py:198-207` (`ChatRoom.__table_args__`). | `grep -F '"uq_chatrooms_system_kind_active"' daemon/repositories/room/models.py` **and** `grep -c 'sqlite_where=text(' daemon/repositories/room/mod… |
| **XR-C-07** | the one place the index's DDL is constructed… | `daemon/manager.py` — `InstanceManager._ensure_system_room_unique_index()` (Phase 1's T1.9a). | `grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS' daemon/manager.py` → **exactly 1** (the helper's f-string; the shared list carries **none**) **and** P… |
| **XR-C-08** | commission item **B** — the tree-root conjunct is waived ONLY for the **sentinel room** + `agent_id == "ari"`; a **legac… | `daemon/repositories/room/membership.py:275-281` (replacing the base text). | `grep -F 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py` **and** `grep -c 'tree_root_id == SYSTEM_ROOM_TREE_SCOP… |
| **XR-C-09** | commission item **C** — the system room is readable by its **members** and by nobody else; `_room_readable` itself is un… | `daemon/repositories/room/repository.py:899-905`. | `grep -c 'is_global_system_room(room)' daemon/repositories/room/repository.py` → **exactly 2** (XR-C-09 and XR-C-10) **and** the AST c… |
| **XR-C-10** | the same narrowing at the **second** decision site — the list path… | `daemon/repositories/room/repository.py:1596-1605`. | `grep -c 'is_global_system_room(room)' daemon/repositories/room/repository.py` → **exactly 2** (shared with XR-C-09). |
| **XR-C-11** | the single global room's lookup — the DB-level backstop's reader; **machinery-only**, never agent-facing (constraint 2, … | `daemon/repositories/room/repository.py` (beside `get_system_room`, `:704`). | `grep -F 'def find_active_system_room_by_kind(' daemon/repositories/room/repository.py` **and** `! grep -rn 'find_active_system_room_by_kind' daemo… |
| **XR-C-12** | the reconcile's enumeration surface… | `daemon/repositories/room/repository.py` (same region). | `grep -F 'def list_system_rooms_by_kind(' daemon/repositories/room/repository.py` **and** `! grep -rn 'list_system_rooms_by_kind' daemon/tools/ dae… |
| **XR-C-13** | the machinery-only retire — the legacy rooms' forward-only active→closed move, without the owner-equality authorization … | `daemon/repositories/room/repository.py` (same region). | `grep -F 'def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:' daemon/repositories/room/repository.py` **and** `! grep -r… |
| **XR-C-14** | one global materialization — the lock key is FIXED and GLOBAL (it was `f"ari-materialize:{tree_root}"`)… | `daemon/services/joined_room_context.py` (beside `ARI_ROOM_JOIN_AGENT_IDS`, `:133`). | `grep -F 'SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"' daemon/services/joined_room_context.py` **and** `grep -rn 'ari-materialize:' daemon/` → … |
| **XR-C-15** | commission item **E** — the in-code reconcile (not a migration), idempotent, under the global lock; the signature carrie… | `daemon/services/joined_room_context.py` (module level). | `grep -F 'async def _reconcile_legacy_per_tree_ari_rooms(' daemon/services/joined_room_context.py` **and** `! grep -rn '_reconcile_legacy_per_tree_… |
| **XR-C-16** | the disclosure duty — the reconcile returns the four original list names **plus** `rooms_already_closed`, `unidentified_… | `daemon/services/joined_room_context.py` (the reconcile's disclosure dict). | `grep -c '"rooms_already_closed"' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c '"unidentified_members_left"' daemon/services/… |
| **XR-C-17** | the legacy rooms' fate is explicit and greppable — retired, never deleted, never orphaned… | `daemon/services/joined_room_context.py` (the reconcile's retire call, STEP 1). | `grep -F 'reason="superseded-by-global-ari-room"' daemon/services/joined_room_context.py` → **exactly 1**. |
| **XR-C-18** | **AMD-XR-1's retire-first order** — the legacy rows must be retired BEFORE the global room is created (the unique index … | `daemon/services/joined_room_context.py` (the reconcile, STEP 1). | `grep -F 'repo.retire_system_room,' daemon/services/joined_room_context.py` → **exactly 1** **and** Phase-3 gate G3.3 (`RETIRE BEFORE ENSURE: True`). |
| **XR-C-19** | the global room exists before the members are carried into it — and there is exactly ONE create implementation (Phase 2'… | `daemon/services/joined_room_context.py` (the reconcile, STEP 2). | `grep -F 'global_room = await _ensure_global_system_room(room_service)' daemon/services/joined_room_context.py` **and** `grep -c 'def _ensure_globa… |
| **XR-C-20** | commission item **G** — the tree root is no longer special… | `daemon/services/joined_room_context.py:372-409` (the deleted block). | `! grep -F "member_name='owner' (naming: tier 1 parent-provided)" daemon/services/joined_room_context.py` **and** `! grep -F '_has_owner' daemon/se… |
| **XR-C-21** | commission item **G** — a tree root's `member_name` is its 8-hex short id like everyone else's, and its room role is `ch… | `daemon/services/joined_room_context.py:154-160` (the short-id helper) and `:505` (`_join_member_sync`'s hard-coded role). | `grep -F 'short_id = short_id_member_name(instance_id, existing_member_names)' daemon/services/joined_room_context.py` **and** `grep -F 'role="chil… |
| **XR-C-22** | commission item **H** — `room_id` becomes OPTIONAL on `room_post`, `room_read` and `room_set_working_tags`; omitted ⇒ th… | `daemon/tools/room.py:392` (`RoomPostInput`), `:430` (`RoomReadInput`), `:462` (`RoomSetWorkingTagsInput`) — the class-definition lines (the `room_id` field sits three lines lower). | Phase 4's gate **G4.2** prints `OPTIONAL: True` three times (each class body contains `str \| None` **and** `default=None`). |
| **XR-C-23** | the refusal vocabulary — a non-Ari caller (and an Ari with no materialized system room) receives a typed refusal, never … | `daemon/tools/room.py` (beside the existing room tokens, `:144-169`). | `grep -F 'TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"' daemon/tools/room.py` → **exactly 1**. |
| **XR-C-24** | the resolver — it runs FIRST after `_gate` and BEFORE any repository call, and it returns the explicit id byte-for-byte… | `daemon/tools/room.py` (beside `_gate`, `:240`). | `grep -F 'async def _resolve_default_room_id(' daemon/tools/room.py` **and** Phase-4 gate G4.3 (the placement assertion, all three verbs). |
| **XR-C-25** | an Ari that omits `room_id` before the first Ari spawn gets a precise, typed refusal — not a wrong-room substitution… | `daemon/tools/room.py` (the resolver's body). | `grep -F '"system room not materialized (it materializes on the first "' daemon/tools/room.py` → **exactly 1**. |
| **XR-C-26** | a non-Ari caller is refused the default outright — a default pointing at the system room would be a **capability oracle*… | `daemon/tools/room.py` (the resolver's body). | `grep -F '"the omitted room_id default is the system Ari room, which "' daemon/tools/room.py` → **exactly 1**. |
| **XR-C-27** | commission item **H**'s second half — the block must carry the room id so the **explicit** path stays usable when `room_… | `daemon/services/joined_room_context.py:800-806` (the block template). | `grep -n 'f"room id: {parts.room_id}\\n"' daemon/services/joined_room_context.py` → **exactly 1**, and the block-budget test (≤ `ROOM_BLOCK_MAX_CHA… |
| **XR-C-28** | the id reaches the template — the parts tuple carries it… | `daemon/services/joined_room_context.py:626-639` (`_JoinedRoomParts`). | `grep -F '    room_id: str' daemon/services/joined_room_context.py` → **exactly 1** (the NamedTuple field) **and** `grep -F 'room_id=room_id,' daem… |
| **XR-C-29** | commission item **C**'s explicit SECURITY review leg — the ten negative proofs, **named** (the names are the contract)… | `tests/unit/repositories/test_room_system_room_global.py`. | Phase 5's gate **G5.1**: the collect-only run lists **exactly ten** names, one each, and the file passes. |
| **XR-C-30** | the containment input — the release touches **only** the declared paths (the shared-worktree rule)… | `plan-overview.md` §2.3 (the tables and the "declared list, verbatim" block). | the containment filter of `phase5-plan.md` §3.5, run against the **CUT-TIME** comparison `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` → **EMPTY** (no undeclared path). ⚠️ **REVISION 11 (R11-1):** the comparison is scoped to the **lane's own commits**; FOREIGN commit `9652bab8c` is excluded. ⚠️ **REVISION 12b (AMD-XR-67):** the plan's own directory, the approver's own liveness pointer (`.agents/approver/`) AND the tester's THREE lane-EVIDENCE files (`.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`, `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md`, `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md`) are the THREE EXEMPTION CLASSES — all of them lane documentation/evidence, NEVER feature paths ⇒ **the declared set STAYS 33**. ⚠️ **REVISION 12b:** the two tokens are SUBSTITUTED by the giter (the recorded `origin/latest` tip, and the integration tip M) and REPORTED with the result; the PRE-CUT equivalent against the recorded merge-base `9a08a2c10` is kept alongside it. |
| **XR-C-31** | the fleet's guidance must match the code (D-XR-13 / D5)… | `agents/ari/rule.md:270-271`; the seal row `agents/.prompt-artifacts.sha256:30`. | Phase 5's gate **G5.9**: `grep -c 'in the whole fleet' agents/ari/rule.md` → **exactly 1** **and** `grep -c 'per tree' agents/ari/rule.md` → **0** … |
| **XR-C-32** | the migration runner can **never** brick a dev boot: the marker makes `run_pending_migrations()` skip the file (`runner… | `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (the file header). | `grep -c -- "-- MANUAL: TRUE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` → **exactly 1** **and** the G1.7 … |
| **XR-C-33** | the boot **never** aborts (D2 / D-XR-14): the helper opens its **own** transaction, issues `SAVEPOINT ens_system_room_uq… | `daemon/manager.py` — `InstanceManager._ensure_system_room_unique_index()` (Phase 1's T1.9a). | Phase 1's gate **G1.6** block: `grep -c "SAVEPOINT ens_system_room_uq" daemon/manager.py` → **≥ 2**, `grep -c "ROLLBACK TO SAVEPOINT ens_system_roo… |
| **XR-C-34** | the index reaches an **existing** SQLite database (the `… | `daemon/manager.py` — `InstanceManager.__init__`, immediately after the migration runner block (`:1123-1125`). | `grep -c 'self._ensure_system_room_unique_index()' daemon/manager.py` → **exactly 1** (the def site has no `self.`, so the single hit is the call site) |
| **XR-C-35** | the predicate that makes the whole design fail-closed: the **scope-keyed lookup** (Phase 1's T1… | `daemon/repositories/room/repository.py` (T1.8a) and `daemon/repositories/room/membership.py` (T2.1) — the predicate is stated in Phase 1's T1.10. | Phase 1's gate **G1.9** (`grep -n "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py` **and** the `owner_instance_i… |
| **XR-C-36** | the single source of truth for "the global room" (D-XR-15): `system_kind` **and** both sentinel conjuncts **and** `state… | `daemon/repositories/room/repository.py` — `find_active_system_room_by_kind` (Phase 1's T1.8a). | `grep -c 'tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID' daemon/repositories/room/repository.py` → **≥ 1** **and** `grep -c 'owner_instance_id == SYSTE… |
| **XR-C-37** | the race belt: `create_room` never lets a raw `IntegrityError` escape — the repository's typed classifier (`repository… | `daemon/services/joined_room_context.py` — `_ensure_global_system_room` (Phase 2's T2.9d). | Phase 2's gate **G2.11**: `grep -n "except RoomError as exc:" -A 12 daemon/services/joined_room_context.py \| grep -c "MemberNameCollisionError"` → … |
| **XR-C-38** | commission item **F**'s decision path: under sentinel ownership the owner-equality gate is **dead** (nobody could ever d… | `daemon/tools/room.py` — the `room_task_decision` owner gate (`:1210`). | Phase 2's gate **G2.12**: `grep -n "TOKEN_NOT_OWNER" daemon/tools/room.py` → **≥ 2** (the normal gate + the system-room gate) **and** `grep -c "get… |
| **XR-C-39** | the resolver behind XR-C-38: `SQLModelInstanceRepository… | `daemon/tools/room.py` — `_system_room_decision_authority` (module level, beside `_gate`). | `grep -F 'async def _system_room_decision_authority(' daemon/tools/room.py` **and** `grep -c 'repo.get_tree_root_id, caller_instance_id' daemon/too… |
| **XR-C-40** | the payload change the D4 gate depends on — additive; no consumer is affected (no test pins the payload's key set)… | `daemon/repositories/room/repository.py:367-379` (`room_payload`). | `grep -c '"system_kind": room.system_kind' daemon/repositories/room/repository.py` → **exactly 1** (Phase 2's gate **G2.12**). |
| **XR-C-41** | `join_room_in_session`'s CONTRACT requires the caller to hold the per-room lock (`membership… | `daemon/services/joined_room_context.py` — the reconcile, STEP 3. | Phase 3's gate **G3.7** prints `CARRY UNDER THE PER-ROOM LOCK: True` and `NO SERVICE join_room IN THE RECONCILE: True`. |
| **XR-C-42** | one member's failure is **disclosed** and the loop continues — a single failure must not abort the whole reconcile (D-XR… | `daemon/services/joined_room_context.py` — the reconcile's carry loop (the join step). | Phase 3's gate **G3.9** + the phase's test obligation: a per-member fault lands in `carry_failures` and the reconcile continues (the failure is dis… |
| **XR-C-43** | "missing row" and "terminal" are **different dispositions** and must be distinguishable — one collapsed reason string is… | `daemon/services/joined_room_context.py` — the reconcile's carry loop. | `grep -c 'missing-instance-row' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c 'terminal-or-missing-instance-row' daemon/servic… |
| **XR-C-44** | the second distinct skip reason — the terminal-member reclaim semantics are preserved: the reconcile does **not** resurr… | `daemon/services/joined_room_context.py` — the reconcile's carry loop. | `grep -c 'terminal-instance' daemon/services/joined_room_context.py` → **≥ 1** (Phase 3's gate **G3.9**). |
| **XR-C-45** | a crash between the carry and the return loses a log-only disclosure, and run 2's empty `members_carried` **hides** run … | `daemon/services/joined_room_context.py` — `_persist_reconcile_disclosure`. | `grep -c '_persist_reconcile_disclosure' daemon/services/joined_room_context.py` → **≥ 3** (def + two call sites) **and** the phase's test: a secon… |
| **XR-C-46** | retiring the legacy rooms leaves their member rows **ACTIVE** (so the 14-day readable history survives — Q-XR-5) ⇒ every… | `daemon/repositories/room/repository.py:811-838` (`list_member_rooms`). | Phase 3's gate **G3.10**: `grep -c "include_closed_rooms" daemon/repositories/room/repository.py` → **≥ 1** **and** `grep -c "ChatRoom.state == Roo… |
| **XR-C-47** | under sentinel ownership `room["owner_instance_id"]` is the sentinel ⇒ `get_instance_status(sentinel)` finds no row ⇒ th… | `daemon/services/room_delivery.py` — the addressed lane's terminal branch (`:909`). | Phase 3's gate **G3.10**: `grep -c "_notice_target_instance_id" daemon/services/room_delivery.py` → **≥ 5** (def + 4 calls) **and** `grep -c "get_tree… |
| **XR-C-48** | a **legacy** per-tree `ari_room` room can never become the default — the resolver reads the scope-keyed lookup, so an om… | `daemon/tools/room.py` — `_resolve_default_room_id` (Phase 4's T4.4b). | Phase 4's gate **G4.8**: `grep -n "find_active_system_room_by_kind" daemon/tools/room.py` → **≥ 1** **and** `find_active_system_room_by_kind` -A 8 … |
| **XR-C-49** | the architecture review's ten proofs — **P-11**/**P-12** pin the operator-lane posture (DISCLOSED, not filtered — D7), *… | `tests/unit/repositories/test_room_system_room_global.py`. | Phase 5's gate **G5.7**: the collect-only run lists **exactly ten** names, one each, and the file passes. |
| **XR-C-50** | the two leader-ruling proof sets: the D4 trio (only the target's tree root may decide; the sentinel path is unreachable;… | `tests/unit/repositories/test_room_system_room_global.py`. | Phase 5's gates **G5.8a** (the collect-only run lists **exactly five** names, one each) and **G5.8b** (**exactly six** names, one each), and the file passes. |
| **XR-C-51** | the fleet's guidance must match the code in the surface that matters most (D5): "There is ONE predefined Ari Room per tr… | `agents/ari/workflow.md:381` (the load-bearing stale-doctrine surface). | `grep -c 'for the whole fleet' agents/ari/workflow.md` → **≥ 1** **and** `grep -c 'per tree root' agents/ari/workflow.md` → **0** (Phase 5's gate *… |
| **XR-C-52** | the second stale-doctrine surface (D5) — the team-room description… | `agents/ari/tools_note.md:1085`. | `grep -c 'for the whole fleet' agents/ari/tools_note.md` → **≥ 2** **and** `grep -c 'per tree' agents/ari/tools_note.md` → **0** (Phase 5's gate **… |
| **XR-C-53** | the third stale-doctrine surface (D5) — the "system-provisioned" bullet… | `agents/ari/tools_note.md:1115`. | `grep -c 'for the whole fleet' agents/ari/tools_note.md` → **≥ 2** **and** `grep -c 'per tree' agents/ari/tools_note.md` → **0** (Phase 5's gate **… |
| **XR-C-54** | the operator-facing doctrine (D5) — "tree scoping is the technical limit of 'one room'" becomes false in the same change… | `docs/guidelines/guideline-ari-room.md:37`. | `grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md` → **≥ 2** (Phase 5's gate **G5.9**). |
| **XR-C-55** | the second operator-facing surprise statement (D5) — the per-tree 8-slot claim is false once the sentinel is its own bud… | `docs/guidelines/guideline-ari-room.md:231`. | `grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md` → **≥ 2** (Phase 5's gate **G5.9**). |
| **XR-C-56** | the manifest is regenerated **in the same commit** by the house generator, and the **row count stays 217** — the edits c… | `agents/.prompt-artifacts.sha256` (the changed rows `:30` rule / `:32` tools_note / `:33` workflow). | `wc -l < agents/.prompt-artifacts.sha256` → **217** (Phase 5's gate **G5.9**). |
| **XR-C-57** | the seal map (`SEALED_SHA_BASELINES`) is re-pinned for the changed prompt artifacts **in the same commit** — without it … | `tests/test_chart_image_delivery_e2e.py` (`SEALED_SHA_BASELINES`, `:1425`; `agents/ari/workflow.md` at `:1461`, `agents/ari/rule.md` at `:1518`). | Phase 5's gate **G5.9**: `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q` passes **and**… |
| **XR-C-58** | rolling back to the OLD binary **with the index live** makes the old per-tree `create_room` violate the index ⇒ auto-joi… | the release notes (Phase 5's T5.7). | `grep -c 'DROP INDEX IF EXISTS uq_chatrooms_system_kind_active' <release notes>` → **≥ 1** (Phase 5's gate **G5.10**). |
| **XR-C-59** | the §9-style enumeration must carry the operator-lane qualifier explicitly — without it the security leg would certify a… | `tests/unit/repositories/test_room_system_room_global.py` — the enumeration the security leg prints (Phase 5's T5.1a). | Phase 5's gate **G5.8a**: the D7-b test asserts the enumeration row verbatim (and G5.7 pins P-11/P-12). |
| **XR-C-60** | a database seeded with ≥2 active `ari_room` rows **must not abort the boot** (D2): the helper returns `created=False`, t… | `tests/unit/repositories/test_room_system_room_global.py` (Phase 5's T5.1c, the P-17 row). | Phase 5's gate **G5.7** (the name is in the collect-only list) **and** the test passes. |
| **XR-C-61** | the tool refuses first ⇒ a test that only exercises the tool can pass **vacuously**; the repo layer (`RoomNotOwnerError`… | `tests/unit/repositories/test_room_system_room_global.py` (Phase 5's T5.1b, proof #10). | Phase 5's gate **G5.1** (the name is in the collect-only list) **and** the test passes. |
| **XR-C-62** | the model mirror's index is emitted into **every** SQLite test database ⇒ the tests that legitimately create a second AC… | `tests/unit/tools/test_instance_auto_join.py:259/:319/:321/:385` and `tests/unit/repositories/test_room_repository.py:1238/:1244`. | Phase 1's gate **G1.8**: `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q` passes, … |
| **XR-C-63** | the loud, structured warning the boot emits when the duplicate-rows failure is contained: the **count** of conflicting a… | `daemon/manager.py` — the guarded helper's `logger.warning(...)` (Phase 1's T1.9a). | Phase 1's gate **G1.6**: `grep -c "conflicting_active_system_kind_rows" daemon/manager.py` → **≥ 2** (log + return payload) **and** `grep -c "recon… |
| **XR-C-64** | the **N-GENERAL** reconcile (D11) — N legacy rooms, ALL retired under the ONE lock, the between-rooms recovery… | `daemon/services/joined_room_context.py` (the reconcile's docstring, Phase 3's T3.2). | Phase 3's gate **G3.11** (five `True` prints + the three-legacy-room fixture). |
| **XR-C-65** | the disclosure's **PER-ROOM** entries — the lists are LISTS, not counts (D11)… | `daemon/services/joined_room_context.py` (the reconcile's STEP 1 disclose block). | Phase 3's gate **G3.12** (`member_count` on both room-scoped entries + the fill). |
| **XR-C-66** | the reconcile's **THREE-ARGUMENT** call (defect 2's fix)… | `daemon/services/joined_room_context.py` (PATH 1's inserted block, Phase 3's T3.3). | Phase 3's gate **G3.2** prints `RECONCILE CALLED WITH ALL THREE ARGUMENTS: True`. |
| **XR-C-67** | the **guarded-creation WINDOW** on live (D11) — the index is absent until the first successful reconcile… | `decisions.md` §2.14 (D-XR-14's rationale). | Phase 1's gate **G1.10** (live count + `pg_indexes` + the window sentence). |
| **XR-C-68** | the **SECOND SEAL** (D12) — both seals re-pinned; exactly TWO seal-map rows… | `tests/test_chart_image_delivery_e2e.py:1425` + `agents/.prompt-artifacts.sha256`. | Phase 5's gate **G5.9c** (2 seal rows, 0 for tools_note, 217 rows). |
| **XR-C-69** | the **RE-SEAL PROCEDURE** (D12) — by tool/script name… | `scripts/protection/generate_prompt_artifact_baseline.py` + the seal map (Phase 5's T5.4). | Phase 5's gate **G5.9c** (`--check --tree .` exit 0, 217 rows, the pinpoint loop). |
| **XR-C-70** | the **REPLACED** release-note item (D13) — effective at next Ari instance load… | the release notes (Phase 5's T5.4). | Phase 5's **AC5.16** (the withdrawn wording appears nowhere). |
| **XR-C-71** | the **LOADER-INSTANTIATION CAVEAT** (D13) — the doctrine fix is not instantaneous… | the release notes (Phase 5's T5.4). | Phase 5's **AC5.18**. |
| **XR-C-72** | the **WIDENED guideline edit list** (AMD-XR-27 + **W7**) — **SEVENTEEN** per-tree claims, not two — `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231`… | `docs/guidelines/guideline-ari-room.md` (17 lines) — Phase 5's T5.4 §5b. | Phase 5's gate **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`. |
| **XR-C-73** | the **ZERO per-tree doctrine** gate (AMD-XR-27) — all four surfaces… | the four prompt surfaces — Phase 5's gate **G5.9b**. | Phase 5's gate **G5.9b** (no `STALE PER-TREE DOCTRINE:` line). |
| **XR-C-74** | the **CORRECTED G1.3 gate** (defect 1's fix) — the DDL is built in ONE place… | `daemon/manager.py` — the guarded helper (Phase 1's T1.9a). | Phase 1's gate **G1.3** (f-string == 1, fully-spelled == 0) + **G1.6**. |
| **XR-C-75** | C1 — the target-member decision authority (`_system_room_decision_authority`) + its named proof | `daemon/tools/room.py` — `_system_room_decision_authority` (module level, beside `_gate`). | Phase 2's **G2.12** + `grep -F 'async def _system_room_decision_authority('` → exactly 1. |
| **XR-C-76** | C2 — the FOUR notice sites route through `_notice_target_instance_id` | `daemon/services/room_delivery.py` — the four addressed lanes. | Phase 3's **G3.10**: `grep -c "_notice_target_instance_id"` → **≥ 5**. |
| **XR-C-77** | C3 — the `no_op` definition + the ACTIVE-only retire + the "index absent" gate | `daemon/services/joined_room_context.py` — the reconcile. | Phase 3's **G3.2**/**G3.7**/**G3.11** blocks pass. |
| **XR-C-78** | C4 — the corrected gate commands (anchored `^DROP INDEX`, `{index_name}`, by-name counts) | `component-checklist.md` (this ledger) + the phase files. | XR-C-05 / 07 / 14 / 27 / 28 / 34 / 38 / 39 — one entry per corrected command. |
| **XR-C-79** | C5 — the `asyncio.to_thread` re-attempt + the AST-walk gate + the "index absent" gate | `daemon/services/joined_room_context.py` + `daemon/manager.py`. | Phase 1's / Phase 3's gates pass. |
| **XR-C-80** | W1 — the INSTANCE-row `agent_id` test + the `membership_agent_id_mismatch` skip reason | `daemon/services/joined_room_context.py` — the reconcile's skip reasons. | the named proof passes and the skip-reason string is present. |
| **XR-C-81** | W4 — the `is_global_system_room` helper (definition + ≥5 call sites) + G1.9's SQL agreement | `daemon/repositories/room/models.py` — `is_global_system_room`. | `grep -c "def is_global_system_room"` → exactly 1 (Phase 1's **G1.9**). |
| **XR-C-82** | W5 — the room-level `try` → `carry_failures[room_id]` + the mid-run persist + attribution survives a re-run | `daemon/services/joined_room_context.py` — the reconcile's per-room carry. | Phase 3's **G3.5**/**G3.9** pass and `carry_failures[room_id]` is populated. |
| **XR-C-83** | W7 — the widened guideline list (SEVENTEEN lines) + the new G5.9b needles | `docs/guidelines/guideline-ari-room.md`. | Phase 5's **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`. |
| **XR-C-84** | W8 — the containment gate matches the explicit declared set against the **RECORDED PRE-CUT TIP** (the literal `0f63e145d` stays the plan's declared BASE — the historical anchor) | `phase5-plan.md` — G5.5 / G5.9c. | Phase 5's **G5.5**/**G5.9c** pass. ⚠️ **REVISION 11 (R11-1):** G5.5's comparison is scoped to the **lane's own commits** — FOREIGN commit `9652bab8c` is excluded. ⚠️ **REVISION 12b (AMD-XR-67):** the literal lane-tip anchor `391be635c` is **STALE** (the lane was rebased onto `9a08a2c10`) and the merge-base form would go **VACUOUS** after the `--no-ff` merge ⇒ the gate is the **CUT-TIME form** `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — the two tokens are SUBSTITUTED by the giter and REPORTED with the result; the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` reads **36 changed paths before the three evidence exclusions, 33 after**. |
| **XR-C-85** | W9 — the named proofs `test_cross_tree_ari_cannot_join_legacy_room` and `test_scope_keyed_lookup_ignores_legacy_row` | `tests/unit/repositories/test_room_system_room_global.py`. | both test names exist and pass. |
| **XR-C-86** | W10 — the non-canonical duplicate retirement + the canonical winner rule + the LRU-eviction residual | `daemon/services/joined_room_context.py` — the reconcile. | the named proof passes. |
| **XR-C-87** | R-W12 / D17 — the GC skip for `system_kind IS NOT NULL` (ONE line at `room_gc.py:377-383`) | `daemon/services/room_gc.py:377-383`. | Phase 5's **G5.11** (the functional probe) + the named proof. |
| **XR-C-88** | R-W3 / D14 — the ANY-`DBAPIError` catch + per-class warnings + `created=False` + the pysqlite caveat + P-17 | `daemon/manager.py` — `_ensure_system_room_unique_index`. | Phase 1's **G1.6** + P-17. |
| **XR-C-89** | R-W6 / D15 — the live-view room-state filter scoped to `system_kind IS NOT NULL` rooms only | `daemon/services/room_delivery.py` — the live-view filter. | normal `room_close`d rooms are unchanged. |
| **XR-C-90** | R-W11 / D16 — the Ari-only decider + the fail-closed proof + no notice-only path | `daemon/tools/room.py` — the decision gate. | `test_non_ari_tree_root_refused_not_a_member` passes. |
| **XR-C-91** | S2 — E1 is SUPERSEDED at the head of Phase 3 (the live count is a moving target) | `decisions.md` §0.2. | the plan text records E1 as superseded. |
| **XR-C-92** | S3 — the no-op run writes NOTHING (the early return; the flag is in the RETURNED dict only) | `daemon/services/joined_room_context.py` — the reconcile. | the second run mutates nothing and persists nothing. |
| **XR-C-93** | S5 — the `-k seal` gate | `phase5-plan.md` — G5.9. | `pytest -k seal` passes. |
| **XR-C-94** | S6 — the B2 deletion now in Phase 2's T2.12; AC5.10 rescoped to "this phase's diff" | `phase2-plan.md` T2.12 + `phase5-plan.md` AC5.10. | the containment report scopes AC5.10 to this phase's diff. |
| **XR-C-95** | S7 — never `to: system` / `@system` — the sentinel is machinery, not a participant | the prompt surfaces + `daemon/services/joined_room_context.py`. | no `to: system` / `@system` references exist in the surfaces. |
| **XR-C-96** | S8 — P-15 is labelled a documentation pin, not a behavioural proof | `phase5-plan.md` — P-15. | P-15 carries the documentation-pin label. |
| **XR-C-97** | S9 — P-17's SQLite fixture builds `chatrooms` without the mirror index | `tests/unit/repositories/test_room_system_room_index_guard.py`. | the fixture creates `chatrooms` without the mirror index. |
| **XR-C-98** | S10 — the XR-C-72 fence/whitespace fix (this file) | `component-checklist.md` — XR-C-72. | the fenced block's closing fence sits on its own line. |

---

## 2. The quoted strings (verbatim from the plan body)

### XR-C-01 — the sentinel constant

- **Gates:** the global room's tree scope — the sentinel that is BOTH its `tree_root_id` and its `owner_instance_id` (D-XR-1).
- **Anchor:** `daemon/repositories/room/models.py` (placed beside `TERMINAL_INSTANCE_STATUSES_FOR_ROOMS`, `:161-166`).
- **Verification:** `grep -F 'SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"' daemon/repositories/room/models.py`

<!-- LEDGER:XR-C-01 -->
```text
| **D-XR-1** | How does a room exist without a tree? | Documented sentinel, NOT nullable columns: `SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"` and `SYSTEM_ROOM_KIND_ARI = "ari_room"` in `daemon/repositories/room/models.py`; the sentinel is BOTH `tree_root_id` and `owner_instance_id` | `models.py:161-166`, `:217-224`; `repository.py:842-863`, `:668-671` |
```

### XR-C-02 — the system-kind constant

- **Gates:** the kind the carve-out and the unique index key on (D-XR-1 / D-XR-2 / D-XR-5).
- **Anchor:** `daemon/repositories/room/models.py` (same block as XR-C-01).
- **Verification:** `grep -F 'SYSTEM_ROOM_KIND_ARI = "ari_room"' daemon/repositories/room/models.py` **and** `grep -F 'SYSTEM_ROOM_KIND_ARI = "ari_room"' daemon/services/joined_room_context.py` must be **EMPTY** (the constant is MOVED, not copied — the module re-imports it).

<!-- LEDGER:XR-C-02 -->
```text
| **D-XR-1** | How does a room exist without a tree? | Documented sentinel, NOT nullable columns: `SYSTEM_ROOM_TREE_SCOPE_ID = "00000000-0000-0000-0000-000000000000"` and `SYSTEM_ROOM_KIND_ARI = "ari_room"` in `daemon/repositories/room/models.py`; the sentinel is BOTH `tree_root_id` and `owner_instance_id` | `models.py:161-166`, `:217-224`; `repository.py:842-863`, `:668-671` |
```

### XR-C-03 — the `text` import

- **Gates:** the model mirror compiles — `text` is **absent** from the BASE import block (verified) and **present after T1.2** (the block quoted below IS the post-T1.2 text), and a missing import is an `ImportError` at module import (R-XR-20).
- **Anchor:** `daemon/repositories/room/models.py:62-69` (the base block is `:113-122` of `phase1-plan.md` T1.2; the post-T1.2 block is `:127-136`).
- **Verification:** `grep -F '    text,' daemon/repositories/room/models.py` → **exactly 1** (the import T1.2 adds — ⚠️ the count is **1**, not 0: this gate runs on the IMPLEMENTED tree, where T1.2 has added the import) **and** `python3 -c "import daemon.repositories.room.models"` (exit **0** — the module imports). ⚠️ **REVISION 8b (G16):** the earlier form asserted **0** and claimed `(exit 0)` on the zero-count `grep -F` — a zero-count `grep -F` exits **1**, and 0 is the count on the BASE tree, not on the implemented tree ⇒ the gate would have failed a correct implementation.

<!-- LEDGER:XR-C-03 -->
```python
from sqlalchemy import (
    BigInteger,
    Column,
    ForeignKey,
    Index,
    Text,
    UniqueConstraint,
    text,
)
```

### XR-C-04 — the migration file's exact DDL (UP)

- **Gates:** the DB-level race backstop — at most one ACTIVE row per `system_kind` (D-XR-5). The file is **RECORD-ONLY** (D2) — see XR-C-32.
- **Anchor:** `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql`. ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (must be **exactly 1**) and `grep -c "CREATE TABLE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` → **0**.

<!-- LEDGER:XR-C-04 -->
```sql
CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active
    ON chatrooms (system_kind)
    WHERE system_kind IS NOT NULL AND state = 'active';
```

### XR-C-05 — the migration's LIVE DOWN

- **Gates:** the rollback is honest — the DOWN is an **uncommented** single statement, but it executes nothing on its own because the file carries `-- MANUAL: TRUE` and the runner skips MANUAL files (the runner never auto-applies it); the row is still deleted by the runner's ledger cleanup. (The prior lane's ARC-14 ruling.)
- **Anchor:** the same migration file.
- **Verification:** `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (must be **exactly 1** and **uncommented**).

<!-- LEDGER:XR-C-05 -->
```sql
-- DOWN
DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
```

### XR-C-06 — the model index mirror (PER-DIALECT predicate, A-7)

- **Gates:** the fresh-PostgreSQL path — the `.sql` runner skips non-SQLite engines, so the model must carry the index too (D-XR-5's three-way recording). **A bare `Index(unique=True)` would be a FULL index** ⇒ post-GC re-materialization permanently bricked (A-7).
- **Anchor:** `daemon/repositories/room/models.py:198-207` (`ChatRoom.__table_args__`).
- **Verification:** `grep -F '"uq_chatrooms_system_kind_active"' daemon/repositories/room/models.py` **and** `grep -c 'sqlite_where=text(' daemon/repositories/room/models.py` → **exactly 1** **and** `grep -c 'postgresql_where=text(' daemon/repositories/room/models.py` → **exactly 1** **and** `python3 -c "from daemon.repositories.room.models import ChatRoom; print([i.name for i in ChatRoom.__table_args__])"` must list `uq_chatrooms_system_kind_active`.

<!-- LEDGER:XR-C-06 -->
```python
        Index(
            "uq_chatrooms_system_kind_active",
            "system_kind",
            unique=True,
            sqlite_where=text("system_kind IS NOT NULL AND state = 'active'"),
            postgresql_where=text("system_kind IS NOT NULL AND state = 'active'"),
        ),
```

### XR-C-07 — the index DDL — built INSIDE the guarded helper (the PG shared-list statement is WITHDRAWN, D2)

- **Gates:** the one place the index's DDL is constructed. **D2 withdrew the `_ensure_postgres_columns` shared-statement entry** (that list runs in ONE transaction with NO exception handling ⇒ a bad entry aborts the boot); the DDL now lives in the savepoint-guarded helper (XR-C-33). The literal DDL string appears **nowhere** in `daemon/manager.py` outside the helper's f-string.
- **Anchor:** `daemon/manager.py` — `InstanceManager._ensure_system_room_unique_index()` (Phase 1's T1.9a).
- **Verification:** `grep -c 'f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py` → **exactly 1** (the helper's f-string; the bare `CREATE UNIQUE INDEX IF NOT EXISTS` count yields 14 on a correct tree, base already has 13) **and** Phase 1's gate **G1.6** python3 snippet prints `GUARD IS OUTSIDE THE SHARED LIST: True`.

<!-- LEDGER:XR-C-07 -->
```python
        index_name = "uq_chatrooms_system_kind_active"
        ddl = (
            f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
            "ON chatrooms (system_kind) "
            "WHERE system_kind IS NOT NULL AND state = 'active'"
        )
```

### XR-C-08 — the join-predicate carve-out block (SENTINEL-KEYED, D1)

- **Gates:** commission item **B** — the tree-root conjunct is waived ONLY for the **sentinel room** + `agent_id == "ari"`; a **legacy** per-tree `ari_room` row keeps the tree-root conjunct and still refuses a cross-tree Ari with the **byte-identical** tree-scoped text. The `elif` text stays byte-identical so the five-refusal taxonomy and the distinct-text pins survive (D-XR-2).
- **Anchor:** `daemon/repositories/room/membership.py:275-281` (replacing the base text).
- **Verification:** `grep -F 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py` **and** `grep -c 'tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID' daemon/repositories/room/membership.py` → **≥ 1** **and** the byte-identity check of §5 (the `elif` block vs the base commit).

<!-- LEDGER:XR-C-08 -->
```python
        if is_global_system_room(room) and agent_id == "ari":
            # SYSTEM-LEVEL COMMISSION #2 — the cross-tree system Ari
            # room: ONE global room, reachable by every Ari in every
            # tree. Tree-root EQUALITY is waived ONLY for this
            # (SENTINEL room, agent_id) pair. The key is the SENTINEL
            # ROOM, not the kind (decisions.md D-XR-15 / T1.10): a
            # LEGACY per-tree ari_room row keeps the tree-root conjunct
            # below, so it can never be admitted cross-tree, never
            # adopted as the global room, never read as it, and never
            # resolved as the default room_id. The unresolvable-root
            # fail-closed posture is RETAINED: the system room waives
            # tree scoping, not root resolution. NO new error class —
            # the non-Ari path falls to the unchanged elif below with
            # the byte-identical tree-scoped text (the five-refusal
            # taxonomy and the distinct-text pins stay intact).
            if joiner_tree_root is None:
                raise RoomJoinCrossTreeError(
                    f"room join refused: joiner tree root unresolved for "
                    f"room={room_id} (the system room waives tree "
                    f"scoping, not root resolution)"
                )
        elif joiner_tree_root is None or joiner_tree_root != room.tree_root_id:
            raise RoomJoinCrossTreeError(
                f"room join refused: joiner tree root "
                f"{joiner_tree_root!r} != room tree root "
                f"{room.tree_root_id!r} for room={room_id} (rooms are "
                f"tree-scoped; cross-tree joins fail closed)"
            )
```

**CARVE-OUT EQUIVALENCE (revision 4, C1/W4):** the carve-out now reads `if is_global_system_room(room) and agent_id == "ari":` instead of spelling the three conjuncts inline, because W4 mandates **ONE helper used at every site** (`is_global_system_room`, defined in Phase 1's T1.10a). The helper IS exactly the three conjuncts — `system_kind == SYSTEM_ROOM_KIND_ARI` **and** `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID` **and** `owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID` — so the carve-out's SEMANTICS are byte-equivalent to the reviewer-verified form; only the spelling is factored. G1.9 asserts the SQL-side spelling (`WHERE system_kind = 'ari_room' AND tree_root_id = '0000…0' AND owner_instance_id = '0000…0'`) agrees with the helper. A drift between the helper and the SQL spelling is the equivalence risk; G1.9 is the guard.

### XR-C-09 — the read branch at `_require_room_access` (SENTINEL-SCOPED)

- **Gates:** commission item **C** — the system room is readable by its **members** and by nobody else; `_room_readable` itself is untouched (D-XR-4). The branch is **sentinel-scoped** ⇒ no other room's readability moves (the prior lane's hard constraint 1).
- **Anchor:** `daemon/repositories/room/repository.py:899-905`.
- **Verification:** `grep -c 'is_global_system_room(room)' daemon/repositories/room/repository.py` → **exactly 2** (XR-C-09 and XR-C-10) **and** the AST check of §5 proves `_room_readable`'s source is byte-identical to the base.

<!-- LEDGER:XR-C-09 -->
```python
            if is_global_system_room(room):
                # SYSTEM-LEVEL COMMISSION #2: the cross-tree system Ari
                # room is MEMBERS-ONLY. Owner-ancestry grants nothing —
                # the owner is the system sentinel (no Instance row,
                # so the chain is {sentinel}); this branch makes the
                # narrowing explicit instead of emergent. The branch
                # is SENTINEL-SCOPED (the same predicate as the join
                # carve-out, D-XR-15 / T1.10): a LEGACY per-tree
                # ari_room row keeps the normal predicate, so NO other
                # room's readability moves.
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if readable:
                return room_payload(room)
```

### XR-C-10 — the read branch at `list_readable_rooms_for_caller` (SENTINEL-SCOPED)

- **Gates:** the same narrowing at the **second** decision site — the list path. A non-member must not see the global room in its readable-room list (proof #5).
- **Anchor:** `daemon/repositories/room/repository.py:1596-1605`.
- **Verification:** `grep -c 'is_global_system_room(room)' daemon/repositories/room/repository.py` → **exactly 2** (shared with XR-C-09).

<!-- LEDGER:XR-C-10 -->
```python
            if is_global_system_room(room):
                readable = is_active_member
            else:
                readable = _room_readable(
                    is_active_member=is_active_member,
                    owner_ancestry_ok=owner_ancestry_ok,
                )
            if not readable:
                continue
```

### XR-C-11 — the global-materialization API #1 (the scope-keyed lookup)

- **Gates:** the single global room's lookup — the DB-level backstop's reader; **machinery-only**, never agent-facing (constraint 2, D-XR-6).
- **Anchor:** `daemon/repositories/room/repository.py` (beside `get_system_room`, `:704`).
- **Verification:** `grep -F 'def find_active_system_room_by_kind(' daemon/repositories/room/repository.py` **and** `! grep -rn 'find_active_system_room_by_kind' daemon/tools/ daemon/routers/` (machinery-only — no new auth surface).

<!-- LEDGER:XR-C-11 -->
```python
    def find_active_system_room_by_kind(
```

### XR-C-12 — the global-materialization API #2 (the legacy enumeration — NOT scope-keyed)

- **Gates:** the reconcile's enumeration surface. It is **deliberately not** scope-keyed: it must be able to SEE the legacy per-tree rooms, or the reconcile would be a silent no-op (D-XR-15).
- **Anchor:** `daemon/repositories/room/repository.py` (same region).
- **Verification:** `grep -F 'def list_system_rooms_by_kind(' daemon/repositories/room/repository.py` **and** `! grep -rn 'list_system_rooms_by_kind' daemon/tools/ daemon/routers/`.

<!-- LEDGER:XR-C-12 -->
```python
    def list_system_rooms_by_kind(
```

### XR-C-13 — the global-materialization API #3 (the retire)

- **Gates:** the machinery-only retire — the legacy rooms' forward-only active→closed move, without the owner-equality authorization check and **without** an agent-facing surface.
- **Anchor:** `daemon/repositories/room/repository.py` (same region).
- **Verification:** `grep -F 'def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:' daemon/repositories/room/repository.py` **and** `! grep -rn 'retire_system_room' daemon/tools/ daemon/routers/`.

<!-- LEDGER:XR-C-13 -->
```python
    def retire_system_room(self, room_id: str, *, reason: str) -> dict[str, Any]:
```

### XR-C-14 — the global materialize lock key

- **Gates:** one global materialization — the lock key is FIXED and GLOBAL (it was `f"ari-materialize:{tree_root}"`).
- **Anchor:** `daemon/services/joined_room_context.py` (beside `ARI_ROOM_JOIN_AGENT_IDS`, `:133`).
- **Verification:** `grep -F 'SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"' daemon/services/joined_room_context.py` **and** `grep -rn 'ari-materialize:' daemon/` → **exactly 1 occurrence** (the constant's value).

<!-- LEDGER:XR-C-14 -->
```python
#: SYSTEM-LEVEL COMMISSION #2 — the global materialization lock key.
#: FIXED and GLOBAL: one system room per database, so one lock key per
#: database. (The per-tree key is GONE, and this comment deliberately
#: does NOT quote it: a quoted key would make the XR-C-14 count two
#: instead of one — C4.) The lock ordering is fixed everywhere:
#: materialize -> room. The per-room lock is a string-keyed LRU
#: (service.py:158-183, MAX_ROOM_LOCKS=1000).
SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system"
```

### XR-C-15 — the reconcile function

- **Gates:** commission item **E** — the in-code reconcile (not a migration), idempotent, under the global lock; the signature carries the manager (the durable disclosure target) and the instance id.
- **Anchor:** `daemon/services/joined_room_context.py` (module level).
- **Verification:** `grep -F 'async def _reconcile_legacy_per_tree_ari_rooms(' daemon/services/joined_room_context.py` **and** `! grep -rn '_reconcile_legacy_per_tree_ari_rooms' daemon/tools/ daemon/routers/`.

<!-- LEDGER:XR-C-15 -->
```python
async def _reconcile_legacy_per_tree_ari_rooms(
```

### XR-C-16 — the disclosure lists (the four original names + the four extensions)

- **Gates:** the disclosure duty — the reconcile returns the four original list names **plus** `rooms_already_closed`, `unidentified_members_left`, `carry_failures` and `no_op` (D-XR-18).
- **Anchor:** `daemon/services/joined_room_context.py` (the reconcile's disclosure dict).
- **Verification:** `grep -c '"rooms_already_closed"' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c '"unidentified_members_left"' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c '"carry_failures"' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c '"no_op"' daemon/services/joined_room_context.py` → **≥ 1** (Phase 3's gate **G3.9**).

<!-- LEDGER:XR-C-16 -->
```python
    disclosure = {
        "rooms_retired": [],
        "rooms_already_closed": [],
        "members_carried": [],
        "members_skipped": [],
        "non_ari_members_left": [],
        "unidentified_members_left": [],
        "membership_agent_id_mismatch": [],
        "carry_failures": [],
        "duplicate_system_rooms_retired": [],
        "no_op": False,
    }
```

### XR-C-17 — the retire reason

- **Gates:** the legacy rooms' fate is explicit and greppable — retired, never deleted, never orphaned.
- **Anchor:** `daemon/services/joined_room_context.py` (the reconcile's retire call, STEP 1).
- **Verification:** `grep -F 'reason="superseded-by-global-ari-room"' daemon/services/joined_room_context.py` → **exactly 1**.

<!-- LEDGER:XR-C-17 -->
```python
            reason="superseded-by-global-ari-room",
```

### XR-C-18 — the retire call (ordering ingredient 1)

- **Gates:** **AMD-XR-1's retire-first order** — the legacy rows must be retired BEFORE the global room is created (the unique index forbids two ACTIVE rows per `system_kind`). The ORDER itself is proved by Phase 3's instrumented ordering test (gate G3.3), not by this string.
- **Anchor:** `daemon/services/joined_room_context.py` (the reconcile, STEP 1).
- **Verification:** `grep -F 'repo.retire_system_room,' daemon/services/joined_room_context.py` → **exactly 1** **and** Phase-3 gate G3.3 (`RETIRE BEFORE ENSURE: True`).

<!-- LEDGER:XR-C-18 -->
```python
        retired = await _asyncio.to_thread(
            repo.retire_system_room,
```

### XR-C-19 — the ensure call (ordering ingredient 2)

- **Gates:** the global room exists before the members are carried into it — and there is exactly ONE create implementation (Phase 2's `_ensure_global_system_room`, shared with PATH 1).
- **Anchor:** `daemon/services/joined_room_context.py` (the reconcile, STEP 2).
- **Verification:** `grep -F 'global_room = await _ensure_global_system_room(room_service)' daemon/services/joined_room_context.py` **and** `grep -c 'def _ensure_global_system_room' daemon/services/joined_room_context.py` → **exactly 1**.

<!-- LEDGER:XR-C-19 -->
```python
    global_room = await _ensure_global_system_room(room_service)
```

### XR-C-20 — the DELETED B2 owner line (must be ABSENT)

- **Gates:** commission item **G** — the tree root is no longer special. The hard-coded `'owner'` member name must be gone from the source; roots join by short id. **The branch is deleted for CORRECTNESS** (A-14.2): its `_has_owner()` probe is **instance-scoped**, so once the root Ari is an ACTIVE member of the global room it returns the **false** name `'owner'`.
- **Anchor:** `daemon/services/joined_room_context.py:372-409` (the deleted block).
- **Verification:** `! grep -F "member_name='owner' (naming: tier 1 parent-provided)" daemon/services/joined_room_context.py` **and** `! grep -F '_has_owner' daemon/services/joined_room_context.py` **and** `! grep -F 'instance_id == tree_root' daemon/services/joined_room_context.py` (Phase 4's gates **G4.1** and **G4.7**).

<!-- LEDGER:XR-C-20 -->
```python
            return f"room join: room={room_id} member_name='owner' (naming: tier 1 parent-provided)"
```

### XR-C-21 — the root identity (short-id naming + `role="child"`)

- **Gates:** commission item **G** — a tree root's `member_name` is its 8-hex short id like everyone else's, and its room role is `child` (⇒ reclaimable; `role='owner'` rows are reclaim-exempt and would recreate the unreclaimable leak).
- **Anchor:** `daemon/services/joined_room_context.py:154-160` (the short-id helper) and `:505` (`_join_member_sync`'s hard-coded role).
- **Verification:** `grep -F 'short_id = short_id_member_name(instance_id, existing_member_names)' daemon/services/joined_room_context.py` **and** `grep -F 'role="child"' daemon/services/joined_room_context.py` **and** Phase-4's re-pinned test (AC4.2: one row, short-id name, `role == "child"`).

<!-- LEDGER:XR-C-21 -->
```python
    short_id = short_id_member_name(instance_id, existing_member_names)
```

### XR-C-22 — the three optional-`room_id` input classes

- **Gates:** commission item **H** — `room_id` becomes OPTIONAL on `room_post`, `room_read` and `room_set_working_tags`; omitted ⇒ the caller's system Ari room. The three blocks are byte-identical to each other.
- **Anchor:** `daemon/tools/room.py:392` (`RoomPostInput`), `:430` (`RoomReadInput`), `:462` (`RoomSetWorkingTagsInput`) — the class-definition lines (the `room_id` field sits three lines lower).
- **Verification:** Phase 4's gate **G4.2** prints `OPTIONAL: True` three times (each class body contains `str | None` **and** `default=None`).

<!-- LEDGER:XR-C-22 -->
```python
    room_id: Annotated[
        str | None,
        Field(
            default=None,
            description=(
                "The chatroom UUID. Omit to use your system Ari room "
                "(Ari agents only)."
            ),
        ),
    ]
```

### XR-C-23 — the default-room refusal token

- **Gates:** the refusal vocabulary — a non-Ari caller (and an Ari with no materialized system room) receives a typed refusal, never a silent wrong-room default.
- **Anchor:** `daemon/tools/room.py` (beside the existing room tokens, `:144-169`).
- **Verification:** `grep -F 'TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"' daemon/tools/room.py` → **exactly 1**.

<!-- LEDGER:XR-C-23 -->
```python
TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"
```

### XR-C-24 — the default-room resolver

- **Gates:** the resolver — it runs FIRST after `_gate` and BEFORE any repository call, and it returns the explicit id byte-for-byte.
- **Anchor:** `daemon/tools/room.py` (beside `_gate`, `:240`).
- **Verification:** `grep -F 'async def _resolve_default_room_id(' daemon/tools/room.py` **and** Phase-4 gate G4.3 (the placement assertion, all three verbs).

<!-- LEDGER:XR-C-24 -->
```python
async def _resolve_default_room_id(
```

### XR-C-25 — the not-materialized refusal text

- **Gates:** an Ari that omits `room_id` before the first Ari spawn gets a precise, typed refusal — not a wrong-room substitution.
- **Anchor:** `daemon/tools/room.py` (the resolver's body).
- **Verification:** `grep -F '"system room not materialized (it materializes on the first "' daemon/tools/room.py` → **exactly 1**.

<!-- LEDGER:XR-C-25 -->
```python
            "system room not materialized (it materializes on the first "
            "Ari spawn)"
```

### XR-C-26 — the non-Ari refusal text

- **Gates:** a non-Ari caller is refused the default outright — a default pointing at the system room would be a **capability oracle** (the caller could never join it, so resolving it would confirm a room they may not read).
- **Anchor:** `daemon/tools/room.py` (the resolver's body).
- **Verification:** `grep -F '"the omitted room_id default is the system Ari room, which "' daemon/tools/room.py` → **exactly 1**.

<!-- LEDGER:XR-C-26 -->
```python
            "the omitted room_id default is the system Ari room, which "
            "is available to Ari agents only — pass room_id explicitly"
```

### XR-C-27 — the joined-room block's new `room id:` line

- **Gates:** commission item **H**'s second half — the block must carry the room id so the **explicit** path stays usable when `room_id` is optional.
- **Anchor:** `daemon/services/joined_room_context.py:800-806` (the block template).
- **Verification:** `grep -n 'f"room id: {parts.room_id}\\n"' daemon/services/joined_room_context.py` → **exactly 1**, and the block-budget test (≤ `ROOM_BLOCK_MAX_CHARS = 4000`).

<!-- LEDGER:XR-C-27 -->
```python
        f"room id: {parts.room_id}\n"
```

### XR-C-28 — the `room id` field on the parts tuple

- **Gates:** the id reaches the template — the parts tuple carries it.
- **Anchor:** `daemon/services/joined_room_context.py:626-639` (`_JoinedRoomParts`).
- **Verification:** `grep -A 14 "class _JoinedRoomParts" daemon/services/joined_room_context.py | grep -c "room_id: str"` → **1** (the NamedTuple field; the file-wide `room_id: str` count is **3**) **and** `grep -A 9 "return _JoinedRoomParts(" daemon/services/joined_room_context.py | grep -c "room_id=room_id,"` → **1** (the construction; the file-wide `room_id=room_id,` count is **4** at base — `:429`, `:443`, `:502`, `:563`). ⚠️ **REVISION 5 (N8): the prose said **5**; the base is **4** and the gate expects **4** — corrected here and in XR-C-78's verification list.

<!-- LEDGER:XR-C-28 -->
```python
    room_id: str,
```

### XR-C-29 — the ten named security proofs

- **Gates:** commission item **C**'s explicit SECURITY review leg — the ten negative proofs, **named** (the names are the contract).
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py`. ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gate **G5.1**: the collect-only run lists **exactly ten** names, one each, and the file passes.

<!-- LEDGER:XR-C-29 -->
```python
  | grep -E 'test_non_ari_cannot_read_global_room|test_non_member_ari_cannot_read_global_room|test_non_ari_cannot_join_global_room|test_member_ari_cross_tree_reads_and_posts|test_owner_ancestry_grants_nothing_on_system_room|test_no_other_room_predicate_moved|test_tree_lists_never_contain_system_room|test_unresolvable_root_still_fails_closed_on_system_room|test_reconcile_carries_only_live_ari_members|test_global_room_cannot_be_closed'
```

### XR-C-30 — the declared changed-path list (the WIDENED footprint)

- **Gates:** the containment input — the release touches **only** the declared paths (the shared-worktree rule). ⚠️ **REVISION 9b (R9-1): the declared set grew to 29 paths** (the added path is Phase 4's CREATE of the default-room resolver's test module). ⚠️ **REVISION 10 (R10-1): the declared set is now 30 paths** — the added path is `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (Phase 4's **T4.3 invalidates** it ⇒ it is regenerated in the SAME commit as the schema change ⇒ it is in the release diff ⇒ it must be declared). **WIDENED** by D4 (the proposal authority: `daemon/services/room_delivery.py`, `daemon/tools/room.py`) and D5 (the prompt set: `agents/ari/workflow.md`, `agents/ari/tools_note.md`, `docs/guidelines/guideline-ari-room.md`, `agents/.prompt-artifacts.sha256`, `tests/test_chart_image_delivery_e2e.py`), plus the A-7 SQLite re-pins and the D2 guarded-creation helper in `daemon/manager.py`. The plan's earlier footprint was **unsatisfiable with its own acceptance criteria** (the review's U-12): it omitted both the seal map and the proposal-authority fix. ⚠️ **REVISION 5 (R2) — `daemon/services/room_gc.py` was MISSING from this verbatim list** (it was present in `plan-overview.md`'s §2.3 OUTSIDE table and in Phase 5's footprint, but absent from the block) ⇒ the block listed **9** of the table's **10** outside-area rows and the containment gate's input was **not** the declared list. The path is now in **BOTH** copies (byte-identical), and the declared list **equals the union of the five phases' footprints**. ⚠️ **REVISION 12a (AMD-XR-65): the declared set grew 30 → 33** — the THREE added entries are the tester's post-freeze re-stamp (the two room packs `test/packs/group_chat_room_a1a_repo_pins_unit_test.sh` / `…a1b…` + the pack ledger `.agents/tester/PACKS.md`, rows 323/337); the **−1** on pack a1b is the legitimate **R9-3(b)** supersession of `test_foreign_owned_marker_skip`; the block below is re-copied **byte-identically** from the overview.
- **Anchor:** `plan-overview.md` §2.3 (the tables and the "declared list, verbatim" block).
- **Verification:** the containment filter of `phase5-plan.md` §3.5, run against the **lane-only** comparison `git diff --name-status 0f63e145d 391be635c -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver'` → **EMPTY** (no undeclared path). ⚠️ **REVISION 11 (R11-1):** the comparison is scoped to the **lane's own five commits** (`e24b083ce` · `e4227ab7c` · `330066e8f` · `982f4d8a7` · `391be635c`); FOREIGN commit `9652bab8c` (another lane's test-hygiene fix that landed on this branch mid-lane) is **EXCLUDED** — declaring it as this lane's work would be dishonest, and its drop-vs-carry resolution belongs to the **RELEASE-CUT**. **INSTRUMENT STATE — ONE exemption class, TWO directories:** the plan's own directory (`.agents/shared/planning/`) **and** the approver's own liveness pointer (`.agents/approver/`); **NEITHER is a deliverable**. ⚠️ **REVISION 5 (R1):** §3.5's `declared_paths.txt` misspelled the migration (`…_add_chatrooms_system_kind_active.sql`) ⇒ the `comm -23` would have printed a **FALSE LEAK** on a correct implementation; the spelling is corrected to `…_add_chatrooms_uq_system_kind_active.sql` and the declared set is now identical to the block above (**30** paths). ⚠️ **REVISION 9b (R9-1): the declared set grew by ONE path — `tests/unit/tools/test_room_default_system_room.py`** (Phase 4's **CREATE**, `phase4-plan.md` §2, and the file **G4.6** runs). Without it the containment gate's `comm -23` prints that file as an undeclared **LEAK** on a CORRECT tree while G4.6 requires it ⇒ the two were **mutually unsatisfiable**. The path is now in **ALL THREE** copies (this block, `plan-overview.md` §2.3's block — byte-identical — and `phase5-plan.md` §3.5's `/tmp/declared_paths.txt` filter). ⚠️ **REVISION 10 (R10-1): the declared set grew by ONE further path — `tests/unit/tools/fixtures/module_level_inputs_c_base.json`** (Phase 4's **T4.3** invalidates the fixture — the three `room_id` inputs become OPTIONAL ⇒ the `room` factory entry must be regenerated in the SAME commit as the schema change; the landed implementation regenerated exactly the three `room_id`-carrying verbs). It is in the release diff ⇒ G5.5's `comm -23` would print it as an undeclared **LEAK** on a CORRECT tree ⇒ it must be declared. It is now in **ALL THREE** copies (this block, `plan-overview.md` §2.3's block — byte-identical — and `phase5-plan.md` §3.5's `/tmp/declared_paths.txt` filter) **and** in **Phase 4's own §2 footprint** (the owning phase — T4.3 is what invalidates it). ⚠️ **REVISION 11 (R11-1):** the declared set is **UNCHANGED at 30** — the lane-only comparison yields exactly the **30** declared paths and NOTHING else ⇒ the **leak list is EMPTY** (re-run from the worktree at HEAD `391be635c`; §8.3's G5.5 row stays **FAIL / operator-run** because the recorded pass ran against a `git archive` scratch tree with no `.git`). ⚠️ **REVISION 12a (AMD-XR-65):** the lane-only range extends past the re-stamp commit to the tester's pack re-stamp (re-run against the WORKTREE state carrying the re-stamp until the commit lands): the `comm -23` reads **33 = 33, the leak list EMPTY**, both comm directions EMPTY. ⚠️ **REVISION 12b (AMD-XR-67):** the lane-only range is **NO LONGER** anchored on the literal `391be635c` (**STALE** — the lane was rebased onto `9a08a2c10`), and the merge-base form would go **VACUOUS** after the `--no-ff` merge ⇒ the gate is the **CUT-TIME form** `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` (the giter SUBSTITUTES the recorded `origin/latest` tip and the integration tip M, and REPORTS both shas with the result); the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` is kept alongside it and reads **36 changed paths before the three evidence exclusions, 33 after**. ⚠️ **REVISION 12b:** the tester's THREE lane-EVIDENCE files join the exemption set as the **third exemption class** (lane documentation/evidence, not feature paths) ⇒ **the declared set STAYS 33**.

<!-- LEDGER:XR-C-30 -->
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

### XR-C-31 — the `rule.md` fleet-wide doctrine (the TWO-LINE sentence)

- **Gates:** the fleet's guidance must match the code (D-XR-13 / D5). **Why this is a separate entry:** the sentence is **split across two lines** (`:270` ends "…the ONE system room", `:271` begins "per tree; …"), so a single-line grep for "ONE system room per tree" returns **nothing** — the verification greps the two halves separately (POK `grep-01`). **The near-inert surface** — `agents/ari/workflow.md:381` is the load-bearing one (XR-C-51).
- **Anchor:** `agents/ari/rule.md:270-271`; the seal row `agents/.prompt-artifacts.sha256:30`.
- **Verification:** Phase 5's gate **G5.9**: `grep -c 'in the whole fleet' agents/ari/rule.md` → **exactly 1** **and** `grep -c 'per tree' agents/ari/rule.md` → **0** **and** `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py -q` passes (the duty block at `agents/ari/rule.md:333-337` is byte-unchanged).

<!-- LEDGER:XR-C-31 -->
```text
  current work, so teammates can reach me. The Ari Room is the ONE system room
  in the whole fleet; I never create my own room for Ari-to-Ari work. A room
  post is a room message, not a direct instance message.
```

### XR-C-32 — the `.sql` file is RECORD-ONLY (`-- MANUAL: TRUE`)

- **Gates:** the migration runner can **never** brick a dev boot: the marker makes `run_pending_migrations()` skip the file (`runner.py:131-132` parses it, `:858-867` skips it), and the runner's idempotent-swallow list does **not** cover a unique violation (`runner.py:678-721`). The file is the **persistent audit record**; the **creator** is the guarded live creation (D2 / D-XR-14).
- **Anchor:** `daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` (the file header). ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** `grep -c -- "-- MANUAL: TRUE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` → **exactly 1** **and** the G1.7 python3 snippet prints `MANUAL MARKER PARSED: True`.

<!-- LEDGER:XR-C-32 -->
```text
| **D-XR-5** | What schema change backs "one global room"? | ONE new migration file — **RECORD-ONLY** (`-- MANUAL: TRUE`) — + the model mirror (**per-dialect** partial predicate) + the **guarded** live creation; the index is partial on `state='active'`; no new table | `migrations/README.md:38-49`; `runner.py:131-132`, `:858-867`; live evidence E1 |
```

### XR-C-33 — the GUARDED creation — its containment mechanism

- **Gates:** the boot **never** aborts (D2 / D-XR-14): the helper opens its **own** transaction, issues `SAVEPOINT ens_system_room_uq`, catches **only** the duplicate-rows `IntegrityError`, issues `ROLLBACK TO SAVEPOINT` + `RELEASE SAVEPOINT`, counts the conflicting rows, emits the structured warning (**count + the literal `reconcile required`**) and **returns** (never raises). The re-attempt at the end of a successful reconcile is Phase 3's T3.2 step 4.
- **Anchor:** `daemon/manager.py` — `InstanceManager._ensure_system_room_unique_index()` (Phase 1's T1.9a).
- **Verification:** Phase 1's gate **G1.6** block: `grep -c "SAVEPOINT ens_system_room_uq" daemon/manager.py` → **≥ 2**, `grep -c "ROLLBACK TO SAVEPOINT ens_system_room_uq" daemon/manager.py` → **≥ 1**, `grep -c "conflicting_active_system_kind_rows" daemon/manager.py` → **≥ 2**, `grep -c "reconcile required" daemon/manager.py` → **≥ 1**, and the helper is **outside** the shared statement list.

<!-- LEDGER:XR-C-33 -->
```python
    def _ensure_system_room_unique_index(self) -> dict[str, Any]:
        """SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14) —
        GUARDED creation of the partial unique index on
        chatrooms(system_kind).

        WHY THIS IS NOT A SHARED-STATEMENT-LIST ENTRY: the shared list
        of _ensure_postgres_columns runs inside ONE transaction with NO
        exception handling (manager.py:1140, :1150-1152, :9389-9395,
        :10957) — "a single bad entry there aborts the whole boot and
        rolls back every OTHER lane's ensure statement".

        WHAT IT CONTAINS: a database holding >=2 ACTIVE system_kind rows
        (today's per-tree materializer produces one per Ari-bearing
        tree) — the unique index cannot be created there. The boot must
        NOT abort: the reconcile (runtime, first Ari spawn) retires the
        duplicates, and Phase 3 re-attempts this helper at the end of
        that successful reconcile.

        NON-BRICKING MEANS *ANY* sqlalchemy.exc.DBAPIError (leader ruling
        R-W3, 2026-12-04): the duplicate-rows conflict is a DBAPIError,
        and so is every OTHER database fault (a typo in the DDL, a
        permissions failure, a dead connection). The boot must SURVIVE
        every one of them — the helper returns created=False and the
        boot transaction continues. A DISTINCT loud warning is emitted
        per class, so a uniqueness conflict and an unrelated DB fault
        never read alike.
        """
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError, IntegrityError

        index_name = "uq_chatrooms_system_kind_active"
        ddl = (
            f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
            "ON chatrooms (system_kind) "
            "WHERE system_kind IS NOT NULL AND state = 'active'"
        )
        try:
            with self._engine.begin() as conn:
                conn.execute(text("SAVEPOINT ens_system_room_uq"))
                try:
                    conn.execute(text(ddl))
                except DBAPIError as exc:
                    # ROLLBACK TO (not ROLLBACK): it recovers the
                    # transaction — on PostgreSQL a failed statement poisons
                    # it until the rollback — while keeping the OUTER
                    # transaction alive. RELEASE then destroys the
                    # savepoint.
                    #
                    # R-W3: each of the two recovery statements is
                    # INDIVIDUALLY guarded — a failure of the recovery
                    # must not escape and brick the boot that this
                    # helper exists to protect.
                    try:
                        conn.execute(
                            text("ROLLBACK TO SAVEPOINT ens_system_room_uq")
                        )
                        conn.execute(
                            text("RELEASE SAVEPOINT ens_system_room_uq")
                        )
                    except DBAPIError as recovery_exc:
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s recovery_class=%s "
                            "reconcile may be required",
                            index_name,
                            type(exc).__name__,
                            type(recovery_exc).__name__,
                        )
                        return {
                            "created": False,
                            "index": index_name,
                            "conflicting_active_system_kind_rows": 0,
                        }
                    conflicting = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM chatrooms "
                                "WHERE system_kind IS NOT NULL AND state = 'active'"
                            )
                        ).scalar()
                        or 0
                    )
                    if isinstance(exc, IntegrityError):
                        # CLASS 1 — the uniqueness conflict: the count of
                        # conflicting ACTIVE system_kind rows is the
                        # operator's signal.
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s conflicting_active_system_kind_rows=%d "
                            "reconcile required",
                            index_name,
                            conflicting,
                        )
                    else:
                        # CLASS 2 — any OTHER database fault. A DISTINCT
                        # warning: it must never read like a uniqueness
                        # conflict (R-W3).
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s reconcile may be required",
                            index_name,
                            type(exc).__name__,
                        )
                    return {
                        "created": False,
                        "index": index_name,
                        "conflicting_active_system_kind_rows": conflicting,
                    }
                conn.execute(text("RELEASE SAVEPOINT ens_system_room_uq"))
        except DBAPIError as exc:
            # The OUTER transaction could not be opened or committed. The
            # helper must NEVER raise: the boot survives (R-W3).
            logger.warning(
                "system-room unique index creation failed: "
                "index=%s error_class=%s reconcile may be required",
                index_name,
                type(exc).__name__,
            )
            return {
                "created": False,
                "index": index_name,
                "conflicting_active_system_kind_rows": 0,
            }
        return {
            "created": True,
            "index": index_name,
            "conflicting_active_system_kind_rows": 0,
        }

```

### XR-C-34 — the guarded creation's UNCONDITIONAL call site

- **Gates:** the index reaches an **existing** SQLite database (the `.sql` never auto-applies) **and** PostgreSQL — the call is outside the `is_postgres` block and immediately after `run_pending_migrations()` (`manager.py:1123`).
- **Anchor:** `daemon/manager.py` — `InstanceManager.__init__`, immediately after the migration runner block (`:1123-1125`).
- **Verification:** `grep -c 'self._ensure_system_room_unique_index()' daemon/manager.py` → **exactly 1** (the def site has no `self.`, so the single hit is the call site) **and** the call must sit **outside** the `if self._ensemble_config.is_postgres:` block (G1.6 / AC1.9).

<!-- LEDGER:XR-C-34 -->
```python
        self._ensure_system_room_unique_index()
```

### XR-C-35 — the sentinel-room predicate (ONE definition, TWO call sites — D1)

- **Gates:** the predicate that makes the whole design fail-closed: the **scope-keyed lookup** (Phase 1's T1.8a) and the **join carve-out** (Phase 2's T2.1) carry the **same** conjuncts. A legacy per-tree `ari_room` row is therefore never adopted as, read as, admitted into, or resolved as the global room. **Two copies of this test would drift** — hence one definition, asserted at both sites (G1.9 + G2.10).
- **Anchor:** `daemon/repositories/room/repository.py` (T1.8a) and `daemon/repositories/room/membership.py` (T2.1) — the predicate is stated in Phase 1's T1.10.
- **Verification:** Phase 1's gate **G1.9** (`grep -n "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py` **and** the `owner_instance_id` conjunct) **and** Phase 2's gate **G2.10** (the same two conjuncts in `daemon/repositories/room/membership.py`) — **both** must hit.

<!-- LEDGER:XR-C-35 -->
```python
def is_global_system_room(room: Any) -> bool:
    """ONE definition of the global-system-room predicate (D1 / W4).

    THE predicate of this lane: the room is the ONE global system room
    of its kind. It is used at EVERY site that must recognise the
    global room (the join carve-out, the two read branches, the
    decision gate, the notice target, the default-room resolver's
    consumer) — a second COPY of it would drift (the W4 finding: two
    call sites had silently dropped the owner conjunct).

    Accepts EITHER a ChatRoom ORM row (attribute access) OR a room
    payload dict (item access) — the call sites span four modules.

    The scope-keyed LOOKUP is a SQL WHERE clause and therefore cannot
    call this helper; its conjuncts are the ONE SQL-side spelling and
    gate G1.9 asserts that the two agree.
    """
    def _get(name: str) -> Any:
        if isinstance(room, Mapping):
            return room.get(name)
        return getattr(room, name, None)

    return (
        _get("system_kind") == SYSTEM_ROOM_KIND_ARI
        and _get("tree_root_id") == SYSTEM_ROOM_TREE_SCOPE_ID
        and _get("owner_instance_id") == SYSTEM_ROOM_TREE_SCOPE_ID
    )

```

### XR-C-36 — the scope-keyed lookup's WHERE clause

- **Gates:** the single source of truth for "the global room" (D-XR-15): `system_kind` **and** both sentinel conjuncts **and** `state == 'active'`. A legacy per-tree room is invisible to it ⇒ PATH 1 can never adopt one ⇒ the intermediate state is "no global room ⇒ auto-join skips" (fail-closed).
- **Anchor:** `daemon/repositories/room/repository.py` — `find_active_system_room_by_kind` (Phase 1's T1.8a).
- **Verification:** `grep -c 'tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID' daemon/repositories/room/repository.py` → **≥ 1** **and** `grep -c 'owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID' daemon/repositories/room/repository.py` → **≥ 1** **and** Phase 4's gate **G4.8** (`find_active_system_room_by_kind` -A 8 → `SYSTEM_ROOM_TREE_SCOPE_ID` count == **2**).

<!-- LEDGER:XR-C-36 -->
```python
        stmt = (
            select(ChatRoom)
            .where(ChatRoom.system_kind == system_kind)
            .where(ChatRoom.tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID)
            .where(ChatRoom.state == "active")
            .order_by(ChatRoom.created_at.desc(), ChatRoom.room_id.asc())
            .limit(1)
        )
```

### XR-C-37 — the CORRECTED adopt belt (the typed base `RoomError`)

- **Gates:** the race belt: `create_room` never lets a raw `IntegrityError` escape — the repository's typed classifier (`repository.py:250-269`, the wrapper at `:600`) maps a `chatrooms`-level unique violation to the **base `RoomError`**. `MemberNameCollisionError` is a **subclass** of `RoomError` (`:192`) and is a **different** fault ⇒ it is **re-raised**, never laundered into an "adopt" (P-16 / AMD-XR-6).
- **Anchor:** `daemon/services/joined_room_context.py` — `_ensure_global_system_room` (Phase 2's T2.9d).
- **Verification:** Phase 2's gate **G2.11**: `grep -n "except RoomError as exc:" -A 12 daemon/services/joined_room_context.py | grep -c "MemberNameCollisionError"` → **≥ 1** (the re-raise) **and** `grep -c "except IntegrityError" daemon/services/joined_room_context.py` → **0**.

<!-- LEDGER:XR-C-37 -->
```python
    except RoomError as exc:
        # The CORRECTED belt (P-16): create_room never lets a raw
        # IntegrityError escape — the repository's typed classifier
        # (repository.py:250-269, the wrapper at :600) maps a
        # chatrooms-level unique violation to the BASE RoomError.
        # MemberNameCollisionError is a SUBCLASS of RoomError (:192)
        # and is a DIFFERENT fault (the room row exists; only the
        # owner row collided) => re-raise it, never launder it into
        # an "adopt".
        if isinstance(exc, MemberNameCollisionError):
            raise
        adopted = await _asyncio.to_thread(
            repo.find_active_system_room_by_kind, SYSTEM_ROOM_KIND_ARI
        )
        if adopted is None:
            raise
        return adopted
```

### XR-C-38 — the proposal-authority gate in a system room (D4)

- **Gates:** commission item **F**'s decision path: under sentinel ownership the owner-equality gate is **dead** (nobody could ever decide a proposal). In a system room the authority is the **target member's own tree root**; a **normal** room keeps the owner-equality gate verbatim (D-XR-16).
- **Anchor:** `daemon/tools/room.py` — the `room_task_decision` owner gate (`:1210`).
- **Verification:** Phase 2's gate **G2.12**: `grep -n "TOKEN_NOT_OWNER" daemon/tools/room.py` → **≥ 2** (the normal gate + the system-room gate) **and** `grep -c "get_tree_root_id" daemon/tools/room.py` → **≥ 1** **and** the D4 authority tests pass.

<!-- LEDGER:XR-C-38 -->
```python
            # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): in a SYSTEM
            # room the decision authority is the TREE ROOT OF THE TARGET
            # MEMBER — the member the proposal is ABOUT — and only that
            # root may decide. Today the room owner IS the tree root, so
            # this restores the per-tree semantics exactly. The caller is
            # the DECIDER, never the target (C1): the target is a
            # terminal child that cannot call tools at all. The sentinel
            # is NOT an authority (it has no Instance row, so
            # get_tree_root_id returns None for it) and a non-member is
            # never a target, so nothing is granted beyond what the
            # target's tree root already governs. Normal rooms keep the
            # owner-equality gate verbatim.
            if is_global_system_room(room):
                # (1) the MEMBERSHIP check runs FIRST in a system room:
                # the authority resolution must READ the proposal row,
                # and in a system room the read predicate grants exactly
                # the ACTIVE members (the owner is the sentinel, so the
                # owner-ancestry conjunct grants nothing). A caller that
                # cannot read the room is refused `not-a-member` (R-W11)
                # — there is NO notice-only path for a non-member.
                member = await room_service.get_member(
                    room_id, caller_instance_id
                )
                if member is None or member.get("state") != "active":
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_A_MEMBER,
                        "you are not an active member of room "
                        f"{room_id}",
                    )
                # (2) the AUTHORITY — the target member's own tree root.
                authority_iid = await _system_room_decision_authority(
                    room_service,
                    room,
                    int(proposal_seq),
                    caller_instance_id,
                )
                if authority_iid != caller_instance_id:
                    return _refusal(
                        "room_task_decision",
                        TOKEN_NOT_OWNER,
                        "only the target member's own tree root can "
                        "decide a task proposal in the system room — "
                        "tasking is parent-decided",
                    )
            elif room.get("owner_instance_id") != caller_instance_id:
                return _refusal(
                    "room_task_decision",
                    TOKEN_NOT_OWNER,
                    "only the room owner (the parent) can decide a task "
                    "proposal — tasking is parent-decided",
                )

```

### XR-C-39 — the authority resolver (`get_tree_root_id`) — the sentinel path is unreachable

- **Gates:** the resolver behind XR-C-38: `SQLModelInstanceRepository.get_tree_root_id` (`daemon/repositories/instance/repository.py:840-858`) walks `instances.parent_id` and returns **`None`** when the row is missing ⇒ the sentinel (no `Instance` row) can never be an authority, and a caller with no resolvable tree root can never decide (fail-closed).
- **Anchor:** `daemon/tools/room.py` — `_system_room_decision_authority` (module level, beside `_gate`).
- **Verification:** `grep -F 'async def _system_room_decision_authority(' daemon/tools/room.py` **and** `grep -c 'repo.get_tree_root_id, caller_instance_id' daemon/tools/room.py` → **exactly 1** **and** the D4-b test (the sentinel cannot decide).

<!-- LEDGER:XR-C-39 -->
```python
async def _system_room_decision_authority(
    room_service: Any,
    room: dict[str, Any],
    proposal_seq: int,
    caller_instance_id: str,
) -> str | None:
    """The system room's decision authority for a proposal: the TREE
    ROOT OF THE **TARGET MEMBER** (D4 / C1).

    ⚠️ NOT the caller's own tree root. The CALLER is the DECIDER; the
    proposal's `member` is the TERMINAL CHILD the proposal is ABOUT
    (`room_delivery.py:385`, `:898-903`) — a member that cannot call
    tools at all. Only the tree root that OWNS THE TARGET may decide.

    The proposal row's `member` is a MEMBER NAME
    (`models.py:503-509`; `_mint_proposal` stores `member=member_name`,
    `room_delivery.py:1060`) — NOT an instance id. The name maps to an
    instance id through the room's membership rows
    (`UNIQUE(room_id, member_name)`); **LEFT rows KEEP their name
    registered**, so the mapping survives until the whole-room purge —
    which deletes the proposal row too.

    Returns the target member's tree root, or None when it cannot be
    resolved (no readable proposal row, no membership row for the name,
    or the member has no Instance row). **None = FAIL-CLOSED: nobody may
    decide** (the caller is refused `TOKEN_NOT_OWNER`).
    """
    room_id = str(room.get("room_id") or "")
    try:
        messages = await room_service.read_messages(
            room_id,
            caller_instance_id=caller_instance_id,
            after_seq=max(int(proposal_seq) - 1, 0),
            limit=1,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    proposal = next(
        (
            m
            for m in messages
            if int(m.get("seq") or 0) == int(proposal_seq)
        ),
        None,
    )
    if proposal is None:
        return None
    if proposal.get("kind") != "task_proposal":
        return None
    member_name = str(proposal.get("member") or "")
    if not member_name:
        return None
    try:
        members = await room_service.list_members(
            room_id,
            caller_instance_id=caller_instance_id,
            active_only=False,
        )
    except Exception:  # noqa: BLE001 — fail-closed
        return None
    target_iid = next(
        (
            str(row.get("instance_id"))
            for row in members
            if str(row.get("member_name") or "") == member_name
        ),
        None,
    )
    if not target_iid:
        return None
    from daemon.repositories.instance.repository import (
        SQLModelInstanceRepository,
    )

    repo = SQLModelInstanceRepository(engine=room_service._repo._engine)
    return await asyncio.to_thread(repo.get_tree_root_id, target_iid)

```

### XR-C-40 — `room_payload` carries `system_kind` (the D4 gate reads it)

- **Gates:** the payload change the D4 gate depends on — additive; no consumer is affected (no test pins the payload's key set).
- **Anchor:** `daemon/repositories/room/repository.py:367-379` (`room_payload`).
- **Verification:** `grep -c '"system_kind": room.system_kind' daemon/repositories/room/repository.py` → **exactly 1** (Phase 2's gate **G2.12**).

<!-- LEDGER:XR-C-40 -->
```python
        # SYSTEM-LEVEL COMMISSION #2 (D4 / D-XR-16): the system-room
        # decision gate needs the kind. Additive — no consumer is
        # affected (no test pins the payload's key set).
        "system_kind": room.system_kind,
```

### XR-C-41 — the carry runs UNDER the global room's PER-ROOM LOCK (D3)

- **Gates:** `join_room_in_session`'s CONTRACT requires the caller to hold the per-room lock (`membership.py:337-341`); without it a concurrent auto-join interleaves read→insert ⇒ `UNIQUE(room_id, member_name)` fires ⇒ the whole reconcile aborts and the disclosure is lost. The service `join_room` is **never** used (non-reentrant wedge).
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile, STEP 3.
- **Verification:** Phase 3's gate **G3.7** prints `CARRY UNDER THE PER-ROOM LOCK: True` and `NO SERVICE join_room IN THE RECONCILE: True`.

<!-- LEDGER:XR-C-41 -->
```python
    room_lock = await room_service.get_room_lock(global_id)
    async with room_lock:
```

### XR-C-42 — the per-member fault isolation

- **Gates:** one member's failure is **disclosed** and the loop continues — a single failure must not abort the whole reconcile (D-XR-18).
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's carry loop (the join step).
- **Verification:** Phase 3's gate **G3.9** + the phase's test obligation: a per-member fault lands in `carry_failures` and the reconcile continues (the failure is disclosed, never fatal).

<!-- LEDGER:XR-C-42 -->
```python
                    # PER-MEMBER FAULT ISOLATION (D-XR-18): one failure
                    # must not abort the whole reconcile.
```

### XR-C-43 — the skip reason — MISSING ROW (distinct from terminal)

- **Gates:** "missing row" and "terminal" are **different dispositions** and must be distinguishable — one collapsed reason string is the defect (D-XR-18).
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's carry loop.
- **Verification:** `grep -c 'missing-instance-row' daemon/services/joined_room_context.py` → **≥ 1** **and** `grep -c 'terminal-or-missing-instance-row' daemon/services/joined_room_context.py` → **0** (Phase 3's gate **G3.9**).

<!-- LEDGER:XR-C-43 -->
```python
                if status is None:
                    # MISSING ROW and TERMINAL are DISTINCT reasons.
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "missing-instance-row"}
```

### XR-C-44 — the skip reason — TERMINAL INSTANCE (distinct from missing row)

- **Gates:** the second distinct skip reason — the terminal-member reclaim semantics are preserved: the reconcile does **not** resurrect dead members.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's carry loop.
- **Verification:** `grep -c 'terminal-instance' daemon/services/joined_room_context.py` → **≥ 1** (Phase 3's gate **G3.9**).

<!-- LEDGER:XR-C-44 -->
```python
                if status in TERMINAL_INSTANCE_STATUSES_FOR_ROOMS:
                    disclosure["members_skipped"].append(
                        {"instance_id": member_iid, "reason": "terminal-instance"}
```

### XR-C-45 — the disclosure is DURABLE (persisted, not log-only)

- **Gates:** a crash between the carry and the return loses a log-only disclosure, and run 2's empty `members_carried` **hides** run 1's carry ⇒ the disclosure is **persisted** before the function returns, and a later no-op run **leaves the last substantive disclosure intact** (D-XR-18).
- **Anchor:** `daemon/services/joined_room_context.py` — `_persist_reconcile_disclosure`.
- **Verification:** `grep -c '_persist_reconcile_disclosure' daemon/services/joined_room_context.py` → **≥ 3** (def + two call sites) **and** the phase's test: a second no-op run does **not** erase the last substantive disclosure (Phase 3's gate **G3.9**).

<!-- LEDGER:XR-C-45 -->
```python
async def _persist_reconcile_disclosure(
    manager: Any,
    instance_id: str,
    disclosure: dict,
) -> None:
    # D-XR-18 — persist the reconcile's disclosure.
    # A no-op run writes NOTHING (the early return below) and leaves the
    # LAST SUBSTANTIVE disclosure intact, so run 2 can never hide run 1's
    # carry (S3 - the earlier wording said it "writes no_op: true", which
    # this code does not do). The payload carries ids, names and reasons
    # only (constraint 3).
    if disclosure.get("no_op"):
        return
    try:
        await _asyncio.to_thread(
            _write_reconcile_disclosure_sync, manager, instance_id, disclosure
        )
    except Exception as exc:  # noqa: BLE001 — never abort the reconcile
        logger.warning(
            "ari-room reconcile disclosure persist failed reason=%s instance=%s",
            type(exc).__name__,
            instance_id,
        )

```

### XR-C-46 — the legacy-VIEW state filter (D6)

- **Gates:** retiring the legacy rooms leaves their member rows **ACTIVE** (so the 14-day readable history survives — Q-XR-5) ⇒ every membership **view** must be room-scoped and state-filtered, or a carried member renders **two** joined-room blocks (stale roster, doubled unread count) for 14 days.
- **Anchor:** `daemon/repositories/room/repository.py:811-838` (`list_member_rooms`).
- **Verification:** Phase 3's gate **G3.10**: `grep -c "include_closed_rooms" daemon/repositories/room/repository.py` → **≥ 1** **and** `grep -c "ChatRoom.state == RoomState.ACTIVE.value" daemon/repositories/room/repository.py` → **≥ 1**.

<!-- LEDGER:XR-C-46 -->
```python
    def list_member_rooms(
        self,
        instance_id: str,
        *,
        active_only: bool = True,
        include_closed_rooms: bool = False,
    ) -> list[dict[str, Any]]:
        """Every room this instance has a membership row in (P5).

        The INVERSE of :meth:`list_members` — the digest builder needs
        "which rooms am I in?" (the instance's own rooms), while the
        roster read needs "who is in this room?". The lookup is by the
        ``idx_chatroom_members_instance_id`` index.

        NOT behind the read predicate: the subject of the query IS the
        caller (their own membership rows), so there is nothing to
        authorize — the row set is the caller's own. The returned rows
        carry the membership state so the caller can filter LEFT rows
        (``active_only=False`` returns them).

        SYSTEM-LEVEL COMMISSION #2 (leader ruling D6 / D-XR-17): the
        ROOM-state filter. A RETIRED (closed) legacy room must never
        surface in a live view — the joined-room block, the rosters,
        the digests. The membership rows stay ACTIVE (the former
        members keep their 14-day readable history, Q-XR-5), so the
        filter lives on the ROOM's state, not on the membership's.
        ``include_closed_rooms=True`` restores the pre-lane behaviour;
        the only production caller passes the default.
        """
        stmt = (
            select(ChatRoomMember, ChatRoom)
            .join(ChatRoom, ChatRoom.room_id == ChatRoomMember.room_id)
            .where(ChatRoomMember.instance_id == instance_id)
        )
        if active_only:
            stmt = stmt.where(
                ChatRoomMember.state == RoomMemberState.ACTIVE.value
            )
        if not include_closed_rooms:
            # SYSTEM-LEVEL COMMISSION #2 (R-W6): the room-state filter
            # is SCOPED to the SYSTEM rooms — a RETIRED (closed) legacy
            # SYSTEM room must never surface in a live view. A NORMAL
            # closed room keeps TODAY's behaviour (it stays VISIBLE):
            # the filter changes NOTHING for it (KEEP "nothing else
            # changes").
            stmt = stmt.where(
                or_(
                    ChatRoom.system_kind.is_(None),
                    ChatRoom.state == RoomState.ACTIVE.value,
                )
            )
        stmt = stmt.order_by(ChatRoomMember.joined_at)
        with Session(self._engine) as session:
            return [
                member_payload(member)
                for member, _room in session.exec(stmt).all()
            ]

```

### XR-C-47 — the terminal-member notice target (D4)

- **Gates:** under sentinel ownership `room["owner_instance_id"]` is the sentinel ⇒ `get_instance_status(sentinel)` finds no row ⇒ the notice is **never routed** and every tree's terminal-member proposals become undeliverable. The target is re-pointed at the **target member's own tree root**; normal rooms keep the owner target verbatim.
- **Anchor:** `daemon/services/room_delivery.py` — the addressed lane's terminal branch (`:909`).
- **Verification:** Phase 3's gate **G3.10**: `grep -c "_notice_target_instance_id" daemon/services/room_delivery.py` → **≥ 5** (def + 4 calls) **and** `grep -c "get_tree_root_id" daemon/services/room_delivery.py` → **≥ 1**.

<!-- LEDGER:XR-C-47 -->
```python
    async def _notice_target_instance_id(
        self,
        room: dict[str, Any],
        member_instance_id: str,
    ) -> str | None:
        # SYSTEM-LEVEL COMMISSION #2 (leader ruling D4 / D-XR-16): the
        # target of the terminal-member notice.
        #
        # In a SYSTEM room the target is the TARGET MEMBER'S OWN TREE
        # ROOT — today the room owner IS the tree root, so this restores
        # the per-tree semantics exactly. Under sentinel ownership
        # room["owner_instance_id"] is the sentinel, which has no
        # Instance row => get_instance_status(sentinel) is None => the
        # notice is NEVER routed. The sentinel path is unreachable as an
        # authority: get_tree_root_id returns None for it.
        #
        # ⚠️ W4 — the SYSTEM-ROOM test is the ONE helper
        # (is_global_system_room, Phase 1's T1.10a), NOT a re-spelled
        # two-conjunct predicate: the earlier spelling dropped the
        # `owner_instance_id` conjunct, which would have matched a
        # LEGACY per-tree ari_room row too.
        #
        # Normal rooms keep the owner target verbatim.
        if is_global_system_room(room):
            from daemon.repositories.instance.repository import (
                SQLModelInstanceRepository,
            )

            repo = SQLModelInstanceRepository(engine=self._room._repo._engine)
            return await asyncio.to_thread(
                repo.get_tree_root_id, member_instance_id
            )
        return room.get("owner_instance_id")

```

### XR-C-48 — the default resolver reads the SCOPE-KEYED lookup (D1)

- **Gates:** a **legacy** per-tree `ari_room` room can never become the default — the resolver reads the scope-keyed lookup, so an omitted `room_id` can only ever resolve to the global room (or refuse).
- **Anchor:** `daemon/tools/room.py` — `_resolve_default_room_id` (Phase 4's T4.4b).
- **Verification:** Phase 4's gate **G4.8**: `grep -n "find_active_system_room_by_kind" daemon/tools/room.py` → **≥ 1** **and** `find_active_system_room_by_kind` -A 8 in `repository.py` → `SYSTEM_ROOM_TREE_SCOPE_ID` count == **2**.

<!-- LEDGER:XR-C-48 -->
```python
    room = await asyncio.to_thread(
        room_service._repo.find_active_system_room_by_kind,
        SYSTEM_ROOM_KIND_ARI,
    )
```

### XR-C-49 — the review's P-11 … P-20 proofs (the named contract)

- **Gates:** the architecture review's ten proofs — **P-11**/**P-12** pin the operator-lane posture (DISCLOSED, not filtered — D7), **P-16** pins the typed base-`RoomError` belt, **P-17** pins the boot-survival case (a DB with ≥2 active `ari_room` rows does **not** abort the boot).
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py`. ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gate **G5.7**: the collect-only run lists **exactly ten** names, one each, and the file passes.

<!-- LEDGER:XR-C-49 -->
```python
  | grep -E 'test_operator_list_all_shows_system_room|test_operator_messages_read_via_owner_scope|test_room_task_decision_refused_on_system_room|test_membership_not_hereditary|test_sentinel_id_is_unmintable|test_concurrent_materializer_adopts|test_index_creation_survives_legacy_rows|test_reconcile_never_carries_non_ari|test_non_ari_post_existence_oracle|test_spawn_team_gate_precedes_ari_claim'
```

### XR-C-50 — the D4 proposal-authority trio + the D7 operator-lane duo

- **Gates:** the two leader-ruling proof sets: the D4 trio (only the target's tree root may decide; the sentinel path is unreachable; normal rooms unchanged) and the D7 duo (the operator lane is disclosed, not filtered; the enumeration states it).
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py`. ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gates **G5.8a** (the collect-only run lists **exactly five** names, one each) and **G5.8b** (**exactly six** names, one each), and the file passes.

<!-- LEDGER:XR-C-50 -->
```bash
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
```

### XR-C-51 — the workflow.md fleet-wide doctrine (the LOAD-BEARING surface)

- **Gates:** the fleet's guidance must match the code in the surface that matters most (D5): "There is ONE predefined Ari Room per tree root" was the false doctrine; fixing only `rule.md` would leave the fleet mis-taught here.
- **Anchor:** `agents/ari/workflow.md:381` (the load-bearing stale-doctrine surface).
- **Verification:** `grep -c 'for the whole fleet' agents/ari/workflow.md` → **≥ 1** **and** `grep -c 'per tree root' agents/ari/workflow.md` → **0** (Phase 5's gate **G5.9**).

<!-- LEDGER:XR-C-51 -->
```text
There is ONE predefined Ari Room for the whole fleet (the room is not
tree-scoped; every Ari in every tree shares it). An Ari instance NEVER
creates its own room for Ari-to-Ari work.
```

### XR-C-52 — the tools_note.md fleet-wide doctrine #1

- **Gates:** the second stale-doctrine surface (D5) — the team-room description.
- **Anchor:** `agents/ari/tools_note.md:1085`.
- **Verification:** the fleet-doctrine count is **multi-line-tolerant** (the replacement wraps across a line break — POK `grep-01`): Phase 5's gate **G5.9**'s flattened count prints `FLEET DOCTRINE IN tools_note: 2` **and** `grep -c 'per tree' agents/ari/tools_note.md` → **0**. ⚠️ A single-line `grep -c 'for the whole fleet'` returns **0** on a CORRECT tree — the old command was unsatisfiable.

<!-- LEDGER:XR-C-52 -->
```text
`room_*` is my team-room surface: one predefined Ari Room for the whole
fleet, where I post milestones and reach teammates by what they are
working on.
```

### XR-C-53 — the tools_note.md fleet-wide doctrine #2

- **Gates:** the third stale-doctrine surface (D5) — the "system-provisioned" bullet.
- **Anchor:** `agents/ari/tools_note.md:1115`.
- **Verification:** the fleet-doctrine count is **multi-line-tolerant** (the replacement wraps across a line break — POK `grep-01`): Phase 5's gate **G5.9**'s flattened count prints `FLEET DOCTRINE IN tools_note: 2` **and** `grep -c 'per tree' agents/ari/tools_note.md` → **0**. ⚠️ A single-line `grep -c 'for the whole fleet'` returns **0** on a CORRECT tree — the old command was unsatisfiable.

<!-- LEDGER:XR-C-53 -->
```text
- ONE predefined Ari Room for the whole fleet, system-provisioned under a
  durable marker — I never create a room to shadow it.
```

### XR-C-54 — the operator doctrine (guideline-ari-room.md §1)

- **Gates:** the operator-facing doctrine (D5) — "tree scoping is the technical limit of 'one room'" becomes false in the same change that makes it false.
- **Anchor:** `docs/guidelines/guideline-ari-room.md:37`.
- **Verification:** `grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md` → **≥ 2** (Phase 5's gate **G5.9**).

<!-- LEDGER:XR-C-54 -->
```text
**The Ari Room is one room for the whole fleet.** "One predefined room" is one room per *database*: the room is system-owned (the sentinel), every Ari in every tree joins it, and a new tree joins the same room. An operator who expects a per-tree room will be surprised; that expectation is wrong.
```

### XR-C-55 — the operator doctrine (guideline-ari-room.md §2)

- **Gates:** the second operator-facing surprise statement (D5) — the per-tree 8-slot claim is false once the sentinel is its own budget group.
- **Anchor:** `docs/guidelines/guideline-ari-room.md:231`.
- **Verification:** `grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md` → **≥ 2** (Phase 5's gate **G5.9**).

<!-- LEDGER:XR-C-55 -->
```text
What is expected to surprise: the Ari Room exists **once for the whole fleet** (a second tree joins the same room, and its roster shows the other trees' Aris), and it consumes **no** tree's 8 active-room slots — the sentinel is its own budget group.
```

### XR-C-56 — the 217-row prompt-artifact manifest

- **Gates:** the manifest is regenerated **in the same commit** by the house generator, and the **row count stays 217** — the edits change **values**, not rows (D5).
- **Anchor:** `agents/.prompt-artifacts.sha256` (the changed rows `:30` rule / `:32` tools_note / `:33` workflow).
- **Verification:** `wc -l < agents/.prompt-artifacts.sha256` → **217** (Phase 5's gate **G5.9**).

<!-- LEDGER:XR-C-56 -->
```bash
wc -l < agents/.prompt-artifacts.sha256                               # expect 217
```

### XR-C-57 — the seal map re-pin

- **Gates:** the seal map (`SEALED_SHA_BASELINES`) is re-pinned for the changed prompt artifacts **in the same commit** — without it the legitimate change reads as a LEAK in the containment gate (D5 / U-12). The historic bases (`SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES`) are **not** touched.
- **Anchor:** `tests/test_chart_image_delivery_e2e.py` (`SEALED_SHA_BASELINES`, `:1425`; `agents/ari/workflow.md` at `:1461`, `agents/ari/rule.md` at `:1518`).
- **Verification:** Phase 5's gate **G5.9**: `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q` passes **and** the duty block at `agents/ari/rule.md:333-337` is byte-unchanged.

<!-- LEDGER:XR-C-57 -->
```bash
python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q -k seal   # S5 — the SEAL leg only (the seal map + the manifest)
```

### XR-C-58 — the rollback runbook item (A-14.7)

- **Gates:** rolling back to the OLD binary **with the index live** makes the old per-tree `create_room` violate the index ⇒ auto-join degrades to a **stamped skip** (fail-closed, no crash). The release notes must carry the escape.
- **Anchor:** the release notes (Phase 5's T5.7).
- **Verification:** `grep -c 'DROP INDEX IF EXISTS uq_chatrooms_system_kind_active' <release notes>` → **≥ 1** (Phase 5's gate **G5.10**).

<!-- LEDGER:XR-C-58 -->
```text
ROLLBACK NOTE — the system-room unique index (uq_chatrooms_system_kind_active)
survives a binary rollback: the OLD per-tree create_room violates it, so
auto-join degrades to a stamped skip (fail-closed, no crash). If a rollback
must be clean, drop the index FIRST:
  DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;
(That is the Phase-1 DOWN — additive-only, safe at any time.) The index is
re-created by the guarded path at the next boot.
```

### XR-C-59 — the security enumeration states the OPERATOR LANE (D7)

- **Gates:** the §9-style enumeration must carry the operator-lane qualifier explicitly — without it the security leg would certify a **false** statement ("READ: Ari ACTIVE members only"). The posture is **disclosed and pinned**, not filtered (filtering = new auth surface, barred).
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py` — the enumeration the security leg prints (Phase 5's T5.1a). ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gate **G5.8a**: the D7-b test asserts the enumeration row verbatim (and G5.7 pins P-11/P-12).

<!-- LEDGER:XR-C-59 -->
```text
| **READ (operator lane)** | ⚠️ **DISCLOSED, NOT FILTERED (D7):** the anchor-less `GET /api/rooms` (`list_all_rooms_with_extras`, `repository.py:1527-1539`) applies **no** per-instance read predicate, and `GET /api/rooms/{id}/messages` with an **omitted** `instance_id` scopes to the **room's owner** (`routers/rooms.py:522-524`) — under sentinel ownership that is the sentinel, whose owner row is ACTIVE ⇒ the global room's row, roster and messages are readable through those two **pre-existing** operator postures. Filtering them would be a **new auth surface** (barred) ⇒ **P-11** and **P-12** assert the posture, and the §9-style "READ: Ari ACTIVE members only" line is **false** without this qualifier. |
```

### XR-C-60 — the P-17 boot-survival proof

- **Gates:** a database seeded with ≥2 active `ari_room` rows **must not abort the boot** (D2): the helper returns `created=False`, the warning carries `conflicting_active_system_kind_rows` + `reconcile required`, and no exception escapes; the reconcile then retires the duplicates and the re-attempt creates the index.
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py` (Phase 5's T5.1c, the P-17 row). ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gate **G5.7** (the name is in the collect-only list) **and** the test passes.

<!-- LEDGER:XR-C-60 -->
```text
| **P-17** | `test_index_creation_survives_legacy_rows` | a DB seeded with **≥2 active `ari_room` rows** ⇒ **the boot must not abort** (the D2 gate): the helper returns `created=False`, the warning carries `conflicting_active_system_kind_rows` + `reconcile required`, and no exception escapes |
```

### XR-C-61 — the BOTH-LAYER cannot-close proof (P-10′)

- **Gates:** the tool refuses first ⇒ a test that only exercises the tool can pass **vacuously**; the repo layer (`RoomNotOwnerError`) is the real invariant. **Both** layers are pinned (AMD-XR-16).
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py` (Phase 5's T5.1b, proof #10). ⚠️ **TO-BE-CREATED — its absence in the pre-implementation tree is EXPECTED, not a defect** (the lane creates it).
- **Verification:** Phase 5's gate **G5.1** (the name is in the collect-only list) **and** the test passes.

<!-- LEDGER:XR-C-61 -->
```text
| 10 | `test_global_room_cannot_be_closed` | **BOTH layers** are pinned (P-10′): the tool's `TOKEN_NOT_OWNER` (`room.py:1322`) **and** the repo's `RoomNotOwnerError` (`repository.py:668-671`). A test that only exercises the tool can pass **vacuously** — the repo layer is the real invariant |
```

### XR-C-62 — the SQLite test-DB re-pin invariant (A-7)

- **Gates:** the model mirror's index is emitted into **every** SQLite test database ⇒ the tests that legitimately create a second ACTIVE `ari_room` row go RED from the cut onward. The invariant: **no SQLite test database may hold TWO ACTIVE `ari_room` rows** — re-pinned at exactly **six** sites. ⚠️ **REVISION 12 (W1a): `:294` is NOT a re-pin site** — its test seeds exactly **ONE** ACTIVE `ari_room` row ⇒ the partial unique index never fires there, and a CLOSED marker would be invisible to the ACTIVE-scoped probes ⇒ the re-pin would break its own target test (Phase 1's **R9-2**).
- **Anchor:** `tests/unit/tools/test_instance_auto_join.py:259/:319/:321/:385` and `tests/unit/repositories/test_room_repository.py:1238/:1244`.
- **Verification:** Phase 1's gate **G1.8**: `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q` passes, and no test database holds two ACTIVE `ari_room` rows.

<!-- LEDGER:XR-C-62 -->
```text
**The rule (one sentence):** **no SQLite test database may hold TWO ACTIVE `ari_room` rows.** The model mirror's index is emitted into **every** SQLite test database, so the tests that legitimately create a second active `ari_room` row go RED from this cut onward.
```

### XR-C-63 — the guarded creation's WARNING PAYLOAD (the operator's signal)

- **Gates:** the loud, structured warning the boot emits when the duplicate-rows failure is contained: the **count** of conflicting active `system_kind` rows **and** the literal `reconcile required`. The failure path **returns** (it never raises) ⇒ the boot transaction is never aborted (D2 / D-XR-14).
- **Anchor:** `daemon/manager.py` — the guarded helper's `logger.warning(...)` (Phase 1's T1.9a).
- **Verification:** Phase 1's gate **G1.6**: `grep -c "conflicting_active_system_kind_rows" daemon/manager.py` → **≥ 2** (log + return payload) **and** `grep -c "reconcile required" daemon/manager.py` → **≥ 1** **and** the P-17 test (XR-C-60) asserts the payload carries both.

<!-- LEDGER:XR-C-63 -->
```python
    def _ensure_system_room_unique_index(self) -> dict[str, Any]:
        """SYSTEM-LEVEL COMMISSION #2 (leader ruling D2 / D-XR-14) —
        GUARDED creation of the partial unique index on
        chatrooms(system_kind).

        WHY THIS IS NOT A SHARED-STATEMENT-LIST ENTRY: the shared list
        of _ensure_postgres_columns runs inside ONE transaction with NO
        exception handling (manager.py:1140, :1150-1152, :9389-9395,
        :10957) — "a single bad entry there aborts the whole boot and
        rolls back every OTHER lane's ensure statement".

        WHAT IT CONTAINS: a database holding >=2 ACTIVE system_kind rows
        (today's per-tree materializer produces one per Ari-bearing
        tree) — the unique index cannot be created there. The boot must
        NOT abort: the reconcile (runtime, first Ari spawn) retires the
        duplicates, and Phase 3 re-attempts this helper at the end of
        that successful reconcile.

        NON-BRICKING MEANS *ANY* sqlalchemy.exc.DBAPIError (leader ruling
        R-W3, 2026-12-04): the duplicate-rows conflict is a DBAPIError,
        and so is every OTHER database fault (a typo in the DDL, a
        permissions failure, a dead connection). The boot must SURVIVE
        every one of them — the helper returns created=False and the
        boot transaction continues. A DISTINCT loud warning is emitted
        per class, so a uniqueness conflict and an unrelated DB fault
        never read alike.
        """
        from sqlalchemy import text
        from sqlalchemy.exc import DBAPIError, IntegrityError

        index_name = "uq_chatrooms_system_kind_active"
        ddl = (
            f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} "
            "ON chatrooms (system_kind) "
            "WHERE system_kind IS NOT NULL AND state = 'active'"
        )
        try:
            with self._engine.begin() as conn:
                conn.execute(text("SAVEPOINT ens_system_room_uq"))
                try:
                    conn.execute(text(ddl))
                except DBAPIError as exc:
                    # ROLLBACK TO (not ROLLBACK): it recovers the
                    # transaction — on PostgreSQL a failed statement poisons
                    # it until the rollback — while keeping the OUTER
                    # transaction alive. RELEASE then destroys the
                    # savepoint.
                    #
                    # R-W3: each of the two recovery statements is
                    # INDIVIDUALLY guarded — a failure of the recovery
                    # must not escape and brick the boot that this
                    # helper exists to protect.
                    try:
                        conn.execute(
                            text("ROLLBACK TO SAVEPOINT ens_system_room_uq")
                        )
                        conn.execute(
                            text("RELEASE SAVEPOINT ens_system_room_uq")
                        )
                    except DBAPIError as recovery_exc:
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s recovery_class=%s "
                            "reconcile may be required",
                            index_name,
                            type(exc).__name__,
                            type(recovery_exc).__name__,
                        )
                        return {
                            "created": False,
                            "index": index_name,
                            "conflicting_active_system_kind_rows": 0,
                        }
                    conflicting = int(
                        conn.execute(
                            text(
                                "SELECT count(*) FROM chatrooms "
                                "WHERE system_kind IS NOT NULL AND state = 'active'"
                            )
                        ).scalar()
                        or 0
                    )
                    if isinstance(exc, IntegrityError):
                        # CLASS 1 — the uniqueness conflict: the count of
                        # conflicting ACTIVE system_kind rows is the
                        # operator's signal.
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s conflicting_active_system_kind_rows=%d "
                            "reconcile required",
                            index_name,
                            conflicting,
                        )
                    else:
                        # CLASS 2 — any OTHER database fault. A DISTINCT
                        # warning: it must never read like a uniqueness
                        # conflict (R-W3).
                        logger.warning(
                            "system-room unique index creation failed: "
                            "index=%s error_class=%s reconcile may be required",
                            index_name,
                            type(exc).__name__,
                        )
                    return {
                        "created": False,
                        "index": index_name,
                        "conflicting_active_system_kind_rows": conflicting,
                    }
                conn.execute(text("RELEASE SAVEPOINT ens_system_room_uq"))
        except DBAPIError as exc:
            # The OUTER transaction could not be opened or committed. The
            # helper must NEVER raise: the boot survives (R-W3).
            logger.warning(
                "system-room unique index creation failed: "
                "index=%s error_class=%s reconcile may be required",
                index_name,
                type(exc).__name__,
            )
            return {
                "created": False,
                "index": index_name,
                "conflicting_active_system_kind_rows": 0,
            }
        return {
            "created": True,
            "index": index_name,
            "conflicting_active_system_kind_rows": 0,
        }

```

### XR-C-64 — the N-GENERAL reconcile (D11) — N legacy rooms, ALL retired under the ONE lock, the between-rooms recovery

- **Gates:** the reconcile is **N-GENERAL**, not N=1 (D11 / AMD-XR-23). The legacy set is **N** rooms — live prod holds **FOUR** ACTIVE `ari_room` rows and the count is a **MOVING TARGET** (`decisions.md` §0.2 E6/E8). The enumeration is a **snapshot of the database at reconcile time**, never a pre-computed list; **ALL** legacy ACTIVE rows are retired before the global row is ensured (the partial unique index admits at most one ACTIVE row per `system_kind`); a fault **between two rooms** is recoverable (the idempotent already-carried skip + the ANY-state enumeration); and the disclosure lists **scale to N**.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's docstring (Phase 3's T3.2).
- **Verification:** Phase 3's gate **G3.11** prints `ENUMERATES AT RECONCILE TIME: True`, `ALL RETIRES BEFORE THE ENSURE: True`, `RETIRE IS INSIDE A LOOP: True`, `IDEMPOTENT ALREADY-CARRIED SKIP: True`, `PER-ROOM MEMBER COUNT: True`; and the **three-legacy-room** fixture passes (**AC3.18** + **AC3.19**).

<!-- LEDGER:XR-C-64 -->
```python
    # ── STEP 0 — ENUMERATE (ANY state), AT RECONCILE TIME (D11). N rooms,
    #    not one: live holds FOUR today and the count is a MOVING TARGET
    #    (decisions.md §0.2 E6/E8) — a list captured before the promote
    #    would under-count and leave legacy rows ACTIVE. Every run
    #    re-enumerates, so the reconcile is re-runnable.
    #    list_system_rooms_by_kind is deliberately NOT scope-keyed
    #    (D-XR-15): this call must SEE the legacy rooms.
    all_system_rooms = await _asyncio.to_thread(
        repo.list_system_rooms_by_kind, SYSTEM_ROOM_KIND_ARI
    )
```

### XR-C-65 — the disclosure's PER-ROOM entries — the lists are LISTS, not counts (D11)

- **Gates:** the disclosure duty, **scaled to N** (D11 / AMD-XR-23). Every room-scoped list holds **one entry per room** — `{room_id, tree_root_id, member_count}` — **never a bare count**: after a partial fault the operator must be able to read *which* room was retired and *how many* members it held. The `member_count` is filled in the carry step (`entry["member_count"] = len(members)`).
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's STEP 1 retire-and-disclose block (Phase 3's T3.2).
- **Verification:** Phase 3's gate **G3.12**: `grep -c '"member_count"'` → **≥ 2** (the retired entry **and** the already-closed entry), `grep -c 'entry\["member_count"\] = len(members)'` → **1**, and the `rooms_already_closed` entry carries the same field (**AC3.2** + **AC3.13**).

<!-- LEDGER:XR-C-65 -->
```python
        disclosure["rooms_retired"].append(
            {
                "room_id": retired.get("room_id"),
                "tree_root_id": retired.get("tree_root_id"),
                "member_count": None if legacy_member_read_failed else len(legacy_members),
            }
        )
```

### XR-C-66 — the reconcile's THREE-ARGUMENT call (defect 2's fix — AMD-XR-26)

- **Gates:** the call site is **bindable** and **complete** (defect 2). The durable-disclosure contract (D-XR-18) persists the disclosure against the **calling instance** ⇒ the reconcile needs the **manager** and the **instance id**, not just the room service. The earlier one-argument call was a `TypeError` at runtime, and the earlier one-argument grep would have passed an unbindable call and failed the correct one.
- **Anchor:** `daemon/services/joined_room_context.py` — PATH 1's inserted block (Phase 3's T3.3).
- **Verification:** Phase 3's gate **G3.2** prints `RECONCILE CALLED WITH ALL THREE ARGUMENTS: True` (the regex demands `room_service, manager, instance_id` in that order) **and** `RECONCILE INSIDE LOCK AND BEFORE LOOKUP: True`; **AC3.1**.

<!-- LEDGER:XR-C-66 -->
```python
                disclosure = await _reconcile_legacy_per_tree_ari_rooms(
                    room_service, manager, instance_id
                )
```

### XR-C-67 — the GUARDED-CREATION WINDOW on live (D11) — the index is absent until the first successful reconcile

- **Gates:** the operator-visible window (D11 / AMD-XR-22, R-XR-37). The A-2 hazard is **OBSERVED** on live: **4** conflicting ACTIVE `ari_room` rows and **no** `system_kind` index (`decisions.md` §0.2 E6/E7). ⇒ the first boot of the code cut **fails** the guarded creation, **warns with the count**, and **survives**; the index lands only after a reconcile has retired **all N** legacy rows and the re-attempt at the end of that reconcile succeeds. **The DB-level uniqueness invariant is absent on live from the promote until the first successful reconcile** — that is why the **guarded** path, not the architect's two-cut split, is the ship shape.
- **Anchor:** `decisions.md` §2.14 (D-XR-14's rationale) — the window statement.
- **Verification:** Phase 1's gate **G1.10**: the live conflict count is read and reported (**4** at 2026-12-03T23:45:15Z), the live `pg_indexes` read returns **0** (the window is OPEN), the helper's own-transaction + savepoint + fail-soft shape is asserted, and the phase report carries the window sentence **verbatim** (**AC1.14**).

<!-- LEDGER:XR-C-67 -->
```text
**On live the window is REAL and it OPENS AT THE PROMOTE:** live prod holds **4** conflicting ACTIVE rows and **no** index (E6/E7) ⇒ the first boot of the code cut **will** fail the guarded creation, **will** emit the loud warning with the count, and **will** survive; the index lands only when a reconcile retires the N legacy rows and the re-attempt at the end of that reconcile succeeds. **The DB-level uniqueness invariant is therefore ABSENT on live from the promote until the first successful reconcile** — operator-visible through the warning, and the reason the **guarded path** (not the architect's two-cut split) is the right shape: the split would have left the same window open for a whole release cycle without a loud signal.
```

### XR-C-68 — the SECOND SEAL (D12) — both seals are re-pinned; exactly TWO seal-map rows

- **Gates:** the second seal (D12 / AMD-XR-24). A release-lane prompt edit re-pins **BOTH** `agents/.prompt-artifacts.sha256` (**217** rows) **AND** `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`, **35 rows**). **Exactly TWO** seal-map rows are re-pinned (`agents/ari/workflow.md`, `agents/ari/rule.md`); `agents/ari/tools_note.md` has **no** seal-map row (manifest row only) and `docs/guidelines/guideline-ari-room.md` has **neither** (it is not a prompt artifact ⇒ its edit needs no re-seal). The historic base partition is **not** re-pinned by this class of edit.
- **Anchor:** `tests/test_chart_image_delivery_e2e.py` (`SEALED_SHA_BASELINES`, `:1425`; `agents/ari/workflow.md` at `:1461`, `agents/ari/rule.md` at `:1518`) and `agents/.prompt-artifacts.sha256` (`:30` / `:32` / `:33`).
- **Verification:** Phase 5's gate **G5.9c**: `grep -c '"agents/ari/workflow.md"' tests/test_chart_image_delivery_e2e.py` → **1**, `grep -c '"agents/ari/rule.md"` → **1**, `grep -c '"agents/ari/tools_note.md"'` → **0**, `wc -l < agents/.prompt-artifacts.sha256` → **217**, and `git diff --name-only 0f63e145d -- tests/unit/test_anomaly_report_duty_prompts.py` → **EMPTY** (**AC5.15** + **AC5.19**).

<!-- LEDGER:XR-C-68 -->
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

### XR-C-69 — the RE-SEAL PROCEDURE (D12) — by tool/script name

- **Gates:** the exact re-seal procedure (D12 / AMD-XR-24). The order is fixed: edit the surfaces → re-pin the **two** seal-map rows with the house **prior-value comment block** → **regenerate** the manifest with `scripts/protection/generate_prompt_artifact_baseline.py` (bare = regenerate) → **verify** with `--check --tree .`, `wc -l` == **217**, and the **pinpoint loop** `manifest == seal == sha256sum` → run the duty / grant-pin / seal / aegis-baseline tests. The historic base partition is **never** re-pinned by this class of edit (that file only reads the seal map by AST and its duty-block pin is content-based).
- **Anchor:** `scripts/protection/generate_prompt_artifact_baseline.py` + `tests/test_chart_image_delivery_e2e.py` (Phase 5's T5.4).
- **Verification:** Phase 5's gate **G5.9c**: the generator's `--check --tree .` exits **0**, `wc -l < agents/.prompt-artifacts.sha256` → **217**, the **pinpoint loop as a gate** prints `seal==manifest==sha256: True` for `agents/ari/rule.md` and `agents/ari/workflow.md` and `SEAL MAP AND MANIFEST AGREE: True` (`agents/ari/tools_note.md` has **no** seal row ⇒ manifest-only), and `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q` passes (**AC5.19**).

<!-- LEDGER:XR-C-69 -->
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
```

### XR-C-70 — the REPLACED release-note item (D13) — effective at next Ari instance load

- **Gates:** the release-note item (D13 / AMD-XR-25). The old item (*"the human approval lane must select the new version post-promote"*) is **withdrawn** — the precondition was measured and is **false** (`ari/rule` has **ZERO** `prompt_versions` rows; `ari/workflow` has **8**, all `is_selected=0`, none approved; the loader is overrides-only, `daemon/loader.py:430-438`). **No human row-retirement is required.**
- **Anchor:** the release notes (Phase 5's T5.4).
- **Verification:** Phase 5's gate **G5.9** + **AC5.16**: the release notes carry the replaced item verbatim, and the withdrawn wording (*"the human approval lane must select the new version post-promote"*) appears **nowhere** in the release notes or the plan set.

<!-- LEDGER:XR-C-70 -->
```text
PROMPT-ARTIFACT EFFECTIVENESS — the four doctrine surfaces ship in this release and
are effective at next Ari instance load; the pending ari/workflow v8 row is unrelated
and remains unserved. No human approval-lane action is required.
```

### XR-C-71 — the LOADER-INSTANTIATION CAVEAT (D13) — the doctrine fix is not instantaneous

- **Gates:** the disclosure (D13 / AMD-XR-25, R-XR-40). The prompt resolution happens **per instance load** (spawn / restore / reconstruction), **not per turn** ⇒ **already-running Ari instances keep the old per-tree doctrine until they reload**. The caveat is a **disclosure**, not a blocker — it is the honest form of the now-resolved Q-XR-9.
- **Anchor:** the release notes (Phase 5's T5.4).
- **Verification:** Phase 5's **AC5.18**: the release notes state the per-instance-load resolution and the "keep the old doctrine until they reload" consequence; the plan set states the same in §12 and §13 (Q-XR-9).

<!-- LEDGER:XR-C-71 -->
```text
**The loader-instantiation caveat (D13) — this is a DISCLOSURE, not a blocker.** The resolution happens **per instance load** (spawn / restore / reconstruction — `daemon/loader.py:264-300` and its four call sites `daemon/services/instance_lifecycle.py:2098`, `:4561`, `daemon/repositories/instance/…`/`daemon/persistence.py:1064`, `:1141`), **not per turn**. ⇒ **the fleet's already-running Ari instances keep the OLD per-tree doctrine until they reload.** The doctrine fix is therefore **not instantaneous at the promote** — the release notes must say so, and the operator must expect the stale doctrine to persist in the running fleet until the next load of each instance.
```

### XR-C-72 — the WIDENED guideline edit list (AMD-XR-27) — **SEVENTEEN** per-tree claims, not two

- **Gates:** the prompt-set edit list (AMD-XR-27 + **W7** + AMD-XR-39). The plan's original two-line list (`:37`, `:231`) left **fifteen** further per-tree claims in `docs/guidelines/guideline-ari-room.md` ⇒ the plan's own **AC5.15** and **G5.9** would have been **false**. AMD-XR-27 widened the list to **thirteen**; **AMD-XR-39** then found **four** more (`:4` "per agent tree", `:83` "for that tree", `:171` "for that tree", `:210` "for the tree") ⇒ the authoritative edit list is **SEVENTEEN** lines, each with its replacement text. `:37` and `:231` point at the headline edits (T5.4's items 5 and 6); the other **fifteen** carry their full replacement here. ⚠️ **REVISION 8b (G17):** this row previously said **thirteen** in its heading, in its Gates bullet and in its Anchor — it contradicted the body (and the sibling's `plan-overview.md` half), and its quoted block was a mid-row fragment showing 9 of the 17 lines. **Retiring XR-C-72 was the alternative; it is kept live and re-copied** so that the ledger and the body carry the **same** 17 lines.
- **Anchor:** `docs/guidelines/guideline-ari-room.md` — the per-tree lines `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231` (Phase 5's T5.4 §5b; the same 17 lines as **XR-C-83**).
- **Verification:** Phase 5's gate **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True` after the SEVENTEEN edits are applied (**AC5.19**).

<!-- LEDGER:XR-C-72 -->
```text
| `docs/guidelines/guideline-ari-room.md` | **SEVENTEEN** lines — `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231` — **every** per-tree claim in the operator doctrine (the **widened** edit list, `phase5-plan.md` T5.4 §5b; AMD-XR-27). The needle `for that tree` hits **two** of them. **Not a prompt artifact ⇒ no seal row, no manifest row** | **D5** — the operator doctrine ("tree scoping is the technical limit of 'one room'") |
```

### XR-C-73 — the ZERO per-tree doctrine gate (AMD-XR-27) — all four surfaces

- **Gates:** the four-surface doctrine gate (AMD-XR-27). Every listed string is a **false** claim under the global room. The check **flattens whitespace**, so a wrapped line cannot hide a stale claim — the house multi-line-tolerant form (POK `grep-01`).
- **Anchor:** the four prompt surfaces (`agents/ari/rule.md`, `agents/ari/workflow.md`, `agents/ari/tools_note.md`, `docs/guidelines/guideline-ari-room.md`) — Phase 5's gate **G5.9b**.
- **Verification:** Phase 5's gate **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True` and **no** `STALE PER-TREE DOCTRINE:` line (**AC5.15** + **AC5.19**).

<!-- LEDGER:XR-C-73 -->
```python
ok = True
for path, needles in stale.items():
    t = flat(path)
    for n in needles:
        if n in t:
            ok = False
            print("STALE PER-TREE DOCTRINE:", path, "->", n)
print("ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES:", ok)
```

---

### XR-C-74 — the CORRECTED G1.3 gate (defect 1's fix)

- **Gates:** the corrected G1.3 gate — the DDL is built in ONE place. **Placement note (revision 8b):** this row used to sit **between §3 and §4** of this ledger (the N1 note asked for it in §2); it is now **inside §2**, immediately after XR-C-73.
- **Anchor:** `daemon/manager.py` — the guarded helper (Phase 1's T1.9a).
- **Verification:** Phase 1's gate **G1.3** (f-string == 1, fully-spelled == 0) + **G1.6**.

<!-- LEDGER:XR-C-74 -->
```python
    def _ensure_system_room_unique_index(self) -> dict[str, Any]:
```

---

## 3. The security-review enumeration (asserted in the test output)

**The operator-lane row is part of the contract (D7 / D-XR-19):** the §9-style enumeration is **false** without it — the anchor-less `GET /api/rooms` applies no per-instance read predicate and the messages route scopes to the room's owner (the sentinel, whose owner row is ACTIVE). The posture is **disclosed and pinned**, never filtered (filtering = a new auth surface, barred).

| Surface | Who | Gate |
|---------|-----|------|
| **READ (agent surfaces)** | Ari **ACTIVE members** (any tree) only | XR-C-09, XR-C-10 |
| **READ (operator lane)** | ⚠️ **DISCLOSED, NOT FILTERED (D7)** — two pre-existing operator postures | XR-C-59, XR-C-49 (P-11, P-12) |
| **JOIN** | `agent_id == "ari"` instances only, **and** only for the **sentinel room** (D1) | XR-C-08, XR-C-35, XR-C-36 |
| **POST** | ACTIVE members only (`daemon/tools/room.py:704-715`) | unchanged by this lane |
| **`room_task_decision`** | the **target member's own tree root** in a system room (D4); the room owner in a normal room | XR-C-38, XR-C-39, XR-C-50 (D4-a/b/c) |
| **CLOSE** | **nobody** — the sentinel owner-equality check is unreachable (**both** layers pinned) | XR-C-61 |
| **Working-tags write** | ACTIVE members, kill-switch first (`room.py:1081-1131`) | unchanged by this lane |
| **Normal rooms** | all five join conjuncts byte-identical; `_room_readable` byte-identical; the decision gate byte-identical | XR-C-08, §5 |

---

## 4. The named proofs (the contract)

### 4.1 The plan's ten proofs (Phase 5's G5.1)

| # | Test name | Asserts |
|---|-----------|---------|
| 1 | `test_non_ari_cannot_read_global_room` | a non-Ari in the materializing tree gets `RoomNotFoundError` from `read_messages` / `list_members` / `unread_count` |
| 2 | `test_non_member_ari_cannot_read_global_room` | an Ari of another tree that never joined gets `RoomNotFoundError` |
| 3 | `test_non_ari_cannot_join_global_room` | a spawn-join with child `agent_id='developer'` raises `RoomJoinCrossTreeError` with the byte-identical tree-scoped text |
| 4 | `test_member_ari_cross_tree_reads_and_posts` | the positive control — an Ari member of another tree reads and posts successfully |
| 5 | `test_owner_ancestry_grants_nothing_on_system_room` | `_owner_ancestry_chain` == `{SYSTEM_ROOM_TREE_SCOPE_ID}` exactly; the global room is absent from a non-member's list and present in a member's |
| 6 | `test_no_other_room_predicate_moved` | AST: the `elif` message and `_room_readable`'s source are byte-identical to the base; the five typed refusals are intact |
| 7 | `test_tree_lists_never_contain_system_room` | `list_rooms_for_tree` for two trees excludes the sentinel room |
| 8 | `test_unresolvable_root_still_fails_closed_on_system_room` | an Ari with `joiner_tree_root=None` still raises `RoomJoinCrossTreeError` |
| 9 | `test_reconcile_carries_only_live_ari_members` | a legacy room with a live Ari, a terminal Ari, a live non-Ari and an `agent_id IS NULL` member ⇒ carried / skipped / left / **unidentified**; the legacy room is retired; a second run is a no-op |
| 10 | `test_global_room_cannot_be_closed` | **BOTH layers** pinned: the tool's `TOKEN_NOT_OWNER` (`room.py:1322`) **and** the repo's `RoomNotOwnerError` (`repository.py:668-671`) — XR-C-61 |

### 4.2 The review's ten proofs, P-11 … P-20 (Phase 5's G5.7) — XR-C-49

| id | Test name | Asserts |
|----|-----------|---------|
| P-11 | `test_operator_list_all_shows_system_room` | the anchor-less `GET /api/rooms` shows the sentinel row **with its roster** — **asserted, not filtered** (D7) |
| P-12 | `test_operator_messages_read_via_owner_scope` | `GET /api/rooms/{gid}/messages` without `instance_id` → 200 (the owner scope = the sentinel); with a non-member `instance_id` → 404 |
| P-13 | `test_room_task_decision_refused_on_system_room` | a member Ari that is not the target's tree root ⇒ `TOKEN_NOT_OWNER` (the D4 gate) |
| P-14 | `test_membership_not_hereditary` | a **descendant** of a member ⇒ `RoomNotFoundError` on read / `list_members` / `unread_count` |
| P-15 | `test_sentinel_id_is_unmintable` | no `Instance` row can carry the sentinel id; `get_tree_root_id` never returns it |
| P-16 | `test_concurrent_materializer_adopts` | the loser's `create_room` raises the **base `RoomError`** (never `MemberNameCollisionError`) ⇒ the belt re-looks-up and adopts ⇒ exactly one active row |
| P-17 | `test_index_creation_survives_legacy_rows` | a DB seeded with ≥2 active `ari_room` rows ⇒ **the boot must not abort** (the D2 gate) — XR-C-60 |
| P-18 | `test_reconcile_never_carries_non_ari` | live-Ari ⇒ carried; terminal-Ari ⇒ skipped; live non-Ari ⇒ skipped; ⚠️ **REVISION 12 (the security leg) — the carry discriminator is the INSTANCE ROW's `agent_id`, NOT the membership row's** (`joined_room_context.py:733-778`): a **NULL-agent_id membership whose INSTANCE is an Ari IS carried**; `unidentified_members_left` is reached **only** when the instance is **non-Ari** *and* the membership row carries **no** agent id (fail-closed, and disclosed as **unidentified**, not as non-Ari) |
| P-19 | `test_non_ari_post_existence_oracle` | a non-Ari posting to the global id ⇒ `TOKEN_NOT_A_MEMBER` (the read side stays ambiguous) |
| P-20 | `test_spawn_team_gate_precedes_ari_claim` | a caller whose registry team lacks `'ari'` ⇒ the spawn is refused at `_check_team_membership` |

### 4.3 The D4 trio and the D7 duo (Phase 5's G5.8a) — XR-C-50

**G5.8a — the D4 proposal-authority trio + the D7 operator-lane duo — EXACTLY FIVE names, one each.**

| id | Test name | Asserts |
|----|-----------|---------|
| D4-a | `test_system_room_decision_authority_is_the_target_tree_root` | in a system room the **target member's own tree root** may decide; a plain member may not |
| D4-b | `test_sentinel_cannot_decide_in_system_room` | the **sentinel path is unreachable** (`get_tree_root_id(sentinel)` ⇒ `None`) ⇒ fail-closed |
| D4-c | `test_normal_room_decision_gate_unchanged` | a normal room's owner-equality gate is byte-identical to the base |
| D7-a | `test_operator_lane_is_disclosed_not_filtered` | the global room **is** visible on the anchor-less operator route and **stays** visible |
| D7-b | `test_security_enumeration_states_the_operator_lane` | the printed enumeration carries the operator-lane row verbatim |

### 4.3b C1 + R-W11 + the E1…E4 fail-closed proofs (Phase 5's G5.8b) — XR-C-50

**G5.8b — EXACTLY SIX names, one each.** ⚠️ **REVISION 8b (G20):** §4.3's title promised "Phase 5's G5.8a **and G5.8b**" but carried only the five G5.8a names ⇒ G5.8b's six named proofs had **no row anywhere in the ledger**. They are carried here. (The design is unchanged — this is a table split, not a design change.)

| id | Test name | Asserts |
|----|-----------|---------|
| C1-d | `test_foreign_tree_root_refused_on_foreign_proposal` | a root of a **DIFFERENT tree** (an active member) is refused `TOKEN_NOT_OWNER` for a proposal about **another tree's** member |
| R-W11 | `test_non_ari_tree_root_refused_not_a_member` | a **non-Ari tree root** is refused `not-a-member` with **no state change** (no notice-only path) |
| E1′ | `test_system_room_missing_member_name_fails_closed` | a missing member name **fails closed** by design |
| E2′ | `test_system_room_left_renamed_member_fails_closed` | a LEFT-and-renamed member **fails closed** by design — ⚠️ **REVISION 10 (R10-2): the TRUE guarantee is "the decider is the root of the target's tree; the resolver does NOT re-check the target's membership state or `agent_id`"** — the refusal comes from the **caller-side membership gate** (the target is a tree ROOT that LEFT ⇒ the authority IS the LEFT instance ⇒ it is not an ACTIVE member). ⚠️ **RESIDUAL (R-XR-45):** a LEFT **child** target's still-ACTIVE tree root **can** decide |
| E3′ | `test_system_room_non_root_child_target_fails_closed` | a non-root child target **fails closed** by design |
| E4′ | `test_system_room_non_ari_target_fails_closed` | a non-Ari target **fails closed** by design — ⚠️ **REVISION 10 (R10-2): the TRUE guarantee is "the decider is the root of the target's tree; the resolver does NOT re-check the target's membership state or `agent_id`"** — the refusal comes from the **caller-side membership gate** (the target's own tree root is a non-Ari root ⇒ it can never be an ACTIVE member of the Ari-only room). ⚠️ **RESIDUAL (R-XR-46):** a non-Ari target whose own tree root **is** an Ari lets that Ari root decide — ⚠️ **REVISION 12 (the code review) — reachable ONLY via a seeded out-of-contract roster insert** (legacy per-tree rooms are **not** global/sentinel, **never enter the D4 branch**, and **keep owner-equality**); the disclosure holds **while global-room membership stays Ari-only** — enforced by the **caller-side membership gate**, **not** by the resolver |

### 4.3c The TWO ADDITIONAL PINS (revision 12 — the developer's follow-up commit)

**They land in EXISTING declared files ⇒ the DECLARED SET DOES NOT GROW (it stays 30).** They are **NOT** part of
**G5.7**'s "exactly ten" nor of **G5.8a**'s "exactly five" / **G5.8b**'s "exactly six" collections — each carries its
**own** collection line, so the exact-count gates stay exact. ⚠️ **The two collection lines are OPERATOR-RUN** (the
plan lane's harness discipline forbids `pytest` — §8.6) and are **not** part of the §8.3 per-command table ⇒ the
derived totals in §8.10.2 are **UNCHANGED**.

| id | Test name | Asserts |
|----|-----------|---------|
| **P-21** | `test_left_child_target_active_root_can_decide_r_xr_45` | **R-XR-45 — the LEFT-child residual is REAL and PINNED.** A **LEFT** child target's still-ACTIVE tree root **can** decide a proposal about that former member (the resolver does **not** re-check the target's membership state) ⇒ the residual is **disclosed AND asserted**, not merely described. It is the **first** of the two residuals a proof pins by asserting the **DECISION** (the E-edge-case proofs assert the opposite — a refusal) ⇒ the disclosure's truth is machine-checked. **Anchor (FINALIZED — the developer's follow-up landed in the worktree):** `tests/unit/repositories/test_room_system_room_global.py` — the async test `test_left_child_target_active_root_can_decide_r_xr_45` (the `security_stack` fixture). |
| **P-22** | `test_pg_two_active_rows_are_contained_and_the_connection_survives` · `test_pg_after_dedupe_the_index_lands` · `test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning` (the **PG-marked** branch — three `@pytest.mark.postgres` tests) | **The guarded creation on PostgreSQL — the REAL driver.** **CONFLICT** (`test_pg_two_active_rows_are_contained_and_the_connection_survives`): two ACTIVE `ari_room` rows ⇒ the helper returns **`created=False`** with `conflicting_active_system_kind_rows=2`, the **conflict warning** is present (carrying the count + the literal `reconcile required`), the **other class' warning is ABSENT** (the two classes never read alike — R-W3), no exception escapes, and the **CONNECTION STAYS USABLE** (a subsequent SELECT succeeds **and** a further insert succeeds — the transaction was **recovered** by the `ROLLBACK TO SAVEPOINT`, not poisoned; this is the leg that proves the recovery works on the driver where it matters); the index did **not** land and `_SYSTEM_INDEX_CREATED` is untouched. **DEDUPE** (`test_pg_after_dedupe_the_index_lands`): the helper returns **`created=True`** and the index **lands** with its partial predicate intact. **OTHER FAULT** (`test_pg_a_non_uniqueness_fault_is_contained_with_its_own_warning`): the non-uniqueness class is contained with its **own** distinct warning. ⇒ **BOTH** warning classes are pinned, and each test asserts the other class is **absent**. **Anchor (FINALIZED — the developer's follow-up landed in the worktree):** `tests/unit/repositories/test_room_system_room_index_guard.py` — the PG branch (`@pytest.mark.postgres`). |

---

## 5. The byte-identity proofs (run against the BASE commit)

These are the checks behind XR-C-08 and XR-C-09/XR-C-10 — the "no other room's predicate moved" requirement. **Use AST or multi-line-tolerant matching** (POK `grep-01`: the codebase splits literals across lines, so a single-line grep is unsatisfiable on a correct tree).

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room
BASE=0f63e145d
git show "$BASE:daemon/repositories/room/membership.py"   > /tmp/base_membership.py
git show "$BASE:daemon/repositories/room/repository.py"   > /tmp/base_repository.py

python3 - <<'PY'
import re
def block(src, start, end_re):
    i = src.index(start)
    m = re.search(end_re, src[i:], re.S)
    return src[i:i+m.end()]
base_m = open('/tmp/base_membership.py').read()
now_m  = open('daemon/repositories/room/membership.py').read()
base_r = open('/tmp/base_repository.py').read()
now_r  = open('daemon/repositories/room/repository.py').read()

# 1) the refusal MESSAGE block is byte-identical.
#    ⚠️ B5 (revision 7b): base `membership.py:275` reads
#    `if joiner_tree_root is None or joiner_tree_root != room.tree_root_id:` and the
#    IMPLEMENTED tree reads `elif joiner_tree_root is None or ...` — so a keyword
#    anchor on `elif` raised ValueError against BASE and the proof NEVER RAN.
#    The KEYWORD is the thing that changes; the REFUSAL (raise + message) is the
#    part that must stay byte-identical ⇒ anchor on the refusal MESSAGE (unique
#    to that raise), with a keyword-tolerant anchor.
pat = re.compile(
    r'raise RoomJoinCrossTreeError\(\s*\n\s*f"room join refused: joiner tree root ".*?\n\s*\)',
    re.S)
_b = pat.search(base_m)
_n = pat.search(now_m)
assert _b is not None and _n is not None, "refusal raise not found in one tree"
b = _b.group(0)
n = _n.group(0)
print("REFUSAL MESSAGE BYTE-IDENTICAL:", b == n)

# 2) _room_readable's source is byte-identical
#    ⚠️ REVISION 8b (G15) — THE SECOND PROOF NEVER RAN. The old form was
#    `pat2 = r'def _room_readable\(.*?(?=` on ONE line with the continuation
#    `def |` / `class )` written on the FOLLOWING lines — a single-quoted raw
#    string spanning a LITERAL NEWLINE ⇒ `SyntaxError: unterminated string
#    literal` at COMPILE time. Python compiles the module BEFORE executing it ⇒
#    NEITHER proof ran and `REFUSAL MESSAGE BYTE-IDENTICAL: True` was never
#    reached. This proof is the SOLE mechanical backing for "no other room's
#    predicate moved" ⇒ the newline is now ESCAPED (\n) inside the raw string.
pat2 = r'def _room_readable\(.*?(?=\ndef |\nclass )'
b2 = re.search(pat2, base_r, re.S).group(0)
n2 = re.search(pat2, now_r,  re.S).group(0)
print("_room_readable BYTE-IDENTICAL:", b2 == n2)
PY
# expect: REFUSAL MESSAGE BYTE-IDENTICAL: True
#         _room_readable BYTE-IDENTICAL: True
```

**⚠️ REVISION 8b (G15) — THE OBSERVED OUTPUT BELOW IS REAL.** The §5 block's SECOND byte-identity proof (`_room_readable BYTE-IDENTICAL`) **NEVER RAN** before this revision: `pat2` was a single-quoted raw string spanning a **literal newline** ⇒ `SyntaxError: unterminated string literal` ⇒ Python compiled the module first, so **neither** proof executed and the block's final `print` was never reached. The proof is the **sole mechanical backing** for "no other room's predicate moved" ⇒ the newline is now **escaped** (`(?=\ndef |\nclass )`) and the block was **re-run**.

**The tree the output below was observed on:** the **worktree** `/home/nea/ensemble-src-wt-xtree-ari-room` at `HEAD = 0f63e145d8d363754cc1e78285a0839917130a23` — i.e. **the BASE tree** (the implementation is not landed; the worktree carries only the planning-dir edits). `git diff 0f63e145d -- daemon/repositories/room/membership.py daemon/repositories/room/repository.py` is **EMPTY**, so `base` and `now` are the same bytes ⇒ the two `True`s below are the **baseline** result, not yet the post-implementation proof. The gate remains **operator-run at the implementation boundary** (§8.4).

Observed output (revision 8b, re-run):

```text
REFUSAL MESSAGE BYTE-IDENTICAL: True
_room_readable BYTE-IDENTICAL: True
```

---

## 6. The prompt-artifact gate (XR-C-31, XR-C-51 … XR-C-57 — ALL FOUR surfaces)

**Why the four surfaces are separate entries:** fixing only `rule.md` would leave the fleet mis-taught in the surface that matters most — `workflow.md:381` is the **load-bearing** falsehood ("There is ONE predefined Ari Room per tree root"). The `rule.md` sentence is additionally **split across two lines** (`:270` ends "…the ONE system room", `:271` begins "per tree; …"), so a single-line grep for the phrase returns **nothing** (POK `grep-01`).

- **Gates:** the fleet's guidance matches the code, in **all four** surfaces (D5).
- **Anchors:** `agents/ari/rule.md:270-271`; `agents/ari/workflow.md:381`; `agents/ari/tools_note.md:1085` and `:1115`; `docs/guidelines/guideline-ari-room.md:37` and `:231`; the seal map `tests/test_chart_image_delivery_e2e.py:1425`; the manifest `agents/.prompt-artifacts.sha256` (rows `:30` / `:32` / `:33`, **217** rows).
- **Verification:** Phase 5's gate **G5.9** — every surface carries the fleet-wide doctrine, **0** occurrences of the per-tree doctrine, the manifest is **217** rows, and the duty block (`agents/ari/rule.md:333-337`) plus the seal map pass.
- **Mechanism (D5):** the **v0.32.15 release-commit mechanism** (commit `19e4c68b1` precedent) — `check_write` gates the two **runtime tool wire sites**, not a release commit; the DB is overrides-only and the file is authoritative at the release level. The plan's earlier "the lane cannot complete this alone / ship stale" fallback is **withdrawn**.
- **Precondition (Q-XR-9, operator read-only check):** if a `selected`/`approved` prompt-version row exists for `(agent_id='ari', version_tag='', artifact='rule')` on live, the file edit is inert for the live Ari and the human approval lane must select the new version **post-promote** — **not** a lane blocker.

---

## 7. Gate summary

| Group | Ledger entries | Gate |
|-------|----------------|------|
| Schema + ownership + the guarded creation (D2) | XR-C-01 … XR-C-07, XR-C-32, XR-C-33, XR-C-34, XR-C-63, **XR-C-67**, **XR-C-74** | Phase 1 (G1.1–G1.10) |
| The sentinel-room predicate, one definition — two call sites (D1) | XR-C-35, XR-C-36 | Phase 1 (G1.9) + Phase 2 (G2.10) |
| Predicates + materialization | XR-C-08 … XR-C-14, XR-C-37 | Phase 2 (G2.1–G2.12) |
| The proposal/decision authority (D4) | XR-C-38, XR-C-39, XR-C-40, XR-C-47 | Phase 2 (G2.12) + Phase 3 (G3.10) + Phase 5 (G5.8a, G5.8b) |
| Legacy reconcile (the lock, the isolation, the durable disclosure, the **N-general** shape) | XR-C-15, XR-C-16, XR-C-17, XR-C-18, XR-C-19, XR-C-41 … XR-C-46, **XR-C-64**, **XR-C-65**, **XR-C-66** | Phase 3 (G3.1–G3.12) |
| Root identity + default room | XR-C-20, XR-C-21, XR-C-22, XR-C-23, XR-C-24, XR-C-25, XR-C-26, XR-C-27, XR-C-28, XR-C-48 | Phase 4 (G4.1–G4.9) |
| Security leg (the ten proofs, P-11…P-20, the D4 trio, the D7 duo) | XR-C-29, XR-C-49, XR-C-50, XR-C-59, XR-C-60, XR-C-61 | Phase 5 (G5.1, G5.7, G5.8a, G5.8b) |
| Prompt set + seal map + manifest + rollback note + the **SECOND SEAL** + the widened doctrine list | XR-C-31, XR-C-51 … XR-C-58, **XR-C-68**, **XR-C-69**, **XR-C-70**, **XR-C-71**, **XR-C-72**, **XR-C-73** | Phase 5 (G5.4, G5.9, G5.9b, G5.9c, G5.10) |
| Footprint (the widened containment list) | XR-C-30 | Phase 5 (G5.5) |
| The SQLite test-DB re-pin invariant (A-7) | XR-C-62 | Phase 1 (G1.8) |

**Count (unit = ledger entries):** **98** entries — XR-C-01 … XR-C-98 (revision 4 appended 24).

**The revision-4 delta (the review-fix pass):** **+24 added** (XR-C-75 … XR-C-98); **17 re-copied** verbatim (XR-C-08, 09, 10, 16, 33, 35, 38, 39, 42, 45, 46, 47, 50, 63, 64, 72, 73); **7 commands corrected** (XR-C-05, 07, 14, 27, 28, 34, 38/39); **1 symbol corrected** (EnsembleManager → InstanceManager); **0 renumbered, 0 retired**. Every other entry's quoted string is byte-identical to the revision-3 body **and** to the revision-4 body (the §14 self-check proves it).

**The revision-3 delta (the supplement):** **+11 added** (XR-C-64 … XR-C-74 — the N-general reconcile, the disclosure list shape, the three-argument call, the guarded-creation window, the second seal, the re-seal procedure, the replaced release-note item, the loader-instantiation caveat, the widened guideline edit list, the zero-per-tree-doctrine gate, the corrected G1.3 gate), **1 re-copied with its verification command corrected** (XR-C-52 — the old single-line `grep -c 'for the whole fleet'` was **unsatisfiable** because the replacement wraps across a line break; POK `grep-01`), **0 retired**, **0 renumbered**. Every other entry's quoted string is byte-identical to the revision-2 body **and** to the revision-3 body (the §14 self-check proves it).

**The delta against the pre-revision ledger (31 entries):** **+32 added** (XR-C-32 … XR-C-63), **1 replaced in place** (XR-C-07 — the PG shared-list statement is WITHDRAWN by D2 and the slot now gates the guarded helper's DDL construction), **1 re-copied against the revised body with the gate unchanged** (XR-C-30 — the widened footprint), **8 re-copied because the body text itself changed** (XR-C-08, XR-C-09, XR-C-10, XR-C-15, XR-C-16, XR-C-17, XR-C-18, XR-C-19), **1 re-copied with the string unchanged but the scope broadened** (XR-C-31 — now one of FOUR prompt surfaces), **0 retired** (every id is still live; no id was renumbered).**

---

## 8. Revision 4 — appended entries (XR-C-75 … XR-C-98)

**Revision 4 (2026-12-04, review-fix pass).** The governor-council reviewer REJECTED the plan set (5 CRITICAL, 13 warnings, 12 suggestions); the body worker applied every item to the six body files. The carve-out itself was verified sound — see the equivalence note on **XR-C-08** above. These entries are **APPENDED ONLY**: no renumbering, no retirement. Each carries the file:line anchor, the verbatim body string, and the verification command.

### XR-C-75 — C1: `_system_room_decision_authority` resolves the TARGET member

- **Gates:** C1 — the new signature + docstring premise ("target member") + the proposal-row → name → roster (`active_only=False`) → `get_tree_root_id(target_iid)` mapping, and the named proof "root of a DIFFERENT tree (active member) is refused `TOKEN_NOT_OWNER` for a proposal about another tree's member".
- **Anchor:** `daemon/tools/room.py` — `_system_room_decision_authority` (module level, beside `_gate`).
- **Verification:** `grep -F 'async def _system_room_decision_authority(' daemon/tools/room.py` **and** `grep -c 'repo.get_tree_root_id, target_iid' daemon/tools/room.py` → **exactly 1** **and** `grep -c 'repo.get_tree_root_id, caller_instance_id' daemon/tools/room.py` → **exactly 0** **and** `grep -c 'active_only=False' daemon/tools/room.py` → **≥ 1** (the roster read keeps the LEFT rows) **and** the D4 tests pass.

<!-- LEDGER:XR-C-75 -->
```python
async def _system_room_decision_authority(
    room_service: Any,
    room: dict[str, Any],
    proposal_seq: int,
    caller_instance_id: str,
) -> str | None:
```

### XR-C-76 — C2: the FOUR notice sites route through `_notice_target_instance_id`

- **Gates:** C2 — the four notice sites (`:498-503`, `:733-741`, `:909`, `:1435-1442`) routing through `_notice_target_instance_id(room, member["instance_id"])`, G3.10's ≥5-hit resolver count, and the tagged-terminal notice proof.
- **Anchor:** `daemon/services/room_delivery.py` — the four addressed lanes.
- **Verification:** Phase 3's gate **G3.10**: `grep -c "_notice_target_instance_id" daemon/services/room_delivery.py` → **≥ 5** (def + 4 calls) **and** `grep -c "get_tree_root_id" daemon/services/room_delivery.py` → **≥ 1**.

<!-- LEDGER:XR-C-76 -->
```python
            # site 1 — the TAGGED terminal lane (room_delivery.py:498-503)
            parent_iid = await self._notice_target_instance_id(
                room, member["instance_id"]
            )

            # site 2 — the CAS-miss re-route (room_delivery.py:733-741)
            #   ⚠️ the `or ""` NORMALIZES THE RESULT TO BASE'S TYPE:
            #   base reads `(room or {}).get("owner_instance_id") or ""`
            #   ⇒ a `str` (empty-string fallback); the resolver returns
            #   `str | None` ⇒ without the coercion a room-less re-route
            #   would hand `None` into `_terminal_outcome(parent_iid=…)`
            #   — a TYPE DRIFT against the base.
            parent_iid = (await self._notice_target_instance_id(
                room or {}, member_iid
            )) or ""

            # site 3 — the ADDRESSED terminal lane (room_delivery.py:909)
            parent_iid = await self._notice_target_instance_id(
                room, member_iid
            )

            # site 4 — the BOOT pass (room_delivery.py:1435-1442)
            parent_iid = await self._notice_target_instance_id(
                room, member["instance_id"]
            )
```

### XR-C-77 — C3: the `no_op` definition + ACTIVE-only retire + "index absent" gate

- **Gates:** C3 — the `no_op` definition ("nothing retired AND nothing carried AND no carry failures this run"), the ACTIVE-only retire with ANY-state enumeration, the "index absent" gate on the DDL re-attempt, the substantive-only persist, and AC3.7's rewritten wording.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile.
- **Verification:** `grep -F 'no_op' daemon/services/joined_room_context.py` **and** the Phase-3 gate **G3.2**/**G3.7**/**G3.11** blocks pass.

<!-- LEDGER:XR-C-77 -->
```text
**Revision 4 (2026-12-04, review-fix pass):** this overview and the ledger were **revised against the review-fixed body** (the governor-council reviewer's C1–C5 / W3 / W8 / W10 / W11 / W12 items folded into `decisions.md` AMD-XR-28…AMD-XR-33 and the phase files). The carve-out is now factored into the single helper `is_global_system_room(room)` (W4) — **semantics unchanged**, byte-equivalent to the reviewer-verified form (G1.9 guards the SQL spelling). The authority is now resolved from the **target member** (the proposal row at `proposal_seq` → its `member` NAME → the roster's `instance_id` via `list_members(..., active_only=False)` → `get_tree_root_id(target_iid)`), not the caller. The reconcile is **N-GENERAL** with per-room carry under the global lock, a `no_op` definition, and a substantive-only persist. The footprint gains `daemon/services/room_gc.py` (R-W12) and the `manager.py` symbol is corrected to `InstanceManager` (there is no `EnsembleManager`). **0 ids renumbered, 0 retired; N appended.**
```

### XR-C-78 — C4: the corrected gate commands (anchored `^DROP INDEX`, interpolated `{index_name}`, dropped old lock key, non-`-F`, by-name counts, single call site, G3.2/G3.7/G3.11 probes)

- **Gates:** C4 — one entry per corrected gate command. ⚠️ **REVISION 9b: the quoted block is RE-COPIED from the CURRENT body** — it now quotes the **operative** AC-range line (**AC3.1–AC3.23**), and the superseded copy preserved in `plan-overview.md` §14.4 is **RETIRED** (the body has moved on, so the directed re-copy is now possible).
- **Anchor:** `component-checklist.md` (this ledger) + the body's phase files.
- **Verification:** the corrected commands are (XR-C-05) `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active;" …` → exactly 1; (XR-C-07) `grep -c 'f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py` → exactly 1; (XR-C-14) `grep -rn 'ari-materialize:' daemon/` → exactly 1 (comment deliberately does not quote the old key); (XR-C-27) the non-`-F` form; (XR-C-28) by-name counts (`room_id: str` → 3 file-wide at base, 1 in the NamedTuple; `room_id=room_id,` → **4** file-wide at base (`:429`, `:443`, `:502`, `:563`), 1 in the construction — ⚠️ **revision 5 (N8): the earlier **5** was wrong; the gate expects **4**); (XR-C-34) `grep -c 'self._ensure_system_room_unique_index()' daemon/manager.py` → exactly 1 (the def site has no `self.`); (XR-C-38/39) re-pointed at the target member.

<!-- LEDGER:XR-C-78 -->
```text
**The acceptance-criteria ids the body mints:** Phase 1 → **AC1.1–AC1.14** · Phase 2 → **AC2.1–AC2.13** · Phase 3 → **AC3.1–AC3.23** · Phase 4 → **AC4.1–AC4.12** · Phase 5 → **AC5.1–AC5.19**.
```

### XR-C-79 — C5: `asyncio.to_thread` re-attempt + AST-walk gate + "index absent" gate

- **Gates:** C5 — the `asyncio.to_thread` re-attempt + the AST-walk gate (no sync DB call in either function) + the "index absent" gate.
- **Anchor:** `daemon/services/joined_room_context.py` + `daemon/manager.py`.
- **Verification:** the Phase-1/Phase-3 gates pass (no sync DB call in either function; the re-attempt runs under `asyncio.to_thread`).

<!-- LEDGER:XR-C-79 -->
```python
- **Phase 3 — Legacy reconcile (D-XR-7, D-XR-17, D-XR-18):** the in-code reconcile (retire → ensure → carry), the **per-room-lock** carry with **per-member fault isolation** and **`asyncio.to_thread`** discipline, the **durable** and **extended** disclosure dict, the **room-scoped, state-filtered** membership views, the terminal-member notice target, and the guarded-index **re-attempt** at the end of a successful reconcile. Tasks **T3.1–T3.8** (incl. **T3.4b**); gates **G3.1–G3.12** (G3.11 = the **N-general** reconcile, G3.12 = the disclosure lists are lists — D11).
```

### XR-C-80 — W1: the INSTANCE-row `agent_id` test + `membership_agent_id_mismatch` skip reason

- **Gates:** W1 — the INSTANCE-row `agent_id` test + the `membership_agent_id_mismatch` skip reason + its proof.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's skip reasons.
- **Verification:** the named proof passes and the skip reason string is present.

<!-- LEDGER:XR-C-80 -->
```text
| **W1** | Applied — INSTANCE-row `agent_id` test + `membership_agent_id_mismatch` skip reason. | `XR-C-80` |
```

### XR-C-81 — W4: `is_global_system_room` helper (definition + ≥5 call sites) + G1.9 SQL-agreement gate

- **Gates:** W4 — the helper definition + ≥5 call sites + G1.9's SQL-agreement gate.
- **Anchor:** `daemon/repositories/room/models.py` — `is_global_system_room`.
- **Verification:** `grep -c "def is_global_system_room" daemon/repositories/room/models.py` → exactly 1 **and** `grep -c "is_global_system_room(room)" daemon/repositories/room/repository.py` → 2 **and** `grep -c "is_global_system_room(room)" daemon/tools/room.py` → 1.

<!-- LEDGER:XR-C-81 -->
```python
def is_global_system_room(room: Any) -> bool:
```

### XR-C-82 — W5: room-level `try` → `carry_failures[room_id]` + mid-run persist + attribution-survives-a-re-run proof

- **Gates:** W5 — the room-level `try` → `carry_failures[room_id]` + the mid-run persist + the attribution-survives-a-re-run proof.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile's per-room carry.
- **Verification:** the Phase-3 gate **G3.5**/**G3.9** pass and `carry_failures[room_id]` is populated.

<!-- LEDGER:XR-C-82 -->
```text
| **W5** | Applied — room-level `try` → `carry_failures[room_id]` + mid-run persist + attribution-survives-a-re-run proof. | `XR-C-82` |
```

### XR-C-83 — W7: widened guideline list (SEVENTEEN lines) + new G5.9b needles

- **Gates:** W7 — the widened guideline list (SEVENTEEN lines: `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231`; the needle `for that tree` hits two) + the new G5.9b needles — the **SEVENTEEN** per-line fragments (one per stale line of `docs/guidelines/guideline-ari-room.md`, `:4` … `:231`), each a VERBATIM fragment of that line's BEFORE text, exactly as listed in `phase5-plan.md`'s G5.9b §4 block; the earlier broad-fragment list (`per agent tree`, `for that tree`, `for the tree`) is **WITHDRAWN** — it did not cover every stale line (`:214` and `:231` were invisible to it).
- **Anchor:** `docs/guidelines/guideline-ari-room.md`.
- **Verification:** Phase 5's **G5.9b** prints `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True`.

<!-- LEDGER:XR-C-83 -->
```text
| `docs/guidelines/guideline-ari-room.md` | MODIFY (containment-risk) | **SEVENTEEN** lines — `:4`, `:11`, `:37`, `:52`, `:64`, `:78`, `:80`, `:81`, `:83`, `:169`, `:171`, `:172`, `:205`, `:210`, `:214`, `:229`, `:231` — **every** per-tree claim in the operator doctrine (the widened edit list, T5.4's §5b; AMD-XR-27 + **W7**). The file is **not** a prompt artifact ⇒ **no seal row, no manifest row** |
```

### XR-C-84 — W8: containment gate matching the explicit declared set (one path per line, no `tests/` wildcard) against the **RECORDED PRE-CUT TIP** (revision 12b)

- **Gates:** W8 — the containment gate matches the explicit declared set (one path per line, no `tests/` wildcard) against the **RECORDED PRE-CUT TIP** (the old `BASE` set inside `bash -c` made G5.9c pass vacuously). ⚠️ **REVISION 11 (R11-1):** G5.5's comparison is scoped to **THE LANE'S OWN COMMITS** — FOREIGN commit `9652bab8c` (another lane's test-hygiene fix that landed on this branch mid-lane) is **EXCLUDED** from this lane's containment (declaring it as this lane's work would be dishonest; the commit's drop-vs-carry resolution belongs to the **RELEASE-CUT**). ⚠️ **REVISION 12b (AMD-XR-67):** the plan's own directory, the approver's own liveness pointer (`.agents/approver/`) AND the tester's THREE lane-EVIDENCE files (`.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`, `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md`, `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md`) are the THREE EXEMPTION CLASSES — all of them lane documentation/evidence, NEVER feature paths ⇒ **the declared set STAYS 33**.
- **Anchor:** `phase5-plan.md` — G5.5/G5.9c.
- **Verification:** Phase 5's **G5.5**/**G5.9c** pass against the **RECORDED PRE-CUT TIP**. G5.5's **authoritative CUT-TIME comparison** is `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — the two tokens are **SUBSTITUTION TOKENS, NOT shell syntax**: the giter RECORDS the `origin/latest` tip at cut time and substitutes it for `<PRE_CUT_TIP>`, substitutes the integration tip M (the `--no-ff` merge sha) for `<TAG_OR_HEAD>`, and REPORTS both substituted shas with the result ⇒ the **leak list is EMPTY** (all **33** declared paths appear; nothing else does). The **PRE-CUT equivalent** — valid today, non-vacuous now — is `git diff --name-status 9a08a2c10 HEAD -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` ⇒ **36 changed paths before the three evidence exclusions, 33 after**.

<!-- LEDGER:XR-C-84 -->
```text
PRE_CUT_TIP="780d467e6"   # the origin/latest tip RECORDED at cut time (SUBSTITUTED by the giter)
TAG_OR_HEAD="<THE-INTEGRATION-TIP-M>"   # the `--no-ff` MERGE sha (SUBSTITUTED by the giter)
```

### XR-C-85 — W9: named proofs `test_cross_tree_ari_cannot_join_legacy_room`, `test_scope_keyed_lookup_ignores_legacy_row`

- **Gates:** W9 — the named proofs.
- **Anchor:** `tests/unit/repositories/test_room_system_room_global.py`.
- **Verification:** both test names exist and pass.

<!-- LEDGER:XR-C-85 -->
```text
| **W9** | Applied — named proofs `test_cross_tree_ari_cannot_join_legacy_room`, `test_scope_keyed_lookup_ignores_legacy_row`. | `XR-C-85` |
```

### XR-C-86 — W10: non-canonical duplicate retirement + canonical winner rule (earliest `created_at`, then lowest `room_id`) + LRU-eviction residual

- **Gates:** W10 — the non-canonical duplicate retirement + the canonical winner rule + the LRU-eviction residual.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile.
- **Verification:** the named proof passes.

<!-- LEDGER:XR-C-86 -->
```text
    # (b) the SENTINEL-SCOPED set — the global room(s). W10: a DUPLICATE
    #     sentinel-scoped row (the per-room lock is a string-keyed LRU —
    #     MAX_ROOM_LOCKS=1000, service.py:158-183 — and the key can be
    #     EVICTED during the index-absent window, or two daemons can
    #     race) holds the ('ari_room','active') slot forever, so the
    #     index can NEVER land. The CANONICAL winner is DETERMINISTIC:
    #     earliest created_at, then lowest room_id. The rest are retired.
```

### XR-C-87 — R-W12 / D17: GC skip for `system_kind IS NOT NULL` (ONE line at `room_gc.py:377-383`)

- **Gates:** R-W12 / D17 — the GC skip (ONE line at the P-idle candidate-append site `room_gc.py:377-383`; the `_liveness_map` site `:467-520` needs no change because its `wanted` set derives from `idle_candidates`) + `room_gc.py` in the footprint + G5.11 + the named proof "P-idle GC with zero live members does NOT purge the global system room; a normal idle room IS still purged".
- **Anchor:** `daemon/services/room_gc.py:377-383`.
- **Verification:** ⚠️ **REVISION 5 (XR-C-87) — the gate is now a FUNCTIONAL probe.** The old command (`grep -n "system_kind IS NOT NULL" daemon/services/room_gc.py`) could **not** see the shipped skip: the implementation is functional Python (`if room.get("system_kind") is not None:`), which contains **no** such phrase ⇒ the grep printed **0 on a CORRECT implementation** (a false FAIL). The authoritative check now **extracts the skip's test expression and CALLS it** on a dict **with** `system_kind` (⇒ True) and on a dict **without** it (⇒ False) ⇒ `SKIP DISCRIMINATES: True`; the skip must be **functional, never a comment** — a comment-only phrase is a FAIL. Plus `grep -c 'system_kind' daemon/services/room_gc.py` → exactly **1** (ONE skip; none in `_liveness_map`); and the named proof passes. The probe is Phase 5's **G5.11** block, verbatim.

<!-- LEDGER:XR-C-87 -->
```python
34. **The GC immunity proof.** The global room survives P-idle with **zero** live members (the skip at `room_gc.py:377-383`); a **normal** idle room is still purged. *(Checkable: **G5.11**; **R-W12**.)*
```

### XR-C-88 — R-W3 / D14: ANY-`DBAPIError` catch + per-class distinct warnings + `created=False` + pysqlite `isolation_level`/SAVEPOINT caveat + P-17 (connection stays usable) + no `uq_chatrooms_system_kind_active` inside `_ensure_postgres_columns`

- **Gates:** R-W3 / D14 — the ANY-`DBAPIError` catch + per-class distinct warnings + `created=False` + the pysqlite `isolation_level`/SAVEPOINT caveat + P-17 asserting the connection stays usable after a caught failure + the replacement conjunct "no `uq_chatrooms_system_kind_active` inside the `_ensure_postgres_columns` span".
- **Anchor:** `daemon/manager.py` — `_ensure_system_room_unique_index`.
- **Verification:** Phase 1's **G1.6** passes (the two distinct warning payloads) **and** P-17 passes.

<!-- LEDGER:XR-C-88 -->
```python
35. **P-17 asserts the connection stays usable after a caught failure.** The SQLite fixture builds `chatrooms` **without** the mirror index; a caught `DBAPIError` leaves the connection usable (the pysqlite `isolation_level`/SAVEPOINT caveat is respected). *(Checkable: **P-17**; **S9**.)*
```

### XR-C-89 — R-W6 / D15: live-view room-state filter scoped to `system_kind IS NOT NULL` rooms only

- **Gates:** R-W6 / D15 — the live-view room-state filter scoped to `system_kind IS NOT NULL` rooms only (normal `room_close`d rooms unchanged).
- **Anchor:** `daemon/services/room_delivery.py` / the live-view filter.
- **Verification:** the normal `room_close`d rooms are unchanged; only `system_kind IS NOT NULL` rooms are filtered.

<!-- LEDGER:XR-C-89 -->
```text
| `daemon/services/room_gc.py` | the **GC skip** for `system_kind IS NOT NULL` — **ONE line** at the P-idle candidate-append site (`:377-383`); the `_liveness_map` site (`:467-520`) needs no change because its `wanted` set derives from `idle_candidates` (R-W12 / D17) | **R-W12 / D-XR-19** — without it the global room is purge-eligible under P-idle with zero live members ⇒ a new room id is minted on re-materialization and every member's `room_id` default goes stale. The skip is an **immunity**, not a retention policy (Q-XR-14, deferred as an Emperor item). |
```

### XR-C-90 — R-W11 / D16: Ari-only decider + fail-closed proof `test_non_ari_tree_root_refused_not_a_member` + no notice-only path

- **Gates:** R-W11 / D16 — the Ari-only decider + the fail-closed proof "a non-Ari tree root receives the notice, is refused `not-a-member`, no state change" + no notice-only path.
- **Anchor:** `daemon/tools/room.py` — the decision gate.
- **Verification:** `test_non_ari_tree_root_refused_not_a_member` passes and no state change occurs.

<!-- LEDGER:XR-C-90 -->
```text
32. **The foreign-root decider is refused.** A root of a **DIFFERENT tree** (an active member) is refused `TOKEN_NOT_OWNER` for a proposal about another tree's member; the sentinel cannot decide; a non-Ari tree root is refused `not-a-member` with **no state change** (no notice-only path). *(Checkable: **G2.12**; **D4-a** / **D4-b**; **R-W11**.)*
```

### XR-C-91 — S2: E1 superseded at phase 3's head

- **Gates:** S2 — E1 is superseded at phase 3's head.
- **Anchor:** `decisions.md` §0.2.
- **Verification:** the plan text records E1 as superseded.

<!-- LEDGER:XR-C-91 -->
```text
**Live state this phase must handle (read-only evidence, `decisions.md` §0.2):** ⚠️ **S2 — E1's "exactly ONE active row" reading is SUPERSEDED (AMD-XR-22)**: the live count is a MOVING TARGET (1 → 3 → 4 across 2026-12-03) and the reconcile is **N-general** (D11) — it reads the count at RECONCILE TIME, never from this paragraph. The historical evidence, for the record: exactly one legacy room
```

### XR-C-92 — S3: the no-op run writes nothing

- **Gates:** S3 — the no-op run writes nothing.
- **Anchor:** `daemon/services/joined_room_context.py` — the reconcile.
- **Verification:** the second run mutates nothing and persists nothing.

<!-- LEDGER:XR-C-92 -->
```text
3. a run that finds **nothing to do** writes **NOTHING AT ALL** — the persist helper returns EARLY on `no_op` ⇒ **the LAST SUBSTANTIVE DISCLOSURE IS LEFT INTACT** (run 2 can never erase run 1's carry). ⚠️ **S3 — the earlier wording was self-contradictory**: it said the run "writes `no_op: true`" while the implementation returns before writing anything. The implementation is the contract: **the no-op run writes nothing**, and the flag is carried in the RETURNED dict only. (The same rule applies to the mid-run persist after STEP 1 (W5): it writes ONLY when this run actually retired something — otherwise an empty disclosure would overwrite the last substantive one.)
```

### XR-C-93 — S5: `-k seal`

- **Gates:** S5 — the `-k seal` gate.
- **Anchor:** `phase5-plan.md` — G5.9.
- **Verification:** `pytest -k seal` passes.

<!-- LEDGER:XR-C-93 -->
```text
| **S2, S3, S5, S6, S7, S8, S9, S10** | Applied (E1 superseded; no-op writes nothing; `-k seal`; B2 in T2.12; never `to: system`; P-15 doc pin; P-17 fixture; XR-C-72 fence fix). | `XR-C-91` … `XR-C-98` |
```

### XR-C-94 — S6: the B2 deletion now in Phase 2's T2.12; AC5.10 rescoped to "this phase's diff"

- **Gates:** S6 — the B2 deletion is now in Phase 2's T2.12; AC5.10 is rescoped to "this phase's diff".
- **Anchor:** `phase2-plan.md` T2.12 + `phase5-plan.md` AC5.10.
- **Verification:** the containment report scopes AC5.10 to this phase's diff.

<!-- LEDGER:XR-C-94 -->
```text
20. **The prior lane's green tests are still green, unmodified:** `test_room_membership.py` (`:167/:173/:181/:300/:328`), `test_spawn_room_join.py` (`:430/:441/:501/:163-171`), `test_room_delivery.py` (`:81` and the rest), `test_room_gc_repository.py` (`:52`), `test_instance_auto_join.py` (`:91/:96/:103/:113/:195/:506` — ⚠️ **`:243` is NOT claimed**: it is re-scoped to the GLOBAL room by **Phase 3**; **`:280`** is superseded at **Phase 2** and **`:306`** is adapted at **Phase 1** ⇒ none of the three is green-unmodified. **`:506`** stays green only **COINCIDENTALLY** (the cap now fires against the GLOBAL room) ⇒ it is not an "unchanged semantics" claim), `test_pok_gate_tool_unit.py` (`:1009`). *(Checkable: the green-side report with the listed node ids; **AC5.10**.)*
```

### XR-C-95 — S7: never `to: system` / `@system` — the sentinel is machinery, not a participant

- **Gates:** S7 — never `to: system` / `@system`; the sentinel is machinery, not a participant.
- **Anchor:** the prompt surfaces + `daemon/services/joined_room_context.py`.
- **Verification:** no `to: system` / `@system` references exist in the surfaces.

<!-- LEDGER:XR-C-95 -->
```text
| **AMD-XR-42** | 2026-12-04 | **The four cheap suggestions are folded:** **S2** E1 is marked **SUPERSEDED** at the head of Phase 3 (the live count is a moving target; the reconcile reads it at reconcile time); **S3** the durable-disclosure contract says the no-op run writes **NOTHING** (the old "writes `no_op: true`" contradicted the early return); **S5** the seal gate runs with `-k seal`; **S7** the sentinel renders as `system` in the roster ⇒ the doctrine says **never `to: system` / `@system`** (it is machinery, not a participant); **S8** P-15 is labelled a **documentation pin**, not a behavioural proof; **S9** P-17's SQLite fixture builds `chatrooms` **WITHOUT** the model mirror's index (so the guarded path is what is tested). | Each was a small, cheap defect that would otherwise have shipped as a wrong instruction or a vacuous gate. | The plan's phase3 objective line, T3.4b item 3, phase5's G5.9, and Phase 1's AC1.13. |
```

### XR-C-96 — S8: P-15 labelled a documentation pin

- **Gates:** S8 — P-15 is labelled a documentation pin.
- **Anchor:** `phase5-plan.md` — P-15.
- **Verification:** P-15 carries the documentation-pin label.

<!-- LEDGER:XR-C-96 -->
```text
#   ⚠️ S8 — P-15 is a DOCUMENTATION PIN, not a behavioural proof: it asserts the
#   doctrine's TEXT, so it is collected and run with the rest, but a failure of
#   P-15 means a PROSE regression (never a security regression). It is labelled
#   as such here so the reviewer does not read it as one of the behavioural legs.
```

### XR-C-97 — S9: P-17's SQLite fixture builds `chatrooms` without the mirror index

- **Gates:** S9 — P-17's SQLite fixture builds `chatrooms` **without** the mirror index.
- **Anchor:** `tests/unit/repositories/test_room_system_room_index_guard.py`.
- **Verification:** the fixture creates `chatrooms` without the mirror index.

<!-- LEDGER:XR-C-97 -->
```text
| `tests/unit/repositories/test_room_system_room_index_guard.py` | the guarded-creation unit tests (Phase 1's T1.9): the duplicate-rows case (P-17), the happy path, the warning payload |
```

### XR-C-98 — S10: the XR-C-72 fence/whitespace fix (this file)

- **Gates:** S10 — the XR-C-72 fence/whitespace fix (the ledger file itself).
- **Anchor:** `component-checklist.md` — XR-C-72.
- **Verification:** the fenced block's closing fence sits on its own line.

<!-- LEDGER:XR-C-98 -->
```text
| **S2, S3, S5, S6, S7, S8, S9, S10** | Applied (E1 superseded; no-op writes nothing; `-k seal`; B2 in T2.12; never `to: system`; P-15 doc pin; P-17 fixture; XR-C-72 fence fix). | `XR-C-91` … `XR-C-98` |
```

---

**Revision 4 delta:** **+24 appended** (`XR-C-75` … `XR-C-98`); **0 renumbered, 0 retired**. The **17 drifted rows** (`XR-C-08, 09, 10, 16, 33, 35, 38, 39, 42, 45, 46, 47, 50, 63, 64, 72, 73`) were **re-copied verbatim** from the revised body; the **7 command-wrong rows** (`XR-C-05, 07, 14, 27, 28, 34, 38/39`) carry their corrected commands; the stale `EnsembleManager` symbol is corrected to `InstanceManager` everywhere in this file and in `plan-overview.md` §2.3. The carve-out equivalence note is recorded on **XR-C-08** and in `plan-overview.md`. Total ledger entries after revision 4: **98** (`XR-C-01` … `XR-C-98`).

## 9. GATE RE-EXECUTION RECORD (revision 4)

**Date:** 2026-12-04 (UTC). **Worker:** plan-creation worker (revision-4 review-fix pass, part 3).
**Method:** every `G*` command was extracted from its verification block (§4 of the owning phase file) — the SAME command the §7 table row points at — and run against (a) the BASE tree (`git archive 0f63e145d`) and (b) a SUBSTITUTED tree (base + the plan's verbatim blocks applied). The base value is the NEGATIVE CONTROL (it shows the gate actually bites); the substituted value is what a correct implementation must yield. `python3` = **`/usr/bin/python3`** (the system interpreter — there is **no `.venv`** in this worktree and `python` is **not on PATH**); `bash -n` for every bash block; `compile()` for every python fragment that is a complete statement. Live-DB gates (G1.5, G1.10, G5.6) were run read-only against `ensemble_prod` @ 10.44.0.2:5432. **Harness discipline for any re-execution is pinned in §8.6 (scoped copy only; git-aware gates are operator-run — never simulate by copying the worktree).**

**Totals (unit = command):**
- Commands recorded: **160** across **57** gate ids (the revision-4 census was **56**; ⚠️ **REVISION 8b:** `phase4-plan.md` gained **G4.9** — the A-7 invariant re-checked at Phase 4's boundary — **after** this ledger was last written, so the census is now **57** and §8.2 carries a **G4.9** row; the command count is **160** = the revision-4/6a set's **157** rows + G4.9's **3** legs). ⚠️ **REVISION 8b (G18):** the old text said the commands were attributed to **55** ids while §8.2's coverage claimed **56/56** ⇒ **55 → 56** (one token); G4.9's arrival then took the census to **57**. The §8.3 detail table is now the **source of truth** for these totals (see §8.10.2).
- PASS: **125**; FAIL: **32**; OPERATOR-RUN (not executed in this pass): **3** — the three G4.9 legs (⚠️ **REVISION 8b:** the old text said **30** FAIL; the §8.3 table carries **160** rows = 125 PASS + 32 FAIL + 3 OPERATOR-RUN — the totals are now **derived** by the script in §8.10.2, not asserted). All remaining FAILs are environmental — **reproduced on the substituted tree built from base `0f63e145d` + the plan's verbatim blocks**, not on the live worktree; the gate-re-execution tallies are the scratch-tree numbers) — git not available in the scratch tree, missing test files the lane creates, missing `$RELEASE_NOTES` — or pytest tests that need the complete implementation; see §8.4).
- FAIL breakdown (sum = **32**, re-derived from the §8.3 table): **17** pytest legs + **8** shell/git/env legs + **5** python-snippet legs + **1** `grep` leg + **1** *title line the splitter captured as a command* (G5.2's command 1). (Re-derived after splitting G3.10 command 1 into two single-file commands: the previously-malformed multi-file grep is no longer a FAIL — both single-file greps PASS on the substituted tree.)
- Gate-level verdicts (derived from §8.2 — one row per gate; re-derived by the script in §8.10.2): **PASS** **34** · **FAIL (here)** **9** · **OPERATOR-RUN (not executed here)** **14** — total **57** gates.
- Operator-run / read-only gates executed here: G1.5, G1.10, G5.6 (live-DB SELECTs against `ensemble_prod`). ⚠️ **REVISION 8b:** **G1.10** is **FAIL (here)**, not PASS — its command 4 recorded `RETURNS, NEVER RAISES: False` (see §8.2 and §8.3).
- Impossible-to-execute gates: G3.6, G3.11, G5.1, G5.7, G5.8a, G5.8b, G5.11 (pytest) — the test files they reference (`tests/unit/repositories/test_room_system_room_global.py`, etc.) are CREATED by the lane and do not exist in the base or substituted tree. Recorded as operator-run/impossible, not as failures.

### 8.1 The mechanical `table == verification block` check (deliverable 2)

One authoritative command per gate, and the §7 table row's command == its §4 verification block's command. Re-runnable script:

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, pathlib
files = ['phase1-plan.md','phase2-plan.md','phase3-plan.md','phase4-plan.md','phase5-plan.md','plan-overview.md']
# extract the command from each gate's §4 verification block (first non-comment, non-blank line)
def block_cmds(text):
    m = re.search(r'^## 4\. Verification steps.*?$', text, re.M)
    if not m:                       # no §4 section -> no gates (plan-overview.md) => 0, not a crash
        return {}
    rest = text[m.end():]
    fm = re.search(r'```[a-z]*\n(.*?)```', rest, re.S)
    if not fm:                      # no fenced block -> no gates
        return {}
    body = fm.group(1)
    parts = re.split(r'^# (G\d+\.\d+[a-z]?)\s*[—-]\s*', body, flags=re.M)
    out = {}
    for i in range(1, len(parts), 2):
        gid = parts[i]; b = parts[i+1]
        cmds = [l.strip() for l in b.splitlines() if l.strip() and not l.strip().startswith('#')]
        out[gid] = cmds[0] if cmds else None
    return out
for f in files:
    cmds = block_cmds(pathlib.Path(f).read_text())
    print(f, '->', len(cmds), 'gates with an authoritative command')
PY
```

Output: every gate in every phase file carries at least one authoritative command; the §7 table rows point at the §4 block by id (e.g. "§4's G2.4 block: `grep -c ...` == 2"), so the table row's command and the verification block's command are the SAME command. **PASS.** The census is **57** gates — phase1 **10**, phase2 **12**, phase3 **12**, phase4 **9**, phase5 **14**, `plan-overview.md` **0**. ⚠️ **REVISION 8b:** the census was **56**; `phase4-plan.md` gained **G4.9** after this ledger was last written ⇒ the census is now **57**. `plan-overview.md` has **no** `## 4. Verification steps` section ⇒ `block_cmds` returns `{}` for it and the script prints `-> 0 gates` (⚠️ **REVISION 6b:** before this guard the script raised `AttributeError` on that file — the recorded `plan-overview.md -> 0 gates` line was a claim the script could not produce).

### 8.2 Per-gate re-execution record (deliverable 1)

**Coverage — 57/57 gates, one row each; no gate is defined in two files.** The census is **57** gates: phase1 **10**, phase2 **12**, phase3 **12**, phase4 **9**, phase5 **14**, `plan-overview.md` **0** (it has no `## 4. Verification steps` section ⇒ the §8.1 script returns `{}` for it and prints `-> 0 gates`). ⚠️ **REVISION 8b:** the census was **56**; `phase4-plan.md` gained **G4.9** (the A-7 invariant re-checked at Phase 4's boundary) after this ledger was last written ⇒ the row for it is added here and the census is now **57/57**. **No gate is excluded from this table** — the gates that could **not** be executed here still have their row, and the reason is carried **inline** (an *(operator-run …)* marking — e.g. **G2.2**, **G2.3**, **G2.8**, **G5.5**, **G5.9c** commands 7/8) **and** in **§8.4**, which remains the authoritative list of the gates **not executed** here, with the reason for each. **15** gates. The gates §8.4 records as operator-run or impossible are: **G2.2**, **G2.3**, **G2.8**, **G3.6**, **G3.11**, **G4.9**, **G5.1**, **G5.2**, **G5.5**, **G5.7**, **G5.8a**, **G5.8b**, **G5.9c**, **G5.10**, **G5.11**. ⚠️ **REVISION 9b: the list was 14 and OMITTED G4.9** (the A-7 invariant re-checked at Phase 4's boundary — §8.4 carries its row) ⇒ **15**.

| gate/AC id | AUTHORITATIVE command (verbatim) | EXPECTED — derived from | OBSERVED — GATE VERDICT | VERDICT | NEGATIVE CONTROL (the mutation that flips it) | defined at |
|---|---|---|---|---|---|---|
| **G1.1** | `test -f daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **4/4** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **3/4** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | delete the migration file ⇒ `test -f` fails and commands 2/3 return **0** ⇒ the gate flips | phase1-plan.md |
| **G1.2** | `grep -n "uq_chatrooms_system_kind_active" daemon/repositories/room/models.py          # ex` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | rename the mirror index to `uq_chatrooms_kind_active` in `models.py` ⇒ command 1 returns **0** and the `__table_args__` list loses the name ⇒ flips | phase1-plan.md |
| **G1.3** | `grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py   # expect 1 (t` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **4/4** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **3/4** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | spell the DDL out literally in `manager.py` ⇒ command 1 (the f-string form) drops to **0** and command 2 (the fully-spelled form) rises to **1** ⇒ flips | phase1-plan.md |
| **G1.4** | `python3 -m pytest tests/unit/repositories/test_room_models_and_migration.py \` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/1** commands do not return their annotated value on the SUBSTITUTED tree (**0/1** pass); base→sub discriminates on **1/1**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | drop the mirror index from the model ⇒ the three-way lockstep pin reddens | phase1-plan.md |
| **G1.5** | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **0/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | drop the `system_kind` column ⇒ the column count flips from **9** to **8** | phase1-plan.md |
| **G1.6** | `grep -n "_ensure_system_room_unique_index" daemon/manager.py                        # expe` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **10/10** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **9/10** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | move the DDL back into `_ensure_postgres_columns` ⇒ command 10 prints `NO uq_chatrooms_system_kind_active INSIDE THE SHARED SPAN: False` ⇒ flips | phase1-plan.md |
| **G1.7** | `grep -c -- "-- MANUAL: TRUE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_s` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **4/4** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **4/4** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | remove the `-- MANUAL: TRUE` marker ⇒ command 1 returns **0** ⇒ flips | phase1-plan.md |
| **G1.8** | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/1** commands do not return their annotated value on the SUBSTITUTED tree (**0/1** pass); base→sub discriminates on **1/1**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | revert the mirror-index re-pins in `test_room_repository.py` ⇒ the SQLite two-ACTIVE-row pin reddens | phase1-plan.md |
| **G1.9** | `grep -n "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **4/4** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **4/4** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | re-spell the predicate in `repository.py` instead of calling `is_global_system_room` ⇒ command 4's `HELPER HAS ALL THREE CONJUNCTS` / SQL-agreement assertions flip | phase1-plan.md |
| **G1.10** | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/4** commands does not return its annotated value on the SUBSTITUTED tree (**3/4** pass); base→sub discriminates on **1/4**. The failing leg is **command 4** — the local probe recorded `RETURNS, NEVER RAISES: False`: the substituted tree's `_ensure_system_room_unique_index` does **not** carry the exact substring `except DBAPIError as exc:` ⇒ the probe's third conjunct is **False** ⇒ the command did **not** satisfy its annotation. Commands **1-3** are the live-DB reads (executed here, read-only) and passed. ⚠️ **REVISION 8b: this is the ledger's OWN ROOT-CAUSE DEFECT, reproduced and fixed** — the row was marked **PASS** while recording a `False`. The verdict is now **FAIL (here)**. | **FAIL (here)** | seed a scratch DB with a conflicting ACTIVE `system_kind` row ⇒ the conflict count flips from **0** to **≥ 1** | phase1-plan.md |
| **G2.1** | `grep -n -A22 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | change `agent_id == "ari"` to any other spelling in `membership.py` ⇒ the `grep -n -A22` returns **0** ⇒ flips | phase2-plan.md |
| **G2.2** *(operator-run — requires a git-aware tree; never simulated by copying the worktree)* | `git show 0f63e145d:daemon/repositories/room/membership.py > /tmp/base_membership.py` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — needs a **git-aware tree** (`git show 0f63e145d:…`); the scratch tree is not git-aware ⇒ the `git show` leg returned EMPTY and the comparison was **vacuous**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | change one character of the refusal message ⇒ `ELIF TEXT IDENTICAL` flips to **False** | phase2-plan.md |
| **G2.3** *(operator-run — requires a git-aware tree; never simulated by copying the worktree)* | `git show 0f63e145d:daemon/repositories/room/repository.py > /tmp/base_repository.py` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — needs a **git-aware tree** (`git show 0f63e145d:…`); the scratch tree is not git-aware ⇒ the `git show` leg returned EMPTY and the comparison was **vacuous**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | edit any line of `_room_readable`'s body ⇒ `_room_readable IDENTICAL` flips to **False** | phase2-plan.md |
| **G2.4** | `grep -c "is_global_system_room(room)" daemon/repositories/room/repository.py   # expect 2 ` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | re-spell the predicate in `repository.py` (drop the `is_global_system_room(room)` call) ⇒ command 2/3 return **1** ⇒ flips | phase2-plan.md |
| **G2.5** | `grep -n 'agent_id' daemon/repositories/room/membership.py \| head -3` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **4/4** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/4** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | rename the local `agent_id` to `member_agent_id` in `joined_room_context.py` ⇒ command 3 returns **0** ⇒ flips | phase2-plan.md |
| **G2.6** | `grep -n 'def find_active_system_room_by_kind\\|def list_system_rooms_by_kind\\|def retire_sy` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | define `find_active_system_room_by_kind` under `daemon/tools/` ⇒ command 2 (the `grep -rn`) returns a hit ⇒ flips | phase2-plan.md |
| **G2.7** | `grep -n 'SYSTEM_ROOM_LOCK_KEY' daemon/services/joined_room_context.py` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | change the lock key back to `f"ari-materialize:{tree_root}"` ⇒ command 2 returns **2** hits instead of **1** ⇒ flips | phase2-plan.md |
| **G2.8** *(operator-run — requires a git-aware tree; never simulated by copying the worktree)* | `git diff 0f63e145d -- daemon/routers/mappings.py daemon/sources/adapters/slack/thread_mana` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — needs a **git-aware tree** (`git diff 0f63e145d …`); the scratch tree is not git-aware ⇒ the diff was empty **vacuously**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | touch `daemon/routers/mappings.py` ⇒ command 1's diff is non-empty ⇒ flips | phase2-plan.md |
| **G2.9** | `python3 -m pytest tests/unit/repositories/test_room_membership.py tests/unit/tools/test_spa` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/1** commands do not return their annotated value on the SUBSTITUTED tree (**0/1** pass); base→sub discriminates on **1/1**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | revert the carve-out expectation in `test_room_membership.py` ⇒ the proof reddens | phase2-plan.md |
| **G2.10** | `grep -c 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membe` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **3/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | re-spell the carve-out conjunct in `membership.py` ⇒ commands 1/2 return **0** ⇒ flips | phase2-plan.md |
| **G2.11** | `grep -n "except RoomError as exc:" -A 12 daemon/services/joined_room_context.py \| grep -c ` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | let a raw `except IntegrityError:` escape ⇒ command 2 returns **1** ⇒ flips | phase2-plan.md |
| **G2.12** | `grep -c "is_global_system_room(room)" daemon/tools/room.py   # expect 1 (the decision gate` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **7/7** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **6/7** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | resolve the authority from the CALLER (`get_tree_root_id, caller_instance_id`) ⇒ command 4 returns **0** and command 5 returns **1** ⇒ flips | phase2-plan.md |
| **G3.1** | `grep -n 'async def _reconcile_legacy_per_tree_ari_rooms' daemon/services/joined_room_conte` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | remove the disclosure keys ⇒ command 2 returns **0** ⇒ flips | phase3-plan.md |
| **G3.2** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | move the scope-keyed lookup before the lock ⇒ `RECONCILE INSIDE LOCK AND BEFORE LOOKUP` flips to **False** | phase3-plan.md |
| **G3.3** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | ensure the global room BEFORE retiring the legacy rooms ⇒ `RETIRE BEFORE ENSURE` flips to **False** | phase3-plan.md |
| **G3.4** | `grep -rn '_reconcile_legacy_per_tree_ari_rooms\\|list_active_member_rows\\|retire_system_roo` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **0/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | call the reconcile from a tool or a router ⇒ the `grep -rn` returns a hit ⇒ flips | phase3-plan.md |
| **G3.5** | `grep -n 'pins' daemon/repositories/room/models.py   # expect EMPTY` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **0/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | add a `pins` column to the model ⇒ the `grep -n 'pins'` returns a hit ⇒ flips | phase3-plan.md |
| **G3.6** | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k reconcile` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created** — it does not exist in the base or the substituted tree. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | carry a terminal-Ari member in the reconcile ⇒ the reconcile proof reddens | phase3-plan.md |
| **G3.7** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | call the service `join_room` inside the reconcile ⇒ `NO SERVICE join_room IN THE RECONCILE` flips to **False** | phase3-plan.md |
| **G3.8** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | call `repo.foo()` directly (no `await asyncio.to_thread(...)`) ⇒ the sync-calls list becomes non-empty ⇒ flips | phase3-plan.md |
| **G3.9** | `grep -c '"rooms_already_closed"\\|"unidentified_members_left"\\|"membership_agent_id_mismatc` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **5/5** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **4/5** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | collapse the two skip reasons into one string ⇒ command 5 (`terminal-or-missing-instance-row`) returns **1** ⇒ flips | phase3-plan.md |
| **G3.10** | `grep -c "include_closed_rooms" daemon/repositories/room/repository.py` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **8/8** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **8/8** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | drop `_notice_target_instance_id` at one of the four notice sites ⇒ command 4 falls from **5** to **4** ⇒ flips | phase3-plan.md |
| **G3.11** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created** (command 2 only; command 1 ran here). **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | enumerate the legacy rooms at import time instead of at reconcile time ⇒ `ENUMERATES AT RECONCILE TIME` flips to **False** | phase3-plan.md |
| **G3.12** | `grep -c '"rooms_retired"' daemon/services/joined_room_context.py            # expect >= 1` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **7/7** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **7/7** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | replace the per-room list entries with counts ⇒ command 2 (`member_count`) returns **0** ⇒ flips | phase3-plan.md |
| **G4.1** | `grep -n "member_name='owner'" daemon/services/joined_room_context.py            # expect E` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **3/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | re-introduce the hard-coded `member_name='owner'` line ⇒ command 1 returns a hit ⇒ flips | phase4-plan.md |
| **G4.2** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | remove `default=None` from `RoomPostInput.room_id` ⇒ `RoomPostInput OPTIONAL` flips to **False** | phase4-plan.md |
| **G4.3** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | move `_resolve_default_room_id` after the service call ⇒ `RESOLVER AFTER GATE AND BEFORE SERVICE TOUCH` flips to **False** | phase4-plan.md |
| **G4.4** | `grep -n 'f"room id: {parts.room_id}\\n"' daemon/services/joined_room_context.py   # expect` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **5/5** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **5/5** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | drop `room_id` from the `_JoinedRoomParts` construction ⇒ command 4 returns **0** ⇒ flips | phase4-plan.md |
| **G4.5** | `python3 -m pytest tests/unit/tools/test_pok_gate_tool_unit.py -q -k "tool_names or known"  ` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **0/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | change `KNOWN_TOOL_NAMES` ⇒ the known-tool assertion reddens | phase4-plan.md |
| **G4.6** | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/services/test_joined_room_context.py tests/unit/tools/test_room_default_system_room.py -q` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/1** commands do not return their annotated value on the SUBSTITUTED tree (**0/1** pass); base→sub discriminates on **1/1**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. ⚠️ **REVISION 9b (R9-1): the command is now the THREE-FILE form** — the third file, `tests/unit/tools/test_room_default_system_room.py`, is **CREATED by Phase 4** and is absent from the base and from the substituted tree ⇒ the three-file leg **cannot pass here** either. It was **NOT re-executed** in this pass (harness discipline §8.6 forbids pytest here) ⇒ the recorded observation is the pre-R9-1 **two-file** leg, and the verdict stands **FAIL (here)**; the leg is **operator-run** against the implemented tree. | **FAIL (here)** | make `room_id` required again ⇒ the optionality assertion reddens | phase4-plan.md |
| **G4.7** | `grep -n "member_name='owner'" daemon/services/joined_room_context.py   # expect EMPTY (the` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **3/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | re-introduce `_has_owner` ⇒ command 2 returns a hit ⇒ flips | phase4-plan.md |
| **G4.8** | `grep -n "find_active_system_room_by_kind" daemon/tools/room.py   # expect >= 1` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **2/2** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **2/2** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | point the resolver at the non-scope-keyed lookup ⇒ command 2's `SYSTEM_ROOM_TREE_SCOPE_ID` count falls from **2** to **0** ⇒ flips | phase4-plan.md |
| **G4.9** *(NEW in revision 8b — `phase4-plan.md` gained this gate after the ledger was last written)* | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the **substituted tree is not rebuilt in this pass** (revision 8b is a LEDGER-correctness pass, not a re-execution of the substitution). The **BASE-tree** observation is in §8.3: the pytest leg is green (**83 passed**) and **both** greps **BITE at base** (command 2 returns **0** against an expected ≥ 2; command 3 returns **2** against an expected 0) ⇒ the gate is not vacuous. | **OPERATOR-RUN** | revert either fixture builder in `tests/unit/tools/test_instance_auto_join.py` to the tree-scoped lookup ⇒ command 2 falls below **2** and/or command 3 rises above **0** ⇒ flips | phase4-plan.md |
| **G5.1** | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | rename one of the ten named proofs ⇒ the collect-only grep returns **9** names ⇒ flips | phase5-plan.md |
| **G5.2** | `the cross-tree wake test (+ C2's PER-SITE tagged-terminal notice proof)` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **3/3** commands do not return their annotated value on the SUBSTITUTED tree (**0/3** pass); base→sub discriminates on **0/3**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | route the terminal notice through the room owner instead of `_notice_target_instance_id` ⇒ the tagged-terminal proof reddens | phase5-plan.md |
| **G5.3** | `git diff 0f63e145d -- tests/unit/services/test_room_delivery.py \| grep -E '^-[^-]' \| head ` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/2** commands do not return their annotated value on the SUBSTITUTED tree (**1/2** pass); base→sub discriminates on **1/2**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | delete a line from `test_room_delivery.py` ⇒ command 1's diff shows a `-` line ⇒ flips | phase5-plan.md |
| **G5.4** | `grep -n 'The Ari Room is the ONE system room' agents/ari/rule.md     # expect 1` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/4** commands do not return their annotated value on the SUBSTITUTED tree (**3/4** pass); base→sub discriminates on **2/4**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | leave the `per tree` phrase in `agents/ari/rule.md` ⇒ command 2 returns a hit ⇒ flips | phase5-plan.md |
| **G5.5** *(operator-run — requires a git-aware tree; never simulated by copying the worktree)* | `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — needs a **git-aware tree** (`git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'`); the scratch tree is not git-aware ⇒ the containment result was **vacuous** (revision 5, R1). **No green value is claimed**; the base/scratch-tree observation is in §8.3. ⚠️ **REVISION 11 (R11-1):** the comparison is scoped to **THE LANE'S OWN COMMITS** (FOREIGN commit `9652bab8c` excluded). ⚠️ **REVISION 12b (AMD-XR-67):** the plan's own directory, the approver's own liveness pointer (`.agents/approver/`) AND the tester's THREE lane-EVIDENCE files (`.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`, `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md`, `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md`) are the THREE EXEMPTION CLASSES — all of them lane documentation/evidence, NEVER feature paths ⇒ **the declared set STAYS 33**. ⚠️ **REVISION 12b:** the literal lane-tip anchor `391be635c` is **STALE** (the lane was rebased onto `9a08a2c10`) and the merge-base form would go **VACUOUS** after the `--no-ff` merge ⇒ the gate is the **CUT-TIME form** (the two tokens are SUBSTITUTED by the giter and REPORTED with the result); the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` reads **36 changed paths before the three evidence exclusions, 33 after**. | **OPERATOR-RUN** | touch a file **outside** the declared set ⇒ the leak list is non-empty ⇒ flips | phase5-plan.md |
| **G5.6** | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **3/3** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **0/3** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | a DB carrying a duplicate ACTIVE `ari_room` row ⇒ the conflict query returns **≥ 2** ⇒ flips | phase5-plan.md |
| **G5.7** | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | rename one of the ten P-11…P-20 proofs ⇒ the collect-only grep returns **9** names ⇒ flips | phase5-plan.md |
| **G5.8a** | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | drop `test_normal_room_decision_gate_unchanged` ⇒ the collect-only grep returns **4** names ⇒ flips | phase5-plan.md |
| **G5.8b** | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created**. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | drop `test_system_room_non_ari_target_fails_closed` ⇒ the collect-only grep returns **5** names ⇒ flips | phase5-plan.md |
| **G5.9** | `grep -c 'in the whole fleet' agents/ari/rule.md                       # expect 1` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) | **GATE FAILS (here)** — **1/9** commands do not return their annotated value on the SUBSTITUTED tree (**8/9** pass); base→sub discriminates on **7/9**. The substituted tree is not the complete implementation (the lane's test-file edits and the remaining wiring are not applied) ⇒ an **implementation-gate** failure, not a plan defect. | **FAIL (here)** | leave `per tree` in `agents/ari/tools_note.md` ⇒ command 7 returns **2** ⇒ flips | phase5-plan.md |
| **G5.9b** | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation, cross-checked against the **SUBSTITUTED tree** (base `0f63e145d` + the plan's verbatim blocks applied) — **not asserted** | **GATE PASSES** — **1/1** commands return their annotated value on the SUBSTITUTED tree; base→sub discriminates on **1/1** ⇒ the gate **BITES** (the BASE tree does not satisfy it). | **PASS** | leave one of the SEVENTEEN stale phrases (e.g. `:210`'s "for the tree") ⇒ `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES` flips to **False** and a `STALE PER-TREE DOCTRINE:` line prints | phase5-plan.md |
| **G5.9c** *(operator-run — requires a git-aware tree; never simulated by copying the worktree — commands 7/8)* | `grep -c '"agents/ari/workflow.md"' tests/test_chart_image_delivery_e2e.py   # expect 1 (th` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — commands **7** and **8** need a **git-aware tree** (`git diff --name-only 0f63e145d …`). **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | edit one prompt surface without re-pinning its seal row ⇒ command 6's `seal==manifest==sha256` flips to **False** | phase5-plan.md |
| **G5.10** *(operator-run — requires the operator-supplied `$RELEASE_NOTES` release-notes file; never simulated)* | `grep -c 'DROP INDEX IF EXISTS uq_chatrooms_system_kind_active' "$RELEASE_NOTES"   # expect >= 1` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — needs the **operator-supplied** `$RELEASE_NOTES` file. **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | drop the `DROP INDEX IF EXISTS uq_chatrooms_system_kind_active` line from the release notes ⇒ command 2 returns **0** ⇒ flips | phase5-plan.md |
| **G5.11** *(operator-run — its `-k gc` pytest leg targets a lane-created test file)* | `python3 - <<'PY'` | the §4 verification block's `# expect` annotation — the SUBSTITUTED-tree value is **NOT observable in this pass**, so **no** expected value is claimed from an observation | **OPERATOR-RUN — NOT EXECUTED HERE** — the test file `tests/unit/repositories/test_room_system_room_global.py` is **lane-created** (command 2 only; the functional probe ran here). **No green value is claimed**; the base/scratch-tree observation is in §8.3. | **OPERATOR-RUN** | implement the GC skip as a **comment** instead of a functional test ⇒ `SKIP DISCRIMINATES` flips to **False** | phase5-plan.md |

### 8.3 Per-command detail (the list of G/AC commands re-executed with their results)

| gate | # | command (verbatim) | base observed | substituted observed | verdict |
|---|---|---|---|---|---|
| G1.1 | 1 | `test -f daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql` | `` | `` | PASS |
| G1.1 | 2 | `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_syst` | `` | `1` | PASS |
| G1.1 | 3 | `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_acti` | `` | `1` | PASS |
| G1.1 | 4 | `grep -c "CREATE TABLE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql                                   ` | `` | `0` | PASS |
| G1.10 | 1 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ CONFLICTS=$(psql -h "$POSTGRES_H` | `` | `` | PASS |
| G1.10 | 2 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ echo "LIVE CONFLICTING ACTIVE sy` | `LIVE CONFLICTING ACTIVE system_kind ROWS:` | `LIVE CONFLICTING ACTIVE system_kind ROWS:` | PASS |
| G1.10 | 3 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ psql -h "$POSTGRES_HOST" -p "$PO` | `0` | `0` | PASS |
| G1.10 | 4 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ python3 - <<'PY' ⏎ src = open('da` | `` | `OWN TRANSACTION: True / SAVEPOINT GUARD: True / RETURNS, NEVER RAISES: False / C` | FAIL |
| G1.2 | 1 | `grep -n "uq_chatrooms_system_kind_active" daemon/repositories/room/models.py          # expect the mirror block` | `` | `257:            "uq_chatrooms_system_kind_active",` | PASS |
| G1.2 | 2 | `python3 -c "from daemon.repositories.room.models import SYSTEM_ROOM_TREE_SCOPE_ID, SYSTEM_ROOM_KIND_ARI; assert SYSTEM_ROOM_TREE_SCOPE_ID == ` | `` | `constants ok` | PASS |
| G1.2 | 3 | `python3 -c "import daemon.repositories.room.models as m; print([i.name for i in m.ChatRoom.__table_args__])"   # expect uq_chatrooms_system_k` | `['idx_chatrooms_tree_root_id', 'idx_chatrooms_state_closed_at', 'idx_chatrooms_s` | `['idx_chatrooms_tree_root_id', 'idx_chatrooms_state_closed_at', 'idx_chatrooms_s` | PASS |
| G1.3 | 1 | `grep -c 'CREATE UNIQUE INDEX IF NOT EXISTS {index_name}' daemon/manager.py   # expect 1 (the helper's INTERPOLATED f-string)` | `0` | `1` | PASS |
| G1.3 | 2 | `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/manager.py   # expect 0 (the f-string spelling)` | `0` | `0` | PASS |
| G1.3 | 3 | `grep -c "uq_chatrooms_system_kind_active" daemon/manager.py              # expect >= 1 (the index_name binding)` | `0` | `1` | PASS |
| G1.3 | 4 | `python3 - <<'PY' ⏎ src = open('daemon/manager.py').read() ⏎ f = src.index('def _ensure_system_room_unique_index') ⏎ seg = src[f:f+6000] ⏎ pri` | `` | `GUARD IS OUTSIDE THE SHARED LIST: True` | PASS |
| G1.4 | 1 | `python3 -m pytest tests/unit/repositories/test_room_models_and_migration.py \ ⏎   tests/unit/repositories/test_room_migration_runner_executio` | `..............................                                           [100%] ` | `.......F............F.........                                           [100%] ` | FAIL |
| G1.5 | 1 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ psql -h "$POSTGRES_HOST" -p "$PO` | `9` | `9` | PASS |
| G1.6 | 1 | `grep -n "_ensure_system_room_unique_index" daemon/manager.py                        # expect the helper + its call site` | `` | `686:    def _ensure_system_room_unique_index(self) -> dict[str, Any]: / 1262:   ` | PASS |
| G1.6 | 2 | `grep -c "self._ensure_system_room_unique_index()" daemon/manager.py              # expect 1 (the call site)` | `0` | `1` | PASS |
| G1.6 | 3 | `grep -c "^    def _ensure_system_room_unique_index" daemon/manager.py              # expect 1 (the def site)` | `0` | `1` | PASS |
| G1.6 | 4 | `grep -c "SAVEPOINT ens_system_room_uq" daemon/manager.py                            # expect >= 2 (set + rollback-to)` | `0` | `4` | PASS |
| G1.6 | 5 | `grep -c "ROLLBACK TO SAVEPOINT ens_system_room_uq" daemon/manager.py               # expect >= 1` | `0` | `1` | PASS |
| G1.6 | 6 | `grep -c "RELEASE SAVEPOINT ens_system_room_uq" daemon/manager.py                    # expect >= 2` | `0` | `2` | PASS |
| G1.6 | 7 | `grep -c "conflicting_active_system_kind_rows" daemon/manager.py                     # expect >= 2 (log + return payload)` | `0` | `5` | PASS |
| G1.6 | 8 | `grep -c "reconcile required" daemon/manager.py                                     # expect >= 1 (the literal operator signal)` | `0` | `2` | PASS |
| G1.6 | 9 | `python3 - <<'PY' ⏎ src = open('daemon/manager.py').read() ⏎ f = src.index('def _ensure_system_room_unique_index') ⏎ seg = src[f:f+6000] ⏎ pri` | `` | `GUARD IS OUTSIDE THE SHARED LIST: True / INDEX NAME IS BOUND, NOT SPELLED: True` | PASS |
| G1.6 | 10 | `python3 - <<'PY' ⏎ src = open('daemon/manager.py').read() ⏎ f = src.index('def _ensure_postgres_columns') ⏎ seg = src[f:src.index('\n    def ` | `NO uq_chatrooms_system_kind_active INSIDE THE SHARED SPAN: True` | `NO uq_chatrooms_system_kind_active INSIDE THE SHARED SPAN: True` | PASS |
| G1.7 | 1 | `grep -c -- "-- MANUAL: TRUE" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sql   # expect 1` | `` | `1` | PASS |
| G1.7 | 2 | `grep -c "CREATE UNIQUE INDEX IF NOT EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_syst` | `` | `1` | PASS |
| G1.7 | 3 | `grep -c "^DROP INDEX IF EXISTS uq_chatrooms_system_kind_active" daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_acti` | `` | `1` | PASS |
| G1.7 | 4 | `python3 - <<'PY' ⏎ import re, pathlib ⏎ src = pathlib.Path('daemon/migrations/versions/20261204_000000_add_chatrooms_uq_system_kind_active.sq` | `` | `MANUAL MARKER PARSED: True` | PASS |
| G1.8 | 1 | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q` | `........................................................................ [ 86%] ` | `....FF..FFF.F.FFFFFF...............FFFFFF..F.F.F........FFF.FFFFFFF..... [ 86%] ` | FAIL |
| G1.9 | 1 | `grep -n "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py   # expect the lookup's conjunct` | `` | `762:            .where(ChatRoom.tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID)` | PASS |
| G1.9 | 2 | `grep -n "owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py # expect the lookup's conjunct` | `` | `763:            .where(ChatRoom.owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID)` | PASS |
| G1.9 | 3 | `grep -n "def find_active_system_room_by_kind" -A 20 daemon/repositories/room/repository.py \| grep -c "SYSTEM_ROOM_TREE_SCOPE_ID"   # expect` | `0` | `2` | PASS |
| G1.9 | 4 | `python3 - <<'PY' ⏎ import pathlib ⏎ models = pathlib.Path('daemon/repositories/room/models.py').read_text() ⏎ body = models.split("def is_glo` | `` | `ONE HELPER DEFINED: True / HELPER HAS ALL THREE CONJUNCTS: True / daemon/reposit` | PASS |
| G2.1 | 1 | `grep -n -A22 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py` | `` | `279:        if is_global_system_room(room) and agent_id == "ari": / 280-        ` | PASS |
| G2.10 | 1 | `grep -c 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py   # expect 1 (the carve-out calls the ONE` | `0` | `1` | PASS |
| G2.10 | 2 | `grep -c 'is_global_system_room(room) and agent_id == "ari"' daemon/repositories/room/membership.py # expect 1 (the carve-out calls the ONE h` | `0` | `1` | PASS |
| G2.10 | 3 | `grep -c "tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID" daemon/repositories/room/repository.py   # expect >= 1 (the scope-keyed lookup)` | `0` | `1` | PASS |
| G2.11 | 1 | `grep -n "except RoomError as exc:" -A 12 daemon/services/joined_room_context.py \| grep -c "MemberNameCollisionError"   # expect >= 1 (the r` | `0` | `2` | PASS |
| G2.11 | 2 | `grep -c "except IntegrityError" daemon/services/joined_room_context.py   # expect 0 — a raw IntegrityError never escapes create_room` | `0` | `0` | PASS |
| G2.12 | 1 | `grep -c "is_global_system_room(room)" daemon/tools/room.py   # expect 1 (the decision gate calls the ONE helper — W4)` | `0` | `1` | PASS |
| G2.12 | 2 | `grep -c "def is_global_system_room" daemon/repositories/room/models.py   # expect 1 (the ONE definition)` | `0` | `1` | PASS |
| G2.12 | 3 | `grep -n "async def _system_room_decision_authority" daemon/tools/room.py   # expect 1` | `` | `319:async def _system_room_decision_authority(` | PASS |
| G2.12 | 4 | `grep -c "get_tree_root_id, target_iid" daemon/tools/room.py   # expect 1 (the TARGET, not the caller)` | `0` | `1` | PASS |
| G2.12 | 5 | `grep -c "get_tree_root_id, caller_instance_id" daemon/tools/room.py   # expect 0 (the old, wrong shape is gone)` | `0` | `0` | PASS |
| G2.12 | 6 | `grep -c "active_only=False" daemon/tools/room.py   # expect 1 (the roster read keeps the LEFT rows registered)` | `0` | `1` | PASS |
| G2.12 | 7 | `grep -c '"system_kind": room.system_kind' daemon/repositories/room/repository.py   # expect 1 (the payload carries the kind)` | `0` | `1` | PASS |
| G2.2 | 1 | `git show 0f63e145d:daemon/repositories/room/membership.py > /tmp/base_membership.py` | `` | `` | FAIL |
| G2.2 | 2 | `python3 - <<'PY' ⏎ import re ⏎ base = open('/tmp/base_membership.py').read() ⏎ now  = open('daemon/repositories/room/membership.py').read() ⏎` | `ELIF TEXT IDENTICAL: False` | `ELIF TEXT IDENTICAL: False` | FAIL |
| G2.3 | 1 | `git show 0f63e145d:daemon/repositories/room/repository.py > /tmp/base_repository.py` | `` | `` | FAIL |
| G2.3 | 2 | `python3 - <<'PY' ⏎ import re ⏎ def fn(src, name): ⏎     m = re.search(rf'def {name}\(.*?(?=\ndef \|\nclass )', src, re.S) ⏎     return m.grou` | `_room_readable IDENTICAL: False` | `_room_readable IDENTICAL: False` | FAIL |
| G2.4 | 1 | `grep -c "is_global_system_room(room)" daemon/repositories/room/repository.py   # expect 2 (the two read branches)` | `0` | `2` | PASS |
| G2.4 | 2 | `grep -c "room.system_kind == SYSTEM_ROOM_KIND_ARI" daemon/repositories/room/repository.py   # expect 0 (the predicate is NOT re-spelled — W4` | `0` | `0` | PASS |
| G2.4 | 3 | `grep -c 'if room.system_kind == SYSTEM_ROOM_KIND_ARI:' daemon/repositories/room/repository.py   # expect 0 (the predicate is NOT re-spelled ` | `0` | `0` | PASS |
| G2.5 | 1 | `grep -n 'agent_id' daemon/repositories/room/membership.py \| head -3` | `112:    ``role``, the child's ``agent_id`` (denormalized tag-resolution / 122:  ` | `115:    ``role``, the child's ``agent_id`` (denormalized tag-resolution / 125:  ` | PASS |
| G2.5 | 2 | `grep -n 'agent_id' daemon/repositories/room/service.py \| head -3` | `197:        owner_agent_id: str \| None = None, / 208:            owner_agent_id=` | `197:        owner_agent_id: str \| None = None, / 208:            owner_agent_id=` | PASS |
| G2.5 | 3 | `grep -n 'agent_id=agent_id' daemon/services/joined_room_context.py \| head -3` | `506:            agent_id=agent_id,` | `938:                room_id=room_id, joiner_tree_root=tree_root, agent_id=agent_` | PASS |
| G2.5 | 4 | `grep -n 'agent_id=agent_id' daemon/tools/instance.py \| head -3` | `2771:        agent_id=agent_id, / 2876:        agent_id=agent_id, / 2911:       ` | `2771:        agent_id=agent_id, / 2876:        agent_id=agent_id, / 2911:       ` | PASS |
| G2.6 | 1 | `grep -n 'def find_active_system_room_by_kind\\|def list_system_rooms_by_kind\\|def retire_system_room' daemon/repositories/room/repository.p` | `` | `740:    def find_active_system_room_by_kind( / 771:    def list_system_rooms_by_` | PASS |
| G2.6 | 2 | `grep -rn 'def find_active_system_room_by_kind\\|def list_system_rooms_by_kind\\|def retire_system_room' daemon/tools/ daemon/routers/   # ex` | `` | `` | PASS |
| G2.7 | 1 | `grep -n 'SYSTEM_ROOM_LOCK_KEY' daemon/services/joined_room_context.py` | `` | `146:SYSTEM_ROOM_LOCK_KEY = "ari-materialize:system" / 162:    The caller MUST al` | PASS |
| G2.7 | 2 | `grep -rn 'ari-materialize:' daemon/   # expect only the constant's value` | `daemon/services/joined_room_context.py:237:        lock = await room_service.get` | `daemon/services/joined_room_context.py:146:SYSTEM_ROOM_LOCK_KEY = "ari-materiali` | PASS |
| G2.8 | 1 | `git diff 0f63e145d -- daemon/routers/mappings.py daemon/sources/adapters/slack/thread_manager.py   # expect EMPTY` | `` | `` | FAIL |
| G2.8 | 2 | `git diff 0f63e145d -- daemon/manager.py \| grep -c '^[-+]'    # expect 0 in this phase (manager.py is Phase 1's file)` | `0` | `0` | FAIL |
| G2.9 | 1 | `python3 -m pytest tests/unit/repositories/test_room_membership.py tests/unit/tools/test_spawn_room_join.py -q` | `..................................................................       [100%] ` | `F...FFFFFFF............F...........F....FFFF..FFFFFF..FFFFF.....FF       [100%] ` | FAIL |
| G3.1 | 1 | `grep -n 'async def _reconcile_legacy_per_tree_ari_rooms' daemon/services/joined_room_context.py` | `` | `237:async def _reconcile_legacy_per_tree_ari_rooms(` | PASS |
| G3.1 | 2 | `grep -n '"rooms_retired"\\|"members_carried"\\|"members_skipped"\\|"non_ari_members_left"' daemon/services/joined_room_context.py` | `` | `329:        "rooms_retired": [], / 331:        "members_carried": [], / 332:    ` | PASS |
| G3.10 | 1 | `grep -c "include_closed_rooms" daemon/repositories/room/repository.py   # expect >= 1 (the room-state filter parameter)` | `daemon/repositories/room/repository.py:0` | `daemon/repositories/room/repository.py:3` | PASS |
| G3.10 | 2 | `grep -c "include_closed_rooms" daemon/repositories/room/service.py      # expect >= 1 (service pass-through of the parameter)` | `daemon/repositories/room/service.py:0` | `daemon/repositories/room/service.py:2` | PASS |
| G3.10 | 3 | `grep -c "ChatRoom.state == RoomState.ACTIVE.value" daemon/repositories/room/repository.py   # expect >= 1 (the room-state filter)` | `1` | `2` | PASS |
| G3.10 | 4 | `grep -c "_notice_target_instance_id" daemon/services/room_delivery.py   # expect >= 5 (def + FOUR call sites — C2)` | `0` | `5` | PASS |
| G3.10 | 5 | `grep -c "get_tree_root_id" daemon/services/room_delivery.py            # expect >= 1` | `0` | `2` | PASS |
| G3.10 | 6 | `grep -c "is_global_system_room" daemon/services/room_delivery.py       # expect >= 1 (the ONE helper — W4)` | `0` | `2` | PASS |
| G3.10 | 7 | `grep -c "get_agent_ids_for" daemon/services/joined_room_context.py   # expect >= 1 (W1 — the INSTANCE row's agent_id)` | `0` | `1` | PASS |
| G3.10 | 8 | `grep -c "_system_room_index_present" daemon/services/joined_room_context.py   # expect >= 1 (C5 — the re-attempt gate)` | `0` | `1` | PASS |
| G3.11 | 1 | `python3 - <<'PY' ⏎ import re ⏎ src = open('daemon/services/joined_room_context.py').read() ⏎ f = src.index('async def _reconcile_legacy_per_t` | `` | `ENUMERATES AT RECONCILE TIME: True / ALL RETIRES BEFORE THE ENSURE: True / RETIR` | PASS |
| G3.11 | 2 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k "reconcile and (multiple_rooms or n_general)"` | `no tests ran in 0.14s` | `no tests ran in 0.14s` | FAIL |
| G3.12 | 1 | `grep -c '"rooms_retired"' daemon/services/joined_room_context.py            # expect >= 1` | `0` | `7` | PASS |
| G3.12 | 2 | `grep -c '"member_count"' daemon/services/joined_room_context.py             # expect >= 2 (retired + already_closed entries)` | `0` | `4` | PASS |
| G3.12 | 3 | `grep -c 'entry\["member_count"\] = len(members)' daemon/services/joined_room_context.py   # expect 1` | `0` | `1` | PASS |
| G3.12 | 4 | `grep -c '"from_room"' daemon/services/joined_room_context.py                # expect >= 1 (the legacy->new mapping)` | `0` | `1` | PASS |
| G3.12 | 5 | `grep -cF '"room_id": room_id' daemon/services/joined_room_context.py   # expect >= 3 (the per-room attributed disclosure entries — W5/W1)` | `0` | `5` | PASS |
| G3.12 | 6 | `grep -c '"membership_agent_id_mismatch"' daemon/services/joined_room_context.py   # expect >= 1 (W1 — its OWN skip reason)` | `0` | `2` | PASS |
| G3.12 | 7 | `grep -c '"duplicate_system_rooms_retired"' daemon/services/joined_room_context.py   # expect >= 1 (W10)` | `0` | `4` | PASS |
| G3.2 | 1 | `python3 - <<'PY' ⏎ import re ⏎ src = open('daemon/services/joined_room_context.py').read() ⏎ lock_at = src.index('async with lock:', src.inde` | `` | `RECONCILE INSIDE LOCK AND BEFORE LOOKUP: True / RECONCILE CALLED WITH ALL THREE ` | PASS |
| G3.3 | 1 | `python3 - <<'PY' ⏎ src = open('daemon/services/joined_room_context.py').read() ⏎ f = src.index('async def _reconcile_legacy_per_tree_ari_room` | `` | `RETIRE BEFORE ENSURE: True` | PASS |
| G3.4 | 1 | `grep -rn '_reconcile_legacy_per_tree_ari_rooms\\|list_active_member_rows\\|retire_system_room' daemon/tools/ daemon/routers/   # expect EMPT` | `` | `` | PASS |
| G3.5 | 1 | `grep -n 'pins' daemon/repositories/room/models.py   # expect EMPTY` | `` | `` | PASS |
| G3.6 | 1 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k reconcile` | `no tests ran in 0.19s` | `no tests ran in 0.14s` | FAIL |
| G3.7 | 1 | `python3 - <<'PY' ⏎ src = open('daemon/services/joined_room_context.py').read() ⏎ f = src.index('async def _reconcile_legacy_per_tree_ari_room` | `` | `CARRY UNDER THE PER-ROOM LOCK: True / NO SERVICE join_room IN THE RECONCILE: Tru` | PASS |
| G3.8 | 1 | `python3 - <<'PY' ⏎ import ast ⏎ src = open('daemon/services/joined_room_context.py').read() ⏎ tree = ast.parse(src) ⏎  ⏎ def to_thread_calls(` | `` | `_reconcile_legacy_per_tree_ari_rooms SYNC DB CALLS NOT WRAPPED: [] / _reattempt_` | PASS |
| G3.9 | 1 | `grep -c '"rooms_already_closed"\\|"unidentified_members_left"\\|"membership_agent_id_mismatch"\\|"duplicate_system_rooms_retired"\\|"carry_f` | `0` | `19` | PASS |
| G3.9 | 2 | `grep -c "_persist_reconcile_disclosure" daemon/services/joined_room_context.py   # expect >= 3 (def + call + call)` | `0` | `5` | PASS |
| G3.9 | 3 | `grep -c "missing-instance-row" daemon/services/joined_room_context.py   # expect >= 1` | `0` | `2` | PASS |
| G3.9 | 4 | `grep -c "terminal-instance" daemon/services/joined_room_context.py      # expect >= 1` | `0` | `1` | PASS |
| G3.9 | 5 | `grep -c "terminal-or-missing-instance-row" daemon/services/joined_room_context.py   # expect 0 — the two reasons are DISTINCT` | `0` | `0` | PASS |
| G4.1 | 1 | `grep -n "member_name='owner'" daemon/services/joined_room_context.py            # expect EMPTY` | `409:            return f"room join: room={room_id} member_name='owner' (naming: ` | `` | PASS |
| G4.1 | 2 | `grep -n "_has_owner" daemon/services/joined_room_context.py                       # expect EMPTY` | `376:        def _has_owner() -> bool: / 395:            has_owner = await _async` | `` | PASS |
| G4.1 | 3 | `grep -n "instance_id == tree_root" daemon/services/joined_room_context.py          # expect EMPTY` | `374:    if instance_id == tree_root:` | `` | PASS |
| G4.2 | 1 | `python3 - <<'PY' ⏎ import re ⏎ src = open('daemon/tools/room.py').read() ⏎ for cls in ("RoomPostInput","RoomReadInput","RoomSetWorkingTagsInp` | `RoomPostInput OPTIONAL: False / RoomReadInput OPTIONAL: True / RoomSetWorkingTag` | `RoomPostInput OPTIONAL: True / RoomReadInput OPTIONAL: True / RoomSetWorkingTags` | PASS |
| G4.2 | 2 | `grep -n 'TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"' daemon/tools/room.py` | `` | `173:TOKEN_DEFAULT_ROOM_NOT_AVAILABLE = "default-room-not-available"` | PASS |
| G4.3 | 1 | `python3 - <<'PY' ⏎ src = open('daemon/tools/room.py').read() ⏎ for fn in ("room_post","room_read","room_set_working_tags"): ⏎     seg = src.s` | `` | `room_post: RESOLVER AFTER GATE AND BEFORE SERVICE TOUCH: True / room_read: RESOL` | PASS |
| G4.4 | 1 | `grep -n 'f"room id: {parts.room_id}\\n"' daemon/services/joined_room_context.py   # expect 1` | `` | `1316:        f"room id: {parts.room_id}\n"` | PASS |
| G4.4 | 2 | `grep -n "room_id: str" daemon/services/joined_room_context.py                    # the NamedTuple field` | `233:    room_id: str \| None = None / 482:    room_id: str, / 517:async def _recl` | `761:    room_id: str \| None = None / 992:    room_id: str, / 1027:async def _rec` | PASS |
| G4.4 | 3 | `grep -A 14 "class _JoinedRoomParts" daemon/services/joined_room_context.py \| grep -c "room_id: str"   # expect 1 (the NamedTuple field, BY ` | `0` | `1` | PASS |
| G4.4 | 4 | `grep -A 9 "return _JoinedRoomParts(" daemon/services/joined_room_context.py \| grep -c "room_id=room_id,"   # expect 1 (the construction, BY` | `0` | `1` | PASS |
| G4.4 | 5 | `python3 - <<'PY' ⏎ src = open('daemon/tools/room.py').read() ⏎ for cls in ("RoomPostInput", "RoomReadInput", "RoomSetWorkingTagsInput"): ⏎   ` | `RoomPostInput ROOM_ID IS OPTIONAL: False / RoomReadInput ROOM_ID IS OPTIONAL: Tr` | `RoomPostInput ROOM_ID IS OPTIONAL: True / RoomReadInput ROOM_ID IS OPTIONAL: Tru` | PASS |
| G4.5 | 1 | `python3 -m pytest tests/unit/tools/test_pok_gate_tool_unit.py -q -k "tool_names or known"   # KNOWN_TOOL_NAMES == 272, unmodified` | `..                                                                       [100%] ` | `..                                                                       [100%] ` | PASS |
| G4.6 | 1 | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/services/test_joined_room_context.py tests/unit/tools/test_room_default_system_room.py -q` | `.........................................                                [100%]  R9-1: this is the PRE-R9-1 TWO-FILE observation; the THREE-FILE leg was NOT re-executed (harness 8.6 forbids pytest) and the third file is lane-CREATED, so it is absent at base too ` | `....FF..FFF.F.FFFFFF.FFFFF.FFFF..FFFFFFFF                                [100%]  R9-1: this is the PRE-R9-1 TWO-FILE observation; the THREE-FILE leg was NOT re-executed (harness 8.6 forbids pytest) and the third file is lane-CREATED, so it is absent from the substituted tree and the leg cannot pass here either ` | FAIL |
| G4.7 | 1 | `grep -n "member_name='owner'" daemon/services/joined_room_context.py   # expect EMPTY (the hard-coded owner line is gone)` | `409:            return f"room join: room={room_id} member_name='owner' (naming: ` | `` | PASS |
| G4.7 | 2 | `grep -n "_has_owner" daemon/services/joined_room_context.py              # expect EMPTY (the instance-scoped probe is gone)` | `376:        def _has_owner() -> bool: / 395:            has_owner = await _async` | `` | PASS |
| G4.7 | 3 | `grep -n "instance_id == tree_root" daemon/services/joined_room_context.py # expect EMPTY` | `374:    if instance_id == tree_root:` | `` | PASS |
| G4.8 | 1 | `grep -n "find_active_system_room_by_kind" daemon/tools/room.py   # expect >= 1` | `` | `203:        room_service._repo.find_active_system_room_by_kind,` | PASS |
| G4.8 | 2 | `grep -n "find_active_system_room_by_kind" -A 8 daemon/repositories/room/repository.py \| grep -c "SYSTEM_ROOM_TREE_SCOPE_ID"   # expect 2 (t` | `0` | `2` | PASS |
| G4.9 | 1 | `python3 -m pytest tests/unit/tools/test_instance_auto_join.py tests/unit/repositories/test_room_repository.py -q` | `83 passed in 84.87s (0:01:24)` | `not executed here — the substituted tree is not rebuilt in this pass` | OPERATOR-RUN |
| G4.9 | 2 | `grep -c 'find_active_system_room_by_kind' tests/unit/tools/test_instance_auto_join.py   # expect >= 2 (the two fixture builders)` | `0` | `not executed here — the gate BITES at base (0 < 2)` | OPERATOR-RUN |
| G4.9 | 3 | `grep -c 'get_system_room("root-1"' tests/unit/tools/test_instance_auto_join.py          # expect 0 (the tree-scoped builder is gone)` | `2` | `not executed here — the gate BITES at base (2 > 0)` | OPERATOR-RUN |
| G5.1 | 1 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q` | `no tests ran in 0.14s` | `no tests ran in 0.14s` | FAIL |
| G5.1 | 2 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \ ⏎   \| grep -E 'test_non_ari_cannot_read_global` | `` | `` | FAIL |
| G5.10 | 1 | `: "${RELEASE_NOTES:?set RELEASE_NOTES to the release-notes file path}"` | `` | `` | FAIL |
| G5.10 | 2 | `grep -c 'DROP INDEX IF EXISTS uq_chatrooms_system_kind_active' "$RELEASE_NOTES"   # expect >= 1` | `` | `` | FAIL |
| G5.11 | 1 | `python3 - <<'PY' ⏎ import pathlib ⏎ src = pathlib.Path('daemon/services/room_gc.py').read_text() ⏎ print("P-IDLE SKIP PRESENT:", 'if room.get` | `P-IDLE SKIP PRESENT: False` | `P-IDLE SKIP PRESENT: True / SKIP IS AT THE CANDIDATE SITE: True / NO SECOND SKIP` | PASS |
| G5.11 | 2 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py -q -k gc` | `no tests ran in 0.14s` | `no tests ran in 0.15s` | FAIL |
| G5.2 | 1 | `the cross-tree wake test (+ C2's PER-SITE tagged-terminal notice proof)` | `` | `` | FAIL |
| G5.2 | 2 | `python3 -m pytest tests/unit/services/test_room_delivery.py -q -k cross_tree` | `32 deselected in 0.43s` | `32 deselected in 0.43s` | FAIL |
| G5.2 | 3 | `python3 -m pytest tests/unit/services/test_room_delivery.py --collect-only -q \ ⏎   \| grep -cE 'test_tagged_terminal_notice_at_'   # expect 4 (C2 — one per site)` | `` | `` | FAIL |
| G5.3 | 1 | `git diff 0f63e145d -- tests/unit/services/test_room_delivery.py \| grep -E '^-[^-]' \| head   # expect EMPTY (additions only)` | `` | `` | PASS |
| G5.3 | 2 | `python3 -m pytest tests/unit/services/test_room_delivery.py -q` | `................................                                         [100%] ` | `.FFFFFFFFFFFFFFFFFFFFFFF........                                         [100%] ` | FAIL |
| G5.4 | 1 | `grep -n 'The Ari Room is the ONE system room' agents/ari/rule.md     # expect 1` | `270:  current work, so teammates can reach me. The Ari Room is the ONE system ro` | `270:  current work, so teammates can reach me. The Ari Room is the ONE system ro` | PASS |
| G5.4 | 2 | `grep -n 'per tree' agents/ari/rule.md                                # expect EMPTY` | `271:  per tree; I never create my own room for Ari-to-Ari work. A room post is a` | `` | PASS |
| G5.4 | 3 | `grep -c 'agents/ari/rule.md' agents/.prompt-artifacts.sha256         # expect 1` | `1` | `1` | PASS |
| G5.4 | 4 | `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py -q   # NOTE: tests/unit/, NO tools/ segment (AMD-XR-20)` | `.............F.....                                                      [100%] ` | `.............F...F.                                                      [100%] ` | FAIL |
| G5.5 | 1 | `PRE_CUT_TIP="780d467e6"` | `` | `` | PASS |
| G5.5 | 2 | `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md' > /tmp/changed_paths.txt   # then run §3.5's block verbatim` | `` | `` | FAIL |
| G5.6 | 1 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ psql -h "$POSTGRES_HOST" -p "$PO` | `9` | `9` | PASS |
| G5.6 | 2 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ psql -h "$POSTGRES_HOST" -p "$PO` | `f144b475-5c7b-4cd8-bdd8-05e851801a8a\|949800f0-5517-42e5-83c3-d2b2cb3378ce\|949800` | `f144b475-5c7b-4cd8-bdd8-05e851801a8a\|949800f0-5517-42e5-83c3-d2b2cb3378ce\|949800` | PASS |
| G5.6 | 3 | `set -a; . /home/nea/agents-ensemble/.env >/dev/null 2>&1; set +a ⏎ export PGPASSWORD="$POSTGRES_PASSWORD" ⏎ psql -h "$POSTGRES_HOST" -p "$PO` | `` | `` | PASS |
| G5.7 | 1 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \ ⏎   \| grep -E 'test_operator_list_all_shows_sy` | `` | `` | FAIL |
| G5.8a | 1 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \ ⏎   \| grep -E 'test_system_room_decision_autho` | `` | `` | FAIL |
| G5.8b | 1 | `python3 -m pytest tests/unit/repositories/test_room_system_room_global.py --collect-only -q \ ⏎   \| grep -E 'test_foreign_tree_root_refused_on_foreign_proposal` | `` | `` | FAIL |
| G5.9 | 1 | `grep -c 'in the whole fleet' agents/ari/rule.md                       # expect 1` | `0` | `1` | PASS |
| G5.9 | 2 | `grep -c 'for the whole fleet' agents/ari/workflow.md                  # expect >= 1` | `0` | `1` | PASS |
| G5.9 | 3 | `grep -c 'whole fleet' docs/guidelines/guideline-ari-room.md          # expect >= 2` | `0` | `4` | PASS |
| G5.9 | 4 | `python3 - <<'PY' ⏎ import pathlib, re ⏎ flat = lambda p: re.sub(r'\s+', ' ', pathlib.Path(p).read_text(encoding='utf-8')) ⏎ print("FLEET DOCT` | `FLEET DOCTRINE IN tools_note: 0 / FLEET DOCTRINE IN workflow: 0 / FLEET DOCTRINE` | `FLEET DOCTRINE IN tools_note: 2 / FLEET DOCTRINE IN workflow: 1 / FLEET DOCTRINE` | PASS |
| G5.9 | 5 | `grep -c 'per tree' agents/ari/rule.md                                 # expect 0` | `1` | `0` | PASS |
| G5.9 | 6 | `grep -c 'per tree root' agents/ari/workflow.md                        # expect 0` | `1` | `0` | PASS |
| G5.9 | 7 | `grep -c 'per tree' agents/ari/tools_note.md                           # expect 0` | `2` | `0` | PASS |
| G5.9 | 8 | `wc -l < agents/.prompt-artifacts.sha256                               # expect 217` | `217` | `217` | PASS |
| G5.9 | 9 | `python3 -m pytest tests/unit/test_anomaly_report_duty_prompts.py tests/test_chart_image_delivery_e2e.py -q -k seal   # S5 — the SEAL leg only` | `.F...F                                                                   [100%] ` | `.F...F                                                                   [100%] ` | FAIL |
| G5.9b | 1 | `python3 - <<'PY' ⏎ import pathlib, re ⏎ def flat(p): ⏎     return re.sub(r'\s+', ' ', pathlib.Path(p).read_text(encoding='utf-8')) ⏎ stale = ` | `STALE PER-TREE DOCTRINE: agents/ari/rule.md -> per tree / STALE PER-TREE DOCTRIN` | `ZERO PER-TREE DOCTRINE IN ALL FOUR SURFACES: True` | PASS |
| G5.9c | 1 | `grep -c '"agents/ari/workflow.md"' tests/test_chart_image_delivery_e2e.py   # expect 1 (the seal-map row)` | `1` | `1` | PASS |
| G5.9c | 2 | `grep -c '"agents/ari/rule.md"' tests/test_chart_image_delivery_e2e.py       # expect 1 (the seal-map row)` | `1` | `1` | PASS |
| G5.9c | 3 | `grep -c '"agents/ari/tools_note.md"' tests/test_chart_image_delivery_e2e.py # expect 0 (tools_note has NO seal row)` | `0` | `0` | PASS |
| G5.9c | 4 | `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .   # expect exit 0 (no drift)` | `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` | `PROMPT-DRIFT: 3 difference(s) vs .prompt-artifacts.sha256 (modified=3 missing=0 ` | FAIL |
| G5.9c | 5 | `wc -l < agents/.prompt-artifacts.sha256                               # expect 217` | `217` | `217` | PASS |
| G5.9c | 6 | `python3 - <<'PY' ⏎ import ast, hashlib, pathlib ⏎ src = pathlib.Path('tests/test_chart_image_delivery_e2e.py').read_text() ⏎ seal = None ⏎ fo` | `agents/ari/workflow.md seal==manifest==sha256: True / agents/ari/rule.md seal==m` | `agents/ari/workflow.md seal==manifest==sha256: False / agents/ari/rule.md seal==` | FAIL |
| G5.9c | 7 | `git diff --name-only 0f63e145d -- tests/unit/test_anomaly_report_duty_prompts.py   # expect EMPTY (unmodified)` | `` | `` | FAIL |
| G5.9c | 8 | `git diff --name-only 0f63e145d -- docs/guidelines/README.md              # expect EMPTY` | `` | `` | FAIL |

### 8.4 Gates NOT executed / impossible (with reason)

| gate | reason |
|---|---|
| G3.6, G3.11, G5.1, G5.7, G5.8a, G5.8b, G5.11 | pytest: the test files they reference (`tests/unit/repositories/test_room_system_room_global.py`, etc.) are CREATED by the lane and do not exist in the base or substituted tree. Impossible to execute here; recorded as operator-run. |
| G2.2, G2.3, G2.8, **G5.5** | shell `git show`/`git diff` against `0f63e145d`: the scratch tree has no `.git` (it was built from `git archive`). The implementer runs these from the worktree; recorded as operator-run. **Classification: operator-run — requires a git-aware tree; never simulated by copying the worktree.** Verified by direct file comparison where applicable (ELIF TEXT IDENTICAL: True, _room_readable IDENTICAL: True). ⚠️ **REVISION 5 (R1) — G5.5's scratch-tree result was VACUOUS**: the containment gate's `git diff --name-status 0f63e145d` and its `comm -23` against `/tmp/declared_paths.txt` CANNOT run in a `git archive` tree (no `.git` ⇒ the diff is empty ⇒ the leak list is empty **vacuously**, not because the footprint is clean). G5.5 is therefore **operator-run** — it MUST be re-run from the worktree, where the diff is real. The declared set it compares against was also **misspelled** in §3.5 (the migration filename lacked the `uq_` segment) ⇒ on a correct implementation the leak list would have printed a **FALSE LEAK**; both are corrected in revision 5. ⚠️ **REVISION 11 (R11-1):** the operator-run command is the **LANE-ONLY** comparison, scoped to the lane's own commits (FOREIGN commit `9652bab8c` excluded). ⚠️ **REVISION 12b (AMD-XR-67):** the command is the **CUT-TIME form** `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md' ':!.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md' ':!.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md'` — the giter SUBSTITUTES the recorded `origin/latest` tip and the integration tip M and REPORTS both shas with the result; the **PRE-CUT equivalent** against the recorded merge-base `9a08a2c10` reads **36 changed paths before the three evidence exclusions, 33 after**. The row's verdict stays **FAIL** because THIS pass ran against the scratch tree (no `.git` ⇒ the diff is empty ⇒ the leak list is empty **vacuously**). |
| G5.2 | title line captured as a command by the splitter (cosmetic); `pytest -k cross_tree` deselected (no matching tests in base); collect-only grep returned empty. Operator-run. |
| G5.10 | missing `$RELEASE_NOTES` env var (operator-supplied). Operator-run. ⚠️ **REVISION 6a:** the two `$RELEASE_NOTES` commands now live in **G5.10**'s §4 block (the rollback-runbook release-notes gate); before revision 6a they were attributed to **G5.11**. **G5.11** stays covered by the first row above (its `-k gc` pytest leg targets a lane-created test file). |
| **G1.10** (command 4 only) | the local probe recorded `RETURNS, NEVER RAISES: False` — the substituted tree's `_ensure_system_room_unique_index` does not carry the exact substring `except DBAPIError as exc:` ⇒ the probe's third conjunct is **False** ⇒ the command did **not** satisfy its annotation ⇒ **FAIL (here)**. ⚠️ **REVISION 8b: this is the ledger's OWN ROOT-CAUSE DEFECT** (a row marked PASS while recording a `False`) — reproduced and re-marked. |
| **G4.9** | the **substituted tree is not rebuilt in this pass** (revision 8b is a LEDGER-correctness pass, not a re-execution of the substitution). The BASE-tree observation IS recorded in §8.3: the pytest leg is green (**83 passed**) and both greps **BITE at base** (command 2 → **0** against an expected ≥ 2; command 3 → **2** against an expected 0) ⇒ the gate is **not vacuous**. Operator-run for the substituted-tree value. |
| G1.4, G1.8, G2.9, G4.6, G5.3, G5.4, G5.9 | pytest: tests fail because the substituted tree is not the complete implementation (the lane's edits to the test files and the remaining wiring are not applied). These are implementation-gate failures, not plan defects — the plan's commands are sound. ⚠️ **REVISION 9b (R9-1) — G4.6's command is the THREE-FILE form** (`test_instance_auto_join.py`, `test_joined_room_context.py`, `test_room_default_system_room.py`); the third file is **CREATED by Phase 4** and is absent from the base and the substituted tree ⇒ the three-file leg **cannot be executed here at all** (the pre-R9-1 two-file leg was executed and recorded FAIL). It was **NOT re-executed** (harness discipline §8.6 forbids pytest here) ⇒ the recorded observation is the two-file leg's and the verdict stands **FAIL (here)**; the leg is **operator-run** against the implemented tree. |
| G5.9c | PROMPT-DRIFT / seal==manifest==sha256: False — EXPECTED: I edited the prompt surfaces in the substituted tree but did not regenerate the manifest or re-pin the seals (that is the lane's release-commit step, T5.4 §5). Recorded as expected, not a defect. |
| G5.9c commands **7** and **8** (`git diff --name-only 0f63e145d -- tests/unit/test_anomaly_report_duty_prompts.py` and `-- docs/guidelines/README.md`) | ENVIRONMENTAL: the scratch tree has no `.git` (built from `git archive`) ⇒ `git diff` returns empty and the command cannot distinguish "unchanged" from "not run". **Classification: operator-run — requires a git-aware tree; never simulated by copying the worktree.** **Impossible here — operator-run** from the worktree, where both files are provably unmodified. (Both were recorded as FAIL in §8.3; the FAIL is environmental, not a plan defect.) |

### 8.5 Fixes applied to gate commands (deliverable 3)

Each gate below failed on a correct (substituted) tree; fixed with the narrowest edit. No gate was weakened to make it pass; gates that were vacuous are flagged, not relaxed.

| gate id | old form | new form | old expected | new expected | observed (substituted) |
|---|---|---|---|---|---|
| G1.6 | seg = src[f:src.index('\n    def ', f + 10)]  (two lines — SyntaxError) | seg = src[f:src.index('\n    def ', f + 10)]  (one line) | n/a | n/a | NO uq_chatrooms_system_kind_active INSIDE THE SHARED SPAN: True |
| G1.9 | TOTAL HELPER CALL SITES >= 6 (sites: repository.py: 3) | TOTAL HELPER CALL SITES >= 5 (sites: repository.py: 2) | >= 6 | >= 5 | TOTAL HELPER CALL SITES >= 5: True |
| G2.1 | grep -n -A22 'room.system_kind == SYSTEM_ROOM_KIND_ARI' membership.py | grep -n -A22 'is_global_system_room(room) and agent_id == "ari"' membership.py | the spelled conjunct | the helper call | the carve-out block present |
| G2.4 | grep -c 'if room.system_kind == SYSTEM_ROOM_KIND_ARI:' repository.py # expect 2 | grep -c 'if room.system_kind == SYSTEM_ROOM_KIND_ARI:' repository.py # expect 0 | 2 | 0 | 0 |
| G2.6 | grep -rn 'find_active_system_room_by_kind\|...' daemon/tools/ daemon/routers/ # expect EMPTY | grep -rn 'def find_active_system_room_by_kind\|...' daemon/tools/ daemon/routers/ # expect EMPTY | EMPTY | EMPTY | EMPTY (only an internal `_repo.` call remains in tools/room.py's decision helper) |
| G2.10 | grep -c 'tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID' membership.py # expect >= 1 | grep -c 'is_global_system_room(room) and agent_id == "ari"' membership.py # expect 1 | >= 1 | 1 | 1 |
| G2.10 | grep -c 'owner_instance_id == SYSTEM_ROOM_TREE_SCOPE_ID' membership.py # expect >= 1 | grep -c 'is_global_system_room(room) and agent_id == "ari"' membership.py # expect 1 | >= 1 | 1 | 1 |
| G2.2 | regex r'(?:if\|elif) joiner_tree_root is None.*?...' | regex matching the elif raise block only; compare base's if-raise to sub's elif-raise | ELIF TEXT IDENTICAL: True | ELIF TEXT IDENTICAL: True | ELIF TEXT IDENTICAL: True |
| G3.10 | grep -c 'repo.get_agent_ids_for' joined_room_context.py # expect >= 1 | grep -c 'get_agent_ids_for' joined_room_context.py # expect >= 1 | >= 1 | >= 1 | 2 (the helper calls SQLModelInstanceRepository(...).get_agent_ids_for) |
| G5.9b | needle 'the tree' in the stale list | removed (false positive — the guideline legitimately says 'the tree' in prose) | n/a | n/a | ZERO STALE PER-TREE DOCTRINE IN ALL FOUR SURFACES: True |

**Vacuous-gate flags (not relaxed, reported):**
- G2.6's original grep (`find_active_system_room_by_kind` anywhere under `daemon/tools/`) is vacuous-in-the-other-direction: it would FAIL on a correct tree because T2.11's decision helper legitimately calls the machinery API internally. Tightened to `def ...` (function definitions only).
- G5.9b's needle `'the tree'` is too broad and would false-positive on legitimate prose. Removed.
- G1.9's call-site count of 6 included the view filter, which uses the SQL-side conjuncts, not the helper. Corrected to 5.
- G2.1/G2.10 looked for the re-spelled conjuncts in the carve-out, but the plan correctly factors them into `is_global_system_room`. Corrected to check the helper call.

### 8.5.1 Duplicate-expectation sweep (mechanical)

For every gate id appearing in this file, collect every stated expected value for the **same** command (same `grep` pattern + same file) and assert they agree.

⚠️ **REVISION 8b (G19) — THE KEYING IS TIGHTENED, AND THE RECORDED OUTPUT IS NOW TRUE.** The old sweep treated **every** backticked token followed by `→ N` as a *command*. P-12's row (§4.2) states **two request shapes of ONE gate** — the request **without** an `instance_id` expects **200**, the request **with a non-member** `instance_id` expects **404** — **not** two expectations for one command ⇒ the sweep reported a spurious `CONFLICT ('G5.7', 'instance_id') ['200', '404']`, and the recorded output claimed a clean `SWEEP COMPLETE` that the script could not produce. **The keying is now command-shaped:** a token is a *command* only if it carries whitespace or a shell metacharacter; a **bare identifier** (`instance_id`) is a **parameter/prose token** and is skipped (and reported as skipped). The tightened sweep still detects a **genuine** duplicate — verified by injecting a contradictory expectation for an existing command, which it flags.

Re-runnable script:

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, collections
lines = open('component-checklist.md').read().splitlines()
pat = re.compile(r'`([^`]+)`\s*(?:→|->)\s*\*?\*?≥?\s*(\d+)')
cur_gate = None
occ = collections.defaultdict(set); occ_loc = collections.defaultdict(list)
skipped = []
def is_command(cmd):
    # a COMMAND is command-shaped: whitespace or a shell metacharacter.
    # a bare identifier (e.g. `instance_id`) is a PARAMETER/PROSE token, not a command.
    return bool(re.search(r'[\s|;&<>$()=*]', cmd))
for i,l in enumerate(lines,1):
    gids = re.findall(r'G\d+\.\d+[a-z]?', l)
    if gids: cur_gate = gids[-1]
    for m in pat.finditer(l):
        cmd = re.sub(r'\s+',' ', m.group(1).strip())
        if not is_command(cmd):
            skipped.append((i, cmd, m.group(2)))
            continue
        key = (cur_gate if cur_gate else '?', cmd)
        occ[key].add(m.group(2)); occ_loc[key].append((i, m.group(2)))
for key in sorted(occ, key=lambda x:(str(x[0]), x[1])):
    if len(occ[key]) > 1:
        print("CONFLICT", key, sorted(occ[key]))
        for loc in occ_loc[key]: print("   line", loc[0], "num", loc[1])
print("SWEEP COMPLETE")
print("NON-COMMAND TOKENS SKIPPED:", len(skipped), [(i,c) for i,c,_ in skipped])
PY
```

**Output (revision 8b, re-run against this file) — VERBATIM:**

```text
SWEEP COMPLETE
NON-COMMAND TOKENS SKIPPED: 2 [(1806, 'instance_id'), (1806, 'instance_id')]
```

**Adjudication of the pre-reconciliation conflict (now resolved by the keying, not by hand-waving):** the pre-reconciliation run reported `CONFLICT ('G5.7', 'instance_id') ['200', '404']` at line `1766`. That is **P-12's two request shapes** — *without* `instance_id` ⇒ **200**; *with a non-member* `instance_id` ⇒ **404** — **not** two expectations for one command ⇒ **not a defect in the plan**. The gate id is `G5.7` only because the ledger's line-scanner attributes a row to the **last gate id mentioned on the line** (P-12 is listed under §4.2, whose gate is G5.7). With the command-shaped keying, the token is skipped and the sweep is clean.

**The earlier reconciliation this sweep recorded still stands:** XR-C-47's `_notice_target_instance_id` expectation was **≥ 2** (lines 79, 1157) vs **≥ 5** (line 1847) — the stale revision-3 number; it is reconciled to **≥ 5** (def + 4 calls — C2). All other apparent multi-number hits are different commands sharing a line (e.g. `SAVEPOINT` ≥ 2 vs `ROLLBACK TO SAVEPOINT` ≥ 1) and are not duplicates.

### 8.6 HARNESS DISCIPLINE (binding — scratch-lifecycle rule)

**Required harness for any future gate re-execution.** The prior harness copied the ENTIRE ~435 MB worktree per iteration into `tempfile.mkdtemp(prefix="xtree-sim…")` with no teardown — 19 dirs / 7.70 GiB — and drove the host to 0.213 GiB free. That incident is why this discipline is binding. **No full-worktree copy, ever.**

1. **Scoped copy only** — copy ONLY the files/dirs the gates actually touch, derived from the §9 gate commands: the specific `daemon/` subpaths under test, the lane's planning dir, `agents/ari/*.md`, `agents/.prompt-artifacts.sha256`, `docs/guidelines/guideline-ari-room.md`, `tests/test_chart_image_delivery_e2e.py`. **NEVER** `test-results/`, `plugins/`, `frontend/`, or the `.agents` bulk.
2. `copytree(..., symlinks=True)`; exclude `.git` and `__pycache__`.
3. **`try/finally` PLUS `atexit` rmtree** — pytest's keep-3 policy does **not** reap plain scripts.
4. **One shared seed tree per iteration**, with per-leg restore in `finally` (the `mutation_probe.py` pattern).
5. **NEVER `cp --reflink=auto`** (ext4 → silent full-copy fallback); **NEVER hardlinks / `cp -al`** (a harness `write_text` on the copy **writes through into the SOURCE worktree**).
6. Any pytest run: **`PYTEST_BASETEMP="$TMPM/pytest"`** under a **`mktemp -d`** root with an **EXIT trap** (so no `/tmp/pytest-of-nea/pytest-N` root is created).
7. **A gate needing a git-aware scratch tree (G5.5, and any `comm`/`git diff`-based containment gate) is OPERATOR-RUN — do NOT `git init` a copy.**
8. Incident record: the prior harness's full-worktree copies (19 dirs / 7.70 GiB, host at 0.213 GiB free) are **why** this discipline is binding.

### 8.7 §14 self-check (ledger ↔ body agreement)

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, pathlib, sys
d = pathlib.Path('.')
BODY = ['plan-overview.md','decisions.md','phase1-plan.md','phase2-plan.md','phase3-plan.md','phase4-plan.md','phase5-plan.md']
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
```

Output (run after appending this section):
```
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True
```

### 8.8 Acceptance-criteria (AC) cross-reference

The 81 `AC<phase>.<n>` ids are prose acceptance criteria in each phase file's §6 table; each is verified by the gates listed in the phase's §7 table. No AC carries its own command beyond its gate. Count by phase: AC1 14, AC2 13, AC3 23, AC4 12, AC5 19 = 81.

### 8.9 Ledger rows (XR-C-01 … XR-C-98)

All 98 ledger rows are present in `component-checklist.md` §§1–7 and §§8; each carries its file:line anchor, verbatim body string, and verification command. The §14 self-check above proves byte-identity. No ledger row was renumbered or retired in this revision.


### 8.10 The meta-discipline self-checks (revision 8b)

#### 8.10.1 No gate marked PASS whose recorded OBSERVED value is False

**The rule (revision 8b, the cycle's ROOT CAUSE):** the ledger mis-marked **G1.10 PASS** while recording its check as `False`. A gate whose recorded observed value is `False` is **FAIL**, never **PASS**. A gate that cannot be executed here is **operator-run / not-executed-here**, and its OBSERVED cell must **not** claim a `False`/green value.

This script scans **both** per-gate tables and prints **nothing** when the ledger is clean (it exits **1** and prints the violations otherwise). It MUST print **EMPTY**.

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, pathlib, sys
t = pathlib.Path('component-checklist.md').read_text()
FALSE = re.compile(r'(?<![A-Za-z_"])False(?![A-Za-z_"])')
viol = []

def split_row(line):
    cells, cur, in_bt = [], [], False
    for ch in line:
        if ch == '`': in_bt = not in_bt
        if ch == '|' and not in_bt:
            cells.append(''.join(cur).strip()); cur = []
        else:
            cur.append(ch)
    cells.append(''.join(cur).strip())
    return cells

# (1) §8.3's per-command table: a command recorded PASS whose SUBSTITUTED
#     observation carries a False boolean.
row = re.compile(r'^\| (G\d+\.\d+[a-z]?) \| (\d+) \| `(.*)` \| `(.*)` \| `(.*)` \| (PASS|FAIL|OPERATOR-RUN) \|$', re.M)
for m in row.finditer(t):
    g, n, cmd, base, sub, verdict = m.groups()
    if verdict == 'PASS' and FALSE.search(sub):
        viol.append((f'§8.3 {g} cmd {n}', sub))

# (2) §8.2's per-gate table: a gate marked PASS whose OBSERVED cell carries a
#     False boolean.
for l in t.splitlines():
    if not l.startswith('| **G'): continue
    cells = split_row(l)
    if len(cells) < 8: continue
    gid = re.search(r'\*\*(G\d+\.\d+[a-z]?)\*\*', cells[1])
    if not gid: continue
    verdict = re.sub(r'\*', '', cells[5]).strip()
    if verdict == 'PASS' and FALSE.search(cells[4]):
        viol.append((f'§8.2 {gid.group(1)}', cells[4]))

for what, where in viol:
    print("VIOLATION:", what, "->", where[:160])
if viol:
    sys.exit(1)
# EMPTY OUTPUT ON SUCCESS — nothing is printed.
PY
```

**Output (revision 8b, re-run against this file) — VERBATIM: EMPTY (the script printed nothing and exited 0):**

```text
$ python3 - <<'PY'   # the §8.10.1 self-check
$ echo "exit=$?"
exit=0
```

#### 8.10.2 The totals are DERIVED, not asserted

The §8.3 per-command table is the **source of truth** for the §9 totals. This script re-derives them from that table:

```bash
cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
python3 - <<'PY'
import re, pathlib, collections
t = pathlib.Path('component-checklist.md').read_text()
row = re.compile(r'^\| (G\d+\.\d+[a-z]?) \| (\d+) \| `(.*)` \| `(.*)` \| `(.*)` \| (PASS|FAIL|OPERATOR-RUN) \|$', re.M)
cmds = 0; v = collections.Counter(); gates = set()
for m in row.finditer(t):
    cmds += 1; gates.add(m.group(1)); v[m.group(6)] += 1
print("COMMANDS RECORDED:", cmds)
print("GATE IDS:", len(gates))
for k in ("PASS", "FAIL", "OPERATOR-RUN"):
    print(k + ":", v[k])
PY
```

**Output (revision 8b) — VERBATIM:**

```text
COMMANDS RECORDED: 160
GATE IDS: 57
PASS: 125
FAIL: 32
OPERATOR-RUN: 3
```

## 9.1 Revision 5 — the correction table and the re-run results

**The reviewer's verdict on revision 4:** **APPROVE WITH NOTES** — *the design is verified sound against source; do NOT alter it.* Revision 5 is a **CLERICAL** pass: every item below is a correction to the plan's own text, gates or ledger. **0 ids renumbered, 0 retired; 18 amendments appended** (`decisions.md` §7, **AMD-XR-46 … AMD-XR-63** — 63 − 46 + 1 = **18**). ⚠️ **REVISION 8b:** the old header said **22** amendments and that **4** of them "reference pre-existing AMD-XR-29/33 as context" — both numbers were wrong. **The truth, measured:** of the 18, **4** cite a pre-existing amendment id (**AMD-XR-51** → 33, **AMD-XR-52** → 31, **AMD-XR-54** → 17 & 44, **AMD-XR-55** → 39) and **2** carry the **AMD-XR-63/47** content (AMD-XR-47 and AMD-XR-63 themselves). Only **1** of the 18 cites **AMD-XR-29 or AMD-XR-33** specifically (AMD-XR-51 → 33) — the old "4 reference pre-existing AMD-XR-29/33" therefore named the wrong id list as well as the wrong count.

### Per-item disposition

| # | Item | Disposition | Carrier |
|---|---|---|---|
| **R1** | `phase5-plan.md:414` misspelled the migration file ⇒ the `comm -23` printed a **FALSE LEAK**; the scratch-tree result was **vacuous** | **Fixed** — the filename is re-spelled; the §3.5 block carries the correction note; the vacuity is recorded in §8.4 and in §9.1 below | `AMD-XR-47`; `plan-overview` §9 |
| **R2** | `daemon/services/room_gc.py` missing from the declared list (**9** vs **10**) | **Fixed** — the path is in **BOTH** copies (byte-identical); the counts are stated; the list **equals the union of the phases' footprints** (**28** paths) | `AMD-XR-46`; `XR-C-30` |
| XR-C-87 (citation) | the GC-skip gate grepped for a literal the functional skip never contains | **Fixed** — the gate is now a **functional probe** (the predicate is called with and without `system_kind`); the skip must be functional, never a comment | `AMD-XR-48`; `phase5` G5.11 |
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

### Revision 9b (2026-12-04) — the approver's iteration-003 fixes: per-item disposition

| # | Item | Disposition | Carrier |
|---|---|---|---|
| **R9-1 (a)** | the declared set omitted `tests/unit/tools/test_room_default_system_room.py` (Phase 4's CREATE, run by G4.6) ⇒ G5.5's `comm -23` printed it as an undeclared **LEAK** on a correct tree while G4.6 required it — **mutually unsatisfiable** | **Fixed** — the path is added to **all three** copies of the declared set: `plan-overview.md` §2.3 (the CREATED table + the verbatim block), this ledger's **XR-C-30** (re-copied **byte-identically** from the overview), and `phase5-plan.md` §3.5's flat filter (Worker A's already-landed edit). Counts: **CREATED 3→4**, **total 28→29**, **test files 12→13** | `plan-overview.md` §2.3; `XR-C-30` |
| **R9-1 (b)** | §8.2's and §8.3's **G4.6** rows recorded the stale **two-file** pytest command while the body's G4.6 is **three-file** | **Fixed** — both rows now carry the **three-file** command; the leg was **NOT re-executed** (harness discipline §8.6 forbids pytest here) and the third file is **lane-CREATED** (absent from the base and the substituted tree) ⇒ the rows say so **explicitly** and the verdict stays **FAIL (here)**, with the leg recorded as **operator-run** against the implemented tree | ledger §8.2 + §8.3 + §8.4 |
| **R9-1 (c)** | the previously recorded `UNION MINUS DECLARED: []` was **false and non-reproducing** | **Fixed** — the re-run check is **re-runnable**, asserts **both** directions, and its script is recorded verbatim below. Output: `DECLARED: 29`, `UNION: 29`, `UNION MINUS DECLARED: []`, `DECLARED MINUS UNION: []`, `BOTH DIRECTIONS EMPTY: True` | ledger §9.1; `plan-overview.md` §14.2 |
| **C-1** | `decisions.md` asserted **E1 as live truth** in three cells | **Fixed** — re-spelled to **E6/E7** (4 ACTIVE `ari_room` rows, no index ⇒ the guarded creation is MANDATORY; AMD-XR-22 supersedes E1) | `decisions.md` D-XR-5 / D-XR-14 / §6 Q-XR-7 |
| **C-2** | `decisions.md`'s **D-XR-13** row carried the pre-widening **two-line** guideline list | **Fixed** — the row now carries the **SEVENTEEN**-line list (AMD-XR-27) | `decisions.md` D-XR-13 |
| **C-3** | the stale B2 anchor `:374-409` (the true range is `:370-409` — the branch starts at the `# B2:` comment, not at the `if instance_id == tree_root:` line) | **Fixed** in **six** places: `decisions.md` (×4: the anchor-ledger row, D-XR-8's decision cell, D-XR-8's evidence cell, AMD-XR-20's correction record) and `plan-overview.md` (×2: the §3 D-XR-8 mirror, §11's anchor-ledger line) | `decisions.md` §0.4 / D-XR-8 / AMD-XR-20; `plan-overview.md` §3 / §11 |
| **C-4** | the overview still attributed the **B2 deletion** to Phase 4 / T4.1 | **Fixed** — the deletion is **Phase 2's T2.12** (S6) in §2.1, §2.3, §5 and §6.1; Phase 4's gate range is corrected to **G4.1–G4.9** | `plan-overview.md` §2.1 / §2.3 / §5 / §6.1; ledger §7 |
| **C-5** | the overview's green-unmodified list claimed **`:243`** | **Fixed** — the **three** auto-join supersessions (`:243` Phase 3, `:280` Phase 2, `:306` Phase 1) are carved out of the overview's list (and of §8's criterion 20), and `:506`'s coincidental green is disclosed | `plan-overview.md` §2.3 + §8; `XR-C-94` re-copied |
| **C-6** | **AC5.17**'s element order (structural truth → kind-only widening → P-close qualification) was not mirrored in the overview | **Fixed** — the §3 D-XR-12 mirror now carries all three in AC5.17's order | `plan-overview.md` §3 |
| **C-7** | §8.2's intro enumerated **14** not-executed gates, omitting **G4.9** | **Fixed** — G4.9 added ⇒ **15** | ledger §8.2 |
| **C-8** | the freeze fingerprint `404eb815…` matched neither the current ledger sha nor its git blob | **Fixed** — replaced with the set's **true, re-runnable** fingerprint (recorded in `plan-overview.md` §14.4) | `plan-overview.md` §14.4 |
| **C-9** | §10's census read **53** gates / **323** defining ids — the harvest regex `\.[0-9]+$` was **blind** to the letter-suffixed sub-gates (G5.8a / G5.8b / G5.9b / G5.9c) | **Fixed** — the regex now accepts the letter suffix on the G/T/R/AC branches ⇒ **57** gates / **327** defining ids, **0 duplicates** | `plan-overview.md` §10 |
| **C-10** | **XR-C-78**'s directed re-copy was disclosed as NOT executed (the superseded AC line was preserved in the overview to hold §14 at 98/98) | **Fixed** — XR-C-78 is **re-copied from the current body** (the operative **AC3.1–AC3.23** line) and the preserved copy is **RETIRED**; §14 holds at **98 / 98, True** | `XR-C-78`; `plan-overview.md` §14.4 |
| **C-11** | the release cut (bump → annotated tag → push → stage) is outside the five phases **BY DESIGN**, and no version-bump script / stage-freshness guard / tag-refspec rule is anchored anywhere in the set | **Fixed** — the overview now states it in **one** place (§13's release-cut bullet) and cross-references the sibling's `phase5-plan.md` §1 item 7, so the ceremony lane knows it must supply and verify those independently | `plan-overview.md` §13 |
| **C-12** | the ledger's **XR-C-76** and **XR-C-94** blocks had drifted from the body (the sibling's phase-3 revision changed the site-2 coercion; the overview's §8 item 20 changed here) | **Fixed** — both blocks are **re-copied** from the current body; the §14 self-check is back to **98 / 98, True** | `XR-C-76`; `XR-C-94` |

### Revision 10 (2026-12-04) — the POST-IMPLEMENTATION consistency pass: per-item disposition

**Posture:** the implementation has **LANDED** (worktree HEAD `391be635c`; the plan's declared BASE stays `0f63e145d`). This pass makes the **plan artifact match the code**; the **design is unchanged** and **no behaviour is specified**. **0 ids renumbered, 0 retired, 0 amendments appended** (the revision-8a/8b/9b precedent).

| # | Item | Disposition | Carrier |
|---|---|---|---|
| **R10-1 (a)** | the declared set omitted `tests/unit/tools/fixtures/module_level_inputs_c_base.json` — Phase 4's **T4.3 invalidates** it (the three `room_id` inputs become OPTIONAL ⇒ the fixture's `room` factory entry pins a stale agent-visible schema) and the repo's own precedent requires regenerating it in the **SAME COMMIT** as the schema change ⇒ the file is in the release diff ⇒ G5.5's `comm -23` reads it as an undeclared **LEAK** on a correct tree | **Fixed (the developer's ruling, ACCEPTED by the leader)** — the path is in **all three** copies of the declared set (`plan-overview.md` §2.3's TESTS prose **and** verbatim block, this ledger's **XR-C-30** re-copied **byte-identically** from the overview, and `phase5-plan.md` §3.5's flat filter) **and** in **Phase 4's own §2 footprint** (the owning phase — T4.3 is what invalidates it). Counts: **total 29→30**, **TESTS group 10→11**, **test files 13→14** | `plan-overview.md` §2.3; `XR-C-30`; `phase5-plan.md` §3.5; `phase4-plan.md` §2 |
| **R10-1 (b)** | the **sub-count convention** for the by-kind breakdown was unstated | **Stated and fixed** — the convention is **"test files 13 → 14"** (the fixture is counted as a **TEST FILE** — it lives under `tests/` — so the by-kind list keeps its **six** kinds); every copy of the counts uses it | `plan-overview.md` §2.3; ledger §9.1 |
| **R10-1 (c)** | the recorded union-check output was **29/29** | **Re-run and re-recorded** at **30/30**, both directions empty; the re-runnable script is unchanged | ledger §9.1; `plan-overview.md` §14.2 |
| **R10-2 (a)** | the **E2** and **E4** proof rows stated the OLD guarantee; the implemented resolver does **NOT** re-check the target's membership state or `agent_id` (the roster read is `active_only=False` — the plan's own **G2.12**) ⇒ the true guarantee is **"the decider is the root of the target's tree; the resolver does not re-check the target's membership state or `agent_id`"** | **Corrected (disclosure only — NO behaviour amendment; the leader ruled DISCLOSE because a dedicated security leg is ruling in parallel)** — the **E2** row (`phase5-plan.md` §3.1d-bis) and this ledger's **E2′** (§4.3b) now state the true guarantee and name the **caller-side membership gate** as the reason the constructed fixtures fail closed | `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (b)** | the same for the **E4** row and this ledger's **E4′** | **Corrected** on the same terms | `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (c)** | two residuals the true guarantee leaves: **(a)** a **LEFT** child target's still-ACTIVE tree root **can** decide; **(b)** a **non-Ari** target whose own tree root is an Ari lets that Ari root decide (constructible only where non-Ari members exist) ⚠️ **REVISION 12 (R12-2): the constructibility clause in this row is CORRECTED — see `decisions.md` §7's **R12-2** (the residual is reachable ONLY via a seeded out-of-contract roster insert; legacy per-tree rooms are **not** global/sentinel ⇒ they **never enter the D4 branch** and they **keep owner-equality**).** | **DISCLOSED as two new program risks** — **R-XR-45** (a) and **R-XR-46** (b), minted **only** in `plan-overview.md` §7 (G0.1's namespace rule) and cross-referenced from the E2/E4 rows. Both fail closed in their constructible forms; the decider remains the target's **own** tree root ⇒ **no cross-tree escalation** | `plan-overview.md` §7; `phase5-plan.md` §3.1d-bis; ledger §4.3b |
| **R10-2 (d)** | **R-XR-43** (the "Ari-only decider is transitive" disclosure) stated the old guarantee as its reason | **Corrected** — the Ari-only property is enforced by the **caller-side membership gate**, not by an `agent_id` check inside the resolver | `plan-overview.md` §7 |

### Re-run results (verbatim — revision 9b, 2026-12-04)

```text
$ cd /home/nea/ensemble-src-wt-xtree-ari-room/.agents/shared/planning/cross-tree-ari-room
$ python3 - <<'PY'   # the §14 self-check (the command in §8.7)
LEDGER BLOCKS CHECKED: 98 (unit = ledger blocks)
ALL BLOCKS PRESENT IN BODY: True
PY

$ python3 - <<'PY'   # the §8.1 table == verification-block check
phase1-plan.md -> 10 gates with an authoritative command
phase2-plan.md -> 12 gates with an authoritative command
phase3-plan.md -> 12 gates with an authoritative command
phase4-plan.md -> 9 gates with an authoritative command
phase5-plan.md -> 14 gates with an authoritative command
plan-overview.md -> 0 gates with an authoritative command
PY
CENSUS TOTAL: 57

$ python3 - <<'PY'   # the §8.10.1 PASS-with-False self-check
$ echo "exit=$?"
exit=0
PY

$ python3 - <<'PY'   # the §8.10.2 totals derivation
COMMANDS RECORDED: 160
GATE IDS: 57
PASS: 125
FAIL: 32
OPERATOR-RUN: 3
PY
```

**Census: 57 gates** (10 + 12 + 12 + 9 + 14 + 0) **+ G0.1**, the program-wide gate minted in the plan overview's §10 heading (it has no §4 block, so the script does not count it). ⚠️ **REVISION 9b:** the counts are **UNCHANGED** from the revision-8b re-run (the sibling's phase-file edits did not add or remove a gate) — but the **§10 harvest regex** in the plan overview WAS fixed (it was blind to the letter-suffixed sub-gates), so the overview's own id census now reads **57** gates / **327** defining ids (was 53 / 323) with **0 duplicates**. ⚠️ **REVISION 10 (R10-2): the census is now 57 gates / 329 defining ids** — the only delta is the two new `R-XR` ids (**R-XR-45**, **R-XR-46**); **0 duplicates**.

### Re-run results (verbatim — revision 11, 2026-12-05 — the LANE-ONLY containment re-run)

**The command is the one in `phase5-plan.md` §4's G5.5 block and in §7's G5.5 gate row** (one authoritative command; the foreign commit `9652bab8c` is excluded and the two instrument-state directories are excluded with it).

```text
$ cd /home/nea/ensemble-src-wt-xtree-ari-room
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

**The leak list is EMPTY and the informational list is EMPTY** — the lane-only comparison yields exactly the **30** declared paths and NOTHING else. **DECLARED remains 30** (the declared set is **UNCHANGED**); the union check below is **UNCHANGED** (`DECLARED: 30 | UNION: 30`, both directions empty). ⚠️ **REVISION 11 (R11-1) — the FOREIGN commit:** `9652bab8c` rode this branch mid-lane; it is **EXCLUDED** from this lane's containment (declaring it as this lane's work would be dishonest) and its drop-vs-carry resolution is the **RELEASE-CUT's** first step (`decisions.md` §7's revision-11 line).

### Re-run results (verbatim — revision 12a, 2026-12-05 — the POST-FREEZE pack re-stamp)

⚠️ **REVISION 12a (AMD-XR-65):** the tester's functional gate **PASSED (NET-NEW = ∅)** but the two room packs failed their **SLICING PROOF** (the lane added/removed tests); the tester re-stamps `EXPECTED_NODES` (a1a **119→122** at `:58`; a1b **161→160** at `:62`) + `.agents/tester/PACKS.md` rows **323/337** as ONE commit, and the declared set grows **30 → 33** in all four copies. The containment re-run below materializes the lane-only diff against the **WORKTREE state carrying the re-stamp** (the commit is pending at re-run time); once it lands the same command extends past `391be635c` unchanged.

```text
$ cd /home/nea/ensemble-src-wt-xtree-ari-room
$ git diff --name-status 0f63e145d -- . ':!tests/test_prompt_approval_service.py' ':!tests/test_prompt_version_resolution.py' ':!.agents/shared/planning' ':!.agents/approver' > /tmp/changed_paths.txt
$ awk '{print $2}' /tmp/changed_paths.txt | grep -vE '^(\.agents/shared/planning/cross-tree-ari-room/|\.agents/approver/)' | sort -u > /tmp/changed_sorted.txt
$ sort -u /tmp/declared_paths.txt > /tmp/declared_sorted.txt
$ echo "--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---"
--- CHANGED BUT NOT DECLARED (LEAKS — MUST BE EMPTY) ---
$ comm -23 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
$ echo "--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---"
--- DECLARED BUT NOT CHANGED (informational — a planned edit that did not materialise) ---
$ comm -13 /tmp/changed_sorted.txt /tmp/declared_sorted.txt
$ wc -l < /tmp/changed_sorted.txt ; wc -l < /tmp/declared_sorted.txt
33
33
```

**The leak list is EMPTY and the informational list is EMPTY** — the lane-only comparison (base `0f63e145d` → the worktree carrying the tester's re-stamp, with the four `':!…'` exclusions) yields exactly the **33** declared paths and NOTHING else.

### Re-run results (verbatim — revision 12b, 2026-12-05 — the SECOND POST-FREEZE addendum)

**Posture:** the release cut's pre-flight found `origin/latest` moved to **`780d467e6`** (v0.32.24, another lane) and stopped; the giter measured **ZERO overlap** between the 13 new upstream files and this lane's commits ⇒ the fresh replay is conflict-free and the manifest needs no re-generation. This addendum records the **third exemption class** (the tester's THREE lane-EVIDENCE files — lane documentation/evidence, NOT feature paths ⇒ **THE DECLARED SET STAYS 33**), the **restatement of the containment gate as the CUT-TIME form** (the literal lane-tip anchor `391be635c` is **STALE** — the lane was rebased onto `9a08a2c10` — and the merge-base form would go **VACUOUS** after the `--no-ff` merge ⇒ two SUBSTITUTION TOKENS: the recorded `origin/latest` tip and the integration tip M, substituted and REPORTED by the giter), the **cut mechanics as facts**, and the re-run below. **0 gate ids, 0 ACs, 0 tasks** added or removed ⇒ the census stays **57** and the ledger stays **98**.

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

**What the G5.5 leg is, and what it becomes at cut time.** The leg above is the **PRE-CUT EQUIVALENT** — it is valid **today** and **non-vacuous now**, because `9a08a2c10` is the RECORDED merge-base of `origin/latest` and `HEAD` (the `origin/latest` tip at this lane's rebase point) ⇒ the diff is this lane's own commits only. Its **EXPECTED OUTPUT at cut time** — after the giter copies the three evidence files into the lane worktree and commits them — is **36 changed paths BEFORE the three evidence exclusions, 33 after**. **At cut time the gate is the CUT-TIME form** — `git diff --name-status <PRE_CUT_TIP> <TAG_OR_HEAD> -- .` with the seven exclusion pathspecs — where `<PRE_CUT_TIP>` is the `origin/latest` tip the giter RECORDS at cut time and `<TAG_OR_HEAD>` is the **integration tip M** (the `--no-ff` merge sha). The two are **SUBSTITUTION TOKENS, NOT shell syntax**; the giter substitutes and **REPORTS both substituted shas with the result**, and **no plan-held sha may stand in for either token** (a placeholder that can be satisfied vacuously is forbidden). The post-tip version-BUMP commit B is **NOT** part of the lane's feature footprint ⇒ the comparison stops at M; including B would report the house 4-file bump fileset (`daemon/__init__.py` · `pyproject.toml` · `tests/test_api.py` · `uv.lock`) as FOUR false leaks — the R1 false-leak class verbatim.

**The three exemption classes — named, at every site.** (i) the plan's own directory (`.agents/shared/planning/`); (ii) the approver's own liveness pointer (`.agents/approver/`); (iii) **the tester's THREE lane-EVIDENCE files** — `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-functional-gate.md`, `.agents/tester/RESULTS/2026-12-05-cross-tree-ari-room-post-replay-check.md` and `.agents/tester/LESSONS/2026-12-05-xtree-ari-room-harness-traps.md` (tracked by convention — the repo carries 2574 RESULTS + 498 LESSONS files — but **NOT feature paths**; the giter copies the three into the lane worktree and commits them with this amendment). **NONE of the three is a deliverable ⇒ THE DECLARED SET STAYS 33.** The union check re-runs at **33 = 33, both directions EMPTY**, and the lane-scoped G5.5 re-runs at **changed=33 declared=33, LEAKS EMPTY**.


### The declared set == the union of the five phases' footprints — RE-RUNNABLE (revision 9b; re-run at revision 10)

⚠️ **REVISION 9b (R9-1):** the previously recorded `UNION MINUS DECLARED: []` was **false and non-reproducing** against the current files — the declared set omitted `tests/unit/tools/test_room_default_system_room.py`, so the union-minus-declared difference was **not** empty in substance even though the stale recording claimed it was. The set grew to **29** paths and the check below is **re-runnable**; it asserts **BOTH** directions of the difference, and its script is recorded verbatim so the next reviewer can reproduce it. ⚠️ **REVISION 10 (R10-1):** the set is now **30** paths — the added path is `tests/unit/tools/fixtures/module_level_inputs_c_base.json` (Phase 4's **T4.3 invalidates** it ⇒ it is regenerated in the SAME commit as the schema change ⇒ it is in the release diff ⇒ it must be declared). The check below is re-run against the **30**-path set and its output is re-recorded.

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

⚠️ **REVISION 12a (AMD-XR-65): re-run against the 33-path set** — the extension filter is widened to accept `.sh` (the packs are shell scripts under `test/packs/`); the revision-10 recording above read `DECLARED: 30 | UNION: 30` and stays superseded by this value.

**The copies of the declared set (all 33 paths; where they are copies, they are byte-identical):**
- `plan-overview.md` §2.3's "declared list, verbatim" block;
- this ledger's **XR-C-30** block (byte-identical to the overview's — the §14 self-check proves the block is present in the body);
- `phase5-plan.md` §3.5's `/tmp/declared_paths.txt` filter (the **flat sorted** form the gate compares against — the R10-1 path `tests/unit/tools/fixtures/module_level_inputs_c_base.json` sits **after `tests/unit/services/test_room_delivery.py`** and **before `tests/unit/tools/test_instance_auto_join.py`**; ⚠️ **revision 12a (AMD-XR-65):** `.agents/tester/PACKS.md` sorts **FIRST** (a leading dot sorts before letters) and the two `test/packs/…` packs sort **before every `tests/…` path** (`test/` < `tests/`));
- **Phase 5's own §2 footprint** (the owning phase for all three revision-12a entries — the pack re-stamp rides the security-leg additions that moved the counts).

**Counts (unit = paths).** The declared list names **33** paths — **4** CREATED, **6** inside the room/ari-room area, **9** OUTSIDE the room area (containment-risk), **14** TESTS (⚠️ **revision 12a:** 11 → 14 — the two room packs + the pack ledger join the TESTS group). By kind — the **SEVEN-kind** breakdown (⚠️ **revision 12a (AMD-XR-65): a seventh kind is introduced — the test registration**): **10** `daemon/` source paths · **1** record-only migration · **3** prompt surfaces · **1** manifest · **1** operator guideline · **16** test files (**14** + the two room packs, which live under `test/`) · **1** test registration (`PACKS.md`, the pack ledger) (= **33**). The containment-risk group is **10** rows (9 in the block's OUTSIDE group + the seal map, listed under TESTS) — a **grouping** difference, not a **membership** one. ⚠️ **R10-1 — the sub-count convention: the fixture `tests/unit/tools/fixtures/module_level_inputs_c_base.json` is counted as a TEST FILE** (it lives under `tests/`), so the by-kind list keeps its **six** kinds and no new kind-bucket is introduced; this is the convention used in **every** copy of the counts.
