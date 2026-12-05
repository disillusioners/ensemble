# Architecture Recommendation — Cross-Tree System Ari Room (SYSTEM-LEVEL COMMISSION #2)

**Lane:** worktree `/home/nea/ensemble-src-wt-xtree-ari-room` · branch `feature/cross-tree-ari-room` · base `0f63e145d` (= v0.32.15, LIVE)
**Plan under review:** `.agents/shared/planning/cross-tree-ari-room/` — `plan-overview.md`, `decisions.md`, `technical-analysis.md`, `phase1-plan.md`..`phase5-plan.md`, `component-checklist.md` (3,803 lines)
**Commission:** Emperor "Go", 2026-12-03 — ONE cross-tree `system_kind='ari_room'` room for every Ari in every tree; sentinel/SYSTEM ownership; cross-tree delivery; root short-id identity; default `room_id`; retention confirmation.
**Status:** ARCHITECTURE REVIEW ONLY. No source edited, no commit, no build, no test run, no tag cut, **no live promote**. This document adds to the plan; it does not replace `decisions.md` (that file remains the decision authority) — every item below is an **amendment request** against it.
**Method:** 4 skill-equipped analysts (security-design ×1, data-flow-design ×2, trade-off-analysis ×1) each re-read the anchors at this worktree; architect re-verified the load-bearing claims independently at source. Anchor ledger: §8.

---

## 0. Verdict

**The design is sound at the concept level and unsound at four mechanical seams.** The three load-bearing ideas of the plan — sentinel ownership, the join carve-out, and the tree-agnostic delivery router — all hold against the actual code. What fails is the machinery the plan bolts onto them:

| # | Finding | Severity |
|---|---|---|
| **A-1** | The system-room lookup/adopt is keyed on **kind only** ⇒ PATH 1 can adopt a **legacy per-tree** room, and the carve-out (keyed on `system_kind` alone) then admits cross-tree Aris **into a tree-scoped room**. Tree-scoping is silently lost, and the default `room_id` resolves to a legacy room. | 🔴 critical |
| **A-2** | The unique index **bricks the boot** on any database holding ≥2 active `system_kind` rows: the PG mirror sits in the shared startup transaction (no exception handling), and the reconcile that would retire the duplicates runs at *first Ari spawn* — **after** boot. The self-heal is unreachable. | 🔴 critical |
| **A-3** | The carry runs **without** the global room's per-room lock, violating `join_room_in_session`'s explicit caller CONTRACT ⇒ a concurrent auto-join interleaves read→insert ⇒ `UNIQUE(room_id, member_name)` fires ⇒ **the entire reconcile aborts** and the disclosure is lost. | 🔴 critical |
| **A-4** | Under sentinel ownership the **proposal/decision path is dead**: `room_task_decision` is owner-gated, and the terminal-member notice targets `room["owner_instance_id"]` = the sentinel (no instance row) ⇒ proposals are minted and never routed; no proposal can ever be decided. | 🔴 critical |
| **A-5** | Retiring the legacy rooms leaves their member rows **ACTIVE** ⇒ every carried member renders **two** joined-room blocks (closed legacy room + global room), with a stale roster and a doubled unread count, for 14 days. | 🔴 critical |
| **A-6** | Q-XR-6's blocker is a **category error** (the runtime guard does not govern release commits; the prior lane shipped the identical edit) — and the plan's **declared footprint forbids the required seal re-pin**, so the containment gate would flag the legitimate change as a LEAK. | 🔴 critical |
| **A-7** | The model mirror, written as a plain `Index(unique=True)`, becomes a **full** unique index on fresh-PG `create_all` ⇒ post-GC re-materialization permanently bricked; it also lands in every SQLite **test** DB, reddening tests the plan does not re-pin. | 🟡 significant |
| **A-8** | The §9 security enumeration ("READ: Ari ACTIVE members only") is **false** without an operator-lane qualifier: the anchor-less `GET /api/rooms` applies no read predicate, and the messages route scopes to the owner (the sentinel, whose owner row is ACTIVE). | 🟡 significant |
| **A-9/A-10** | The disclosure is **log-only** (a crash between carry and return loses it; run 2 hides run 1's carry); the carry loop has no per-member fault isolation; T3.2 calls the repository **synchronously inside async**. | 🟡 significant |
| **A-11/A-12** | Two delivery statements in the plan are **factually false** (see §3), and the named Q-XR-3 mitigation is a **no-op**. The cross-tree CAS disclosure must be restated in consequences, not in "only addressed members are affected". | 🟡 significant |

**Recommendation: adopt the plan's architecture, with amendments A-1 … A-14 and a two-cut ship (§5).** Four of the five critical amendments (A-1, A-3, A-5, A-6) are corrections *inside* the plan's already-declared footprint. Three (A-2, A-4, A-8) require a footprint or plan amendment and are **leader rulings** (§7).

---

## 1. What survived verification

| Plan claim | Verdict | Evidence |
|---|---|---|
| The sentinel voids the owner-ancestry read leg | **VERIFIED** | `_owner_ancestry_chain` seeds `{owner}` and breaks on a missing `Instance` row (`repository.py:842-863`) ⇒ chain = `{sentinel}`. Caller 2's `owner == caller or owner in descendant_set` (`:1599-1601`) compares against a closure built by a BFS over **real rows** (`manager.py:17425-17449`) ⇒ the sentinel is never in it. |
| The explicit `system_kind` branch at the two callers is **not load-bearing** | **VERIFIED** (the plan says this itself, §1.3) | Both callers are defense-in-depth: with the sentinel, `_room_readable`'s `owner_ancestry_ok` is False for every real caller. The branch's value is legibility + assertability — worth keeping, but it must not be *relied on*. The load-bearing invariant it rests on is **"no `Instance` row can carry the sentinel id"**, enforced today only by `uuid4` minting, never by the schema ⇒ needs a pin (P-15). |
| `chatrooms.tree_root_id` / `owner_instance_id` are plain `Text, nullable=False` — **not** ForeignKeys | **VERIFIED** | `models.py:216-224`; the only FKs target `chatrooms.room_id` (`:308`, `:421`) ⇒ the sentinel violates no FK and trips no `is None` check (those guard *unresolved* roots, which stay `None`). |
| Tree-root resolvers never return the sentinel; instance ids are never nil-UUID | **VERIFIED** | `get_tree_root_id` returns `None` on a missing row (`instance/repository.py:840-858`); all four id-minting sites are `str(uuid.uuid4())`. |
| The `agent_id` carve-out is **trustworthy** | **VERIFIED** | The spawn tool's `agent_id` is a caller argument, but it is gated by `_check_team_membership` (`instance.py:3604-3611`) — "tools.allow is the canonical authorization signal". A spawning agent cannot unilaterally claim `'ari'`; the other three layers carry a registry-canonical id. `joiner_tree_root` is always DB-resolved, never caller-supplied (`instance.py:3174-3176`). |
| The delivery router is **tree-agnostic** | **VERIFIED** | `grep -cE 'parent_id\|tree_root\|root_id' daemon/services/room_delivery.py` → `0`. Every hop checked (tool gate → membership → roster-scoped target resolution → `set_injection` → `enqueue_message` → graph drain) carries no tree assumption. `_validate_subtree_target` (`instance.py:1940`) is on subtree **READ** tools only — not on this path; the team-membership gate (`:4979`) is `send_message`-only — not on this path. |
| Event-loop discipline in the delivery path | **PASS** | every DB touch goes through `asyncio.to_thread` in the service facade; `room_delivery.py` contains **no** lock at all — routing runs outside the per-room lock. One 🟢: the proposal dedup probe (`room_delivery.py:1023-1031`) now scans a **fleet-wide** log. |
| `@short-id` resolution cannot collide across trees | **VERIFIED** | resolution is an exact full-string `member_name` match with a UUID fallback (`room_delivery.py:236-240`) — never a prefix. Names are unique per room by the tier-4 registry + `UNIQUE(room_id, member_name)` (`membership.py:215-231`, `:320-411`). In the global room uniqueness becomes fleet-wide. 🟢 only residue: a 16-hex fallback and two visually-similar hex names in one roster (legible-confusable, never mis-delivered). |
| "Prompt artifacts are DB-versioned ⇒ the edit needs the human approval lane" | **FALSE** (A-6) | `check_write` gates exactly two *runtime tool* wire sites (`filesystem.py:1985`, `:2466`); the DB is an **overrides-only** layer with no boot seeding (`prompt_version_service.py:120-152`); the file is the live fallback. Precedent: `19e4c68b1` (author `giter`) edited `rule.md` + `workflow.md` + `tools_note.md` and re-pinned both seals — LIVE in v0.32.15. |
| "The global room is effectively purge-immune while alive" | **FALSE** (A-13) | P-idle's participant set treats a missing row as **not alive** (`room_gc.py:469-530`) ⇒ the sentinel is not a live participant ⇒ the room is purge-eligible once no Ari is alive. Immunity is **conditional** on one tagged row existing (the sentinel's cursor is 0 and never advances ⇒ the cursor guard `:1645-1688` blocks the purge forever once a tagged post exists). |
| "The B2 branch is dead code under sentinel ownership" | **FALSE** (A-14) | its `_has_owner()` probe filters `room_id + instance_id + state='active'` — **not** `role='owner'` (`joined_room_context.py:383-400`) ⇒ a root Ari already in the global room makes it True ⇒ the branch returns the **false name** `'owner'`. Delete it — but for correctness, not for the plan's stated reason. |
| Per-tree room accumulation dissolves; terminal-member reclaim unchanged | **VERIFIED** | the room budget is counted by `tree_root_id` (`membership.py:296-311`, `repository.py:574-588`) ⇒ the sentinel is its own group and consumes no tree's 8-room slot. Reclaim is untouched (`joined_room_context.py:528-561`). |

---

## 2. Required amendments

Each item states **what** and **why**, with the evidence, and whether it is an in-footprint correction or a leader ruling.

### A-1 🔴 — Scope-key every system-room lookup; key the carve-out on the sentinel room, not on `system_kind`

**What.** `find_active_system_room_by_kind` (`technical-analysis.md` §3.1) must also require `tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID`. The carve-out in `validate_room_join` must require the **sentinel room** (`room.system_kind == SYSTEM_ROOM_KIND_ARI and room.tree_root_id == SYSTEM_ROOM_TREE_SCOPE_ID`), not `system_kind` alone.

**Why.** Today the lookup filters on `system_kind` + `state='active'` only. In the reconcile-fault path, PATH 1's lookup finds the **legacy per-tree** row and adopts it (phase2 T2.9d adopts whatever it finds). Because D-XR-2's carve-out is keyed on `system_kind` alone, cross-tree Aris are then admitted into a **tree-scoped** room — the exact invariant the commission orders fixed, lost silently. The same by-kind lookup makes D-XR-9's default `room_id` resolve to a legacy room (the outcome `plan-overview` §6.4 forbids). It also makes §6.4's "Phase 2 without Phase 3" row **false** as written.

**Fix has a second-order benefit.** With a sentinel-scoped lookup, the correct intermediate state becomes *"no global room ⇒ auto-join skips"* (fail-closed) instead of *"cross-tree Aris join a tree-scoped room"* (fail-open) — which repairs §6.4's row rather than contradicting it.

**Cost.** One extra predicate in three repository APIs + one extra conjunct in the carve-out. In-footprint (`repository.py`, `membership.py`). **Leader ruling: none** — this is a correctness fix inside the plan's declared design.

### A-2 🔴 — The unique index must not land in the same cut as the code

**What.** Split the index into its own cut, after the code cut is live and the legacy rows are retired: **Cut A** = constants + scope-keyed lookups + carve-out + reconcile + PATH-1 rewrite + ergonomics + prompt artifacts (no index); **Cut B** = the `.sql` file + the model mirror + the PG mirror.

**Why.** The PG mirror lands in `_ensure_postgres_columns`'s **shared statement list**, which runs in **one transaction** with **no exception handling** (`manager.py:1140`, `:9389-9395`, `:10957`) — the codebase says so itself at `:1150-1152`: *"a single bad entry there aborts the whole boot and rolls back every OTHER lane's ensure statement."* On any database holding **≥2 active `system_kind` rows** — which is exactly what today's per-tree materializer produces, one active row per Ari-bearing tree — `CREATE UNIQUE INDEX` fails, the transaction aborts, **the daemon cannot boot**, and the reconcile (runtime, first Ari spawn) can never run to retire the duplicates. The plan's own AMD-XR-1 retire-first ordering fixes only the *logical* dependency, not the *deployment* one. Evidence E1 (live prod = 1 active row) certifies today's live state only; E5 (dev = 0 rows) does not cover a multi-tree dev/demo/replica DB.

**Why the index-last cut is strictly better.** Once the code cut is live, the legacy rows are retired at runtime, so the boot-time `CREATE UNIQUE INDEX` provably meets ≤1 active row ⇒ the boot-abort hazard **and** the retire-before-create ordering constraint both disappear. The index cut is tiny and mechanical; the code cut is where the risk lives.

**Alternatives (leader call).** (i) one cut with a boot-safe statement that retires the extra active rows in the same boot transaction — this puts **data DML** into `_ensure_postgres_columns`, which is documented ADD-only, and needs the doctrine amended; (ii) a **fail-soft separate ensure** for the index (the memoir-lane precedent at `manager.py:1156-1161`) — this contains the failure but still leaves the index **absent** on a database with duplicates, so the "unique on system_kind" invariant would be **code-level only** until an operator runs the reconcile; (iii) a pre-deploy operational step (retire legacy rows before promoting) — offloads the risk to the operator and needs a runbook + a DB read to verify.

**Cost.** Two release cuts instead of one; the "unique on system_kind" invariant is code-level until Cut B. **Leader ruling required** (risk appetite; the project's stated "prefer speed over maximal safety" preference pushes toward (i), the boot-abort hazard pushes toward two cuts). **My recommendation: two cuts (iii as a belt).**

### A-3 🔴 — The carry must hold the global room's per-room lock

**What.** Take the global room's per-room lock inside the materialize lock for the carry (the plan's own declared ordering, materialize → room).

**Why.** `join_room_in_session`'s docstring CONTRACT is explicit (`membership.py:337-341`): *"the caller MUST hold the per-room lock … so concurrent same-room joins cannot interleave read→insert; the `UNIQUE` constraint remains the DB-level backstop and surfaces as `MemberNameCollisionError`."* Phase3 T3.2 carries without it ⇒ a concurrent PATH-2 auto-join interleaves the naming read→insert ⇒ `UNIQUE(room_id, member_name)` fires ⇒ **the whole reconcile aborts** (T3.2's loop has no per-member guard) and the disclosure is lost.

**Note the wedge is not violated:** the "never `join_room` under a lock" rule is about the *service* method `join_room` (it re-acquires the non-reentrant lock). `join_room_in_session` takes no lock itself — so holding the lock **around** it is the correct form. The plan's body contradicts its own ledger here (POK `plan-body-ledger-agreement`): `analysis §3.2/§4` and `decisions §4 constraint 4` say the reconcile takes the per-room lock; T3.2's code does not.

**Cost.** One lock acquisition in the declared ordering. In-footprint (`joined_room_context.py`, `membership.py`). **Leader ruling: none** — body/ledger alignment.

### A-4 🔴 — Restore the proposal/decision authority in the system room

**What.** In a `system_kind='ari_room'` room, the proposal authority is the **member's own tree root**, not the room owner: re-point the terminal-member notice target and the `room_task_decision` owner gate at the member's tree root (`get_tree_root_id(member_instance_id)`).

**Why.** The sentinel owns the room, and the code treats "the owner" as a **live instance** in two functional places:
- `room_delivery.py:909` — `parent_iid = room["owner_instance_id"]` ⇒ the sentinel ⇒ `get_instance_status(sentinel)` finds no row ⇒ `parent_status` is None ⇒ the notice is **never routed** (the terminal branch's `parent terminal → durable pending` path, `:1163-1166`). Every tree's terminal-member proposals become undeliverable simultaneously.
- `room.py:1210` — `if room.get("owner_instance_id") != caller_instance_id:` ⇒ **nobody can ever decide a task proposal** in the global room.

Today the room owner **is** the tree root, so re-pointing at the member's tree root **restores today's semantics exactly** rather than inventing new ones — and it grants nothing to non-members (the tree root already governs its own subtree).

**Alternative.** Accept the loss and disclose it in D-XR-11. That is a *functional* decision, not an engineering one, and the commission's item F covers delivery but not the proposal path — shipping it silently broken is itself a decision.

**Cost.** `daemon/services/room_delivery.py` is **not** in the declared footprint ⇒ a footprint amendment. One tree-root lookup per terminal proposal + one owner-gate branch. **Leader ruling required** (fix vs accept-and-disclose).

### A-5 🔴 — Retiring the legacy rooms must not leave a second joined-room block

**What.** Keep the legacy membership rows ACTIVE (preserving Q-XR-5's 14-day readability) **and** filter closed rooms out of the joined-room block; **or** mark the legacy rows `left`.

**Why.** `list_member_rooms` filters **membership** state only (`repository.py:811-838`), and the block builder calls it with `active_only=True` (`joined_room_context.py:828-838`) ⇒ a carried member renders **two** blocks — the closed legacy room (stale roster, its own digest, its own unread count) plus the global room — for up to 14 days, until P-close purges the legacy room. The block budget (`ROOM_BLOCK_MAX_CHARS=4000`) is shared between them.

**The trade-off is real.** Marking the rows `left` removes the double block, but the read predicate grants access to **active** members only (`repository.py:884-887`) ⇒ the carried member **loses** the legacy room's readable history — which is exactly what Q-XR-5 ("retire-closed, readable 14d") promises. So the two options trade *noise* against *history*.

**Recommendation.** Leave the rows ACTIVE and filter closed rooms out of the block — it preserves both promises and stays inside the declared footprint (`joined_room_context.py`). **Leader ruling:** the block-content contract changes, so the leader should ratify the choice.

### A-6 🔴 — Q-XR-6: the prompt edit is in scope for this lane; the fallback is invalid; the footprint must widen

**What.** (i) Perform the prompt-artifact update in this lane by the same mechanism the prior lane used; (ii) drop the "ship stale" fallback; (iii) extend the declared footprint.

**Why.**
- **The premise is wrong.** `check_write` guards two *runtime tool* wire sites (`daemon/tools/filesystem.py:1985`, `:2466`); it does not guard a release commit. The DB is an **overrides-only** layer with no boot seeding (`prompt_version_service.py:120-152`: *"the template file stays the live fallback"*) — the file is authoritative at the release level. Precedent: `19e4c68b1` (author `giter`, LIVE in v0.32.15) edited `rule.md` + `workflow.md` + `tools_note.md`, re-pinned both seals, and regenerated the 217-row manifest in **one commit**.
- **The footprint forbids the fix.** The seal map lives in `tests/test_chart_image_delivery_e2e.py` (`SEALED_SHA_BASELINES`, `agents/ari/rule.md` at `:1518`, `agents/ari/workflow.md` at `:1461`). That file is **not** in §2.3's allowlist ⇒ the containment gate (T5.5) flags the required change as a **LEAK** (R-XR-18) and AC5.7 fails.
- **The fallback fails the lane's own criteria.** AC5.6 requires the re-sealed manifest row *in the same commit*; §2.3 simultaneously declares `rule.md` + the manifest as release-MODIFIED paths ⇒ the plan contradicts itself.
- **The doctrine is in four surfaces, not one.** `rule.md:270-271` (the plan's target, nearly inert — the default `room_id` still reaches the right room), **`workflow.md:381`** (SEALED: *"There is ONE predefined Ari Room per tree root (tree-scoping is the technical limit of 'one room')"* — the **load-bearing** falsehood: after the lane the roster shows foreign-tree members, a situation the Ari has been told cannot exist), `tools_note.md:1085` and `:1115`, and `docs/guidelines/guideline-ari-room.md` (operator doctrine). Fixing only `rule.md` leaves the fleet mis-taught in the surface that matters most.

**Exact steps (mirroring `19e4c68b1`).** Edit the sentences → re-pin the seal map entries in `tests/test_chart_image_delivery_e2e.py` (with the prior-value comment lines the house style keeps) → regenerate the baseline via `scripts/protection/generate_prompt_artifact_baseline.py` (row `:30` changes; **the row count stays 217** — no count pin bump) → verify with `--check --tree .`, `wc -l` = 217, the pinpoint loop `manifest == seal == sha256sum`, and the duty / grant-pin / `TestPhaseDDoesNotModifySealedArtifacts` / aegis-baseline tests. **Do not touch** `SEAL_REPINNED_BASE_VALUES` / `SEAL_UNTOUCHED_BASE_VALUES` (historic bases). The `## Reporting Anomalies` block is at **`:333-337`** (not `:323-327`) and its pinned sha `da18f1f9…` is unaffected by an edit at `:270` — verified.

**Cost.** Footprint amendment: `tests/test_chart_image_delivery_e2e.py`, `agents/ari/workflow.md`, `agents/ari/tools_note.md`, `docs/guidelines/guideline-ari-room.md` (+ their manifest rows `:32`/`:33` and the seal entry `:1461`). **Leader ruling required** (a plan amendment, not an implementer judgement).

### A-7 🟡 — The model mirror needs dialect where-predicates; the test-DB blast radius must be re-pinned

**What.** The `__table_args__` mirror must carry the partial predicate per dialect (`sqlite_where=` / `postgresql_where=`), and the unit tests that create two active `ari_room` rows must be re-pinned **in the same cut** as the mirror.

**Why.** `__table_args__` today holds plain `Index` objects (`models.py:198-207`) and `text` is not imported (`:62-69`). A bare `Index(..., unique=True)` is a **full** unique index ⇒ on fresh-PG `create_all` it would forbid a second `ari_room` row **in any state** ⇒ post-GC re-materialization permanently bricked — the exact failure the partial predicate exists to prevent. Separately, the model index is emitted into every **SQLite test** database ⇒ tests that legitimately create two active `ari_room` rows go RED from the index cut onward: `tests/unit/tools/test_instance_auto_join.py:259`, `:294`, `:319`, `:321`, `:385`; `tests/unit/repositories/test_room_repository.py:1238`, `:1244`. None of these appear in the plan's re-pin list.

**Cost.** In-footprint (`models.py`) + a re-pin list addition. **Leader ruling: none** (additive to the plan's own parity discipline).

### A-8 🟡 — The security enumeration needs the operator-lane rows, disclosed not filtered

**What.** Amend the §9 enumeration to state that the global room inherits **two pre-existing operator postures** widened from per-tree to fleet-wide, and pin them:
- the anchor-less `GET /api/rooms` (`list_all_rooms_with_extras`, `repository.py:1527-1539`) applies **no read predicate** ⇒ the system room's row, roster and member ids are visible to `instances:read` callers;
- `GET /api/rooms/{id}/messages` with an omitted `instance_id` scopes to the **owner** (`routers/rooms.py:514-517`) ⇒ the sentinel's owner row is ACTIVE ⇒ the global room's messages are readable through that posture.

**Why.** §9's "READ: Ari ACTIVE members (any tree) only" is false as written, and negative proof #7 ("tree lists never contain the system room") covers only the **tree** route — citing it as covering the anchor-less list would be a false certification.

**Cost.** Disclosures + two proofs; **no new auth surface** (the commission forbids it). Filtering the system room out of the anchor-less list would be a *new* predicate on an operator surface ⇒ **leader ruling** if wanted; my recommendation is disclose + pin, not filter.

### A-9 / A-10 🟡 — Durable disclosure, per-member fault isolation, event-loop discipline

**What.** (i) Persist the four-list disclosure (not log-only) so a crash cannot hide a carry; (ii) wrap the carry's per-member step so one failure cannot abort the whole reconcile; (iii) call the repository through the async facade (`asyncio.to_thread`) inside the reconcile; (iv) extend the disclosure with what it currently omits.

**Why.** T3.3 logs only: a crash between the carry and the return loses the disclosure, and run 2's empty `members_carried` **actively hides** run 1's carry; T3.3's `except` discards the partially built dict. T3.2's loop has no per-member guard. T3.2 calls `list_system_rooms_by_kind` / `retire_system_room` / `list_active_member_rows` **synchronously inside an async function**, violating `decisions §4 constraint 4` (every DB touch via `to_thread`). The four lists also under-disclose: legacy rooms **already closed** before the run (enumerated under "ANY state" but never disclosed), members with `agent_id IS NULL` (mislabelled as non-Ari — they are *unidentified*), missing-row vs terminal collapsed into one reason string, and the legacy→new member-name mapping.

**Cost.** In-footprint (`joined_room_context.py` + the reconcile). **Leader ruling: none** — but the *persistence target* for the disclosure (instance metadata / a room audit row / shared KV) is a small design choice the implementer may make within the footprint.

### A-11 🟡 — Correct the `to:` delivery statements; the Q-XR-3 mitigation as named is a no-op

**What.** Rewrite the plan's delivery statements and the Q-XR-3 disposition. Keep `to:` best-effort for v1; fix the **text**, not the code.

**Why — two plan statements are factually false:**
1. *"digest routing is a durable enqueue"* (phase5 T5.3) — **false**. For an alive recipient the addressed lane returns `"digest_only"`: **no injection, no enqueue, no cursor write** (`room_delivery.py:984-991`). The only durable carrier is the `room_messages` row itself; the boot re-derivation covers **tagged** rows only (`repository.py:1692-1715`). An addressed post to a live member has **no per-recipient delivery mechanism**.
2. *"the addressed lane never advances the delivered cursor ⇒ unread counts grow with global volume"* (`decisions.md:295`, `phase5-plan.md:98`) — **a false causal link**. Unread counts `seq > last_read_seq` (`repository.py:1162-1165`); the delivered cursor writes a **different column**, `last_delivered_seq` (`:1183-1189`). **The mitigation the leader named — "per-recipient cursor advance on the addressed lane" — would change nothing.** (It is also already false as a statement: the terminal branch *does* advance it, `:911`.)

**Characterization (the leader's question).** The digest is the **last 3 rows of the whole room** (`joined_room_context.py:103`, `:865-870`; the repo filter is `seq > after_seq`, `repository.py:1136`) — not per-recipient, no addressing/tag/tree filter. The window is displaced by **3 posts per recipient-turn**, independent of trees×Aris; the failure probability rises linearly with fleet post volume, and every recipient independently loses the addressed traffic between turns. Concretely: at seq 100 tree A posts `to:` tree-B's Ari; seqs 101–103 land before B's next turn ⇒ B's block renders 101/102/103 and **seq 100 is absent** — no wake, no durable per-recipient row, no attributable unread signal. The `@`/tagged lane is unaffected (a real interrupt), so `to:` is best-effort **by construction**.

**Is there a cheap in-scope mitigation? No.** Enlarging `ROOM_DIGEST_LAST_N` only moves the cliff (and the block budget binds). Per-recipient digest scope is a **new read path** (the data already exists — `room_messages.addressed_members` JSONB, `models.py:464-467` — so no schema change, but it is new behaviour surface the KEEP list forbids). A durable enqueue on the addressed lane reuses the queue path (no schema change) but **turns `to:` from passive to waking** — a **product** decision, not an engineering one.

**Cheap, in-scope, no-new-surface mitigation (recommend adopting).** One operational rule in the prompt: *a `to:` is a **route**, not a delivery — it surfaces only if it is still in the room's recent window; use `@` when the work genuinely needs the recipient now.* Plus: treat an `unresolved` addressing warning as a **delivery failure to report**, not a no-op.

**Cost.** Text corrections + one prompt sentence (A-6's commit). The product question (`does `to:` wake the next turn?`) is a **leader/Emperor ruling** and is out of this commission's scope.

### A-12 🟡 — Restate the cross-tree CAS disclosure in consequences

**What.** Replace "only deliberately addressed members are affected" with a consequence-level disclosure.

**Why.** The CAS's *unique* contribution is `waiting` → `running` — it destroys the "awaiting next user input" posture of a **foreign-tree** instance on a bare @-mention. The `idle` / `waiting_children` → `running` displacement is **inherent to the enqueue** (`instance_messaging.py:2971-2976`), not to the CAS ⇒ it is *not* a new cross-tree widening, but it does break two foreign-tree control-plane premises: the RDRS recovery feed treats "the candidate's own WC status" as its **premise** (`report_delivery_recovery.py:1981-1998`), and the stale-paused sweep calls that posture "bus-owned" (`stale_pause_sweep.py:271-285`). The displaced parent is **not self-healing** — the stale-running sweep skips any `running` instance holding a non-terminal message row (`stale_running_sweep.py:67-76`), and the room enqueue creates exactly such a row.

**Also (W3).** On the enqueue lane the source is `internal_agent:<author_instance_id>` (`room_delivery.py:866-868`) ⇒ a cross-tree room post reaches the recipient **as an ordinary agent-to-agent dispatch**; the room attribution survives only in the queue row's metadata (`instance_messaging.py:2789`), not in the recipient's in-context message ⇒ the recipient cannot tell a room post from a direct instance message, eroding the very rule the commission invokes. The **interrupt** lane is correct (`source="room:…"` reaches `additional_kwargs["source"]`, `graph.py:9178-9182`).

**Cost.** Disclosure rewrite (free). Two optional, footprint-amending fixes: (i) guard the cross-tree CAS against `waiting`/`waiting_children`; (ii) carry the room source on the enqueue lane. **Leader ruling** on whether a foreign-tree room post may displace a foreign instance's bus-owned posture.

### A-13 🟡 — Retention: state the residual precisely

**What.** Rewrite D-XR-12's "effectively purge-immune" claim. **No purge is designed** (the commission's instruction).

**Why.** Per-tree accumulation **dissolves** (verified: the budget is counted by `tree_root_id`; the sentinel is its own group ⇒ it consumes no tree's 8-room slot and is never blocked by one). The residual is: (i) the global room's `room_messages` log is **unbounded** — there is no per-room cap and no history sweeper for *any* room; (ii) the room **is** P-idle-purgeable when no Ari is alive and no tagged message exists, because a missing row counts as **not alive** (`room_gc.py:469-530`) and the sentinel has no row; (iii) immunity is therefore **conditional on one tagged row** — the sentinel's cursor is 0 and never advances, so the cursor guard (`repository.py:1645-1688`) blocks the purge forever once any tagged post exists. After a purge, re-materialization mints a **new room id** (the id in the joined-room block changes; any stored id dies). Reads stay bounded (digest 3×160 chars; read limit 50/200; post body ≤4000; per-turn post budget).

**Cost.** A wording correction + the Phase-5 retention statement. **Leader ruling: none** (the bound stays deferred per Q-XR-4).

### A-14 🟢 — Smaller corrections to fold in

1. **Effective member cap is 15, not 16** — `ROOM_MAX_MEMBERS=16` counts ACTIVE rows **owner included** (`membership.py:11`, `:39`) ⇒ the sentinel's seat costs one Ari seat. Q-XR-1's "keep 16" should read "keep 16 ⇒ 15 Ari seats".
2. **The B2 branch is not dead code** — its `_has_owner()` probe is instance-scoped, not role-scoped (`joined_room_context.py:383-400`) ⇒ a root Ari already in the global room makes it True ⇒ the branch reports the **false** name `'owner'`. Delete it for correctness; fix D-XR-8's stated justification.
3. **`retire_system_room` fires no `room_closed` lifecycle broadcast** (`close_room` fires it via `service.py:245-259`) ⇒ SSE subscribers never learn the legacy room closed.
4. **Join/leave events land on the sentinel's dead stream** (`membership.py:388-405`, `:515`) ⇒ global-room roster changes are event-invisible; orphan `event` rows accumulate (no FK).
5. **`@system` resolves to the sentinel** (`room_delivery.py:208-248`) ⇒ a permanently deferred tagged row (noise, no leak).
6. **The global room's SSE anchor 404s** (`routers/messages.py:1040-1049` — `manager.get_instance(sentinel)`).
7. **Rollback hazard**: rolling back to the old binary with the index live ⇒ the old per-tree `create_room` violates the index ⇒ auto-join degrades to a stamped skip (fail-closed, no crash) — operator-visible, must be in the rollback runbook.
8. **The legacy room's roster stays as it was** after retire (no member-row change) — the other half of A-5.

---

## 3. UNSOUND in the plan (consolidated)

| # | Plan statement | Verdict | Correction |
|---|---|---|---|
| U-1 | `technical-analysis` §3.1 / phase2 T2.9d: the system-room lookup filters `system_kind` + `state='active'` | **unsound** | scope-key it (A-1) |
| U-2 | `decisions.md` §2.7 / AMD-XR-1: retire-first resolves the create-vs-index deadlock | **unsound as a deployment story** | the boot-time index still fails first (A-2) |
| U-3 | `plan-overview` §6.4 row "Phase 2 without Phase 3" ("cross-tree Aris still cannot join", "the per-tree rooms are orphaned") | **false** | under the specified by-kind adopt + kind-only carve-out, cross-tree Aris **do** join a tree-scoped room — repaired by A-1 |
| U-4 | `phase5` T5.3: "digest routing is a durable enqueue" | **false** | the addressed lane does nothing for an alive member (A-11) |
| U-5 | `decisions.md:295` / `phase5:98`: "the addressed lane never advances the delivered cursor ⇒ unread counts grow" | **false causal link** | unread is read-cursor based (A-11) |
| U-6 | `decisions.md` D-XR-12 §2.12: "the global room is effectively purge-immune while alive" | **false / conditional** | A-13 |
| U-7 | `decisions.md` D-XR-8 §2.8: the B2 probe "can never be True" | **false** | A-14.2 |
| U-8 | `decisions.md` D-XR-13 / Q-XR-6: the file edit "is refused at runtime … MUST go through the human-session approval lane … this lane cannot complete it alone" | **category error** | A-6 |
| U-9 | `decisions.md` D-XR-11 / §2.11: cross-tree disclosure = "only deliberately addressed members are affected" | **understates consequences** | A-12 |
| U-10 | `decisions.md` §2.11: the terminal-member notice is described as going to the member's "parent" | **misnamed** — it targets the **room owner** | A-4 |
| U-11 | `technical-analysis` §9: "READ: Ari ACTIVE members (any tree) only" | **false without the operator-lane qualifier** | A-8 |
| U-12 | `plan-overview` §2.3: the declared footprint (no seal map; no `room_delivery.py`) | **unsatisfiable** with the plan's own acceptance criteria | A-6 / A-4 |
| U-13 | `decisions.md` §2.3 "215-row manifest"; `test_anomaly_report_duty_prompts.py` path (×4 sites); duty block at `:323-327` | **citation drift** | 217 rows; `tests/unit/` (no `tools/` segment); `:333-337` |
| U-14 | `phase3` T3.2: the carry runs without the per-room lock, while `analysis §3.2/§4` + `decisions §4 constraint 4` say it takes it | **body↔ledger mismatch** (POK `plan-body-ledger-agreement`) | A-3 |
| U-15 | `phase3` T3.3: the disclosure is logged only; T3.2 has no per-member guard | **loss without disclosure** | A-9 |
| U-16 | `decisions.md` §2.4 / D-XR-5: "model mirror at `models.py:198-207`" | **underspecified** — a bare `Index(unique=True)` is a full index | A-7 |
| U-17 | `phase5` T5.1 proof #10 (`test_global_room_cannot_be_closed`) | **can pass vacuously** — the tool refuses first (`TOKEN_NOT_OWNER`, `room.py:1303-1310`); the repo's `RoomNotOwnerError` is layer two | pin both layers |

---

## 4. Definitive security matrix + negative proofs

**Who can join the system room:** `agent_id == 'ari'` only — two independent gates must both hold: the auto-join gate (`ARI_ROOM_JOIN_AGENT_IDS`, `joined_room_context.py:131-133`, `:191-192`) **and** the predicate carve-out (A-1, sentinel-scoped). There is **no `room_join` tool** (verbs are exactly `room_create`, `room_post`, `room_read`, `room_task_decision`, `room_close`, `room_set_working_tags` — `room.py:137-147`); the only join surfaces are the spawn machinery (`_prepare_room_join`, `auto_join_best_effort`) and the reconcile carry.

**Who can read / post:**

| Principal | JOIN | READ (tools + digest) | POST | `room_task_decision` | CLOSE | working tags |
|---|---|---|---|---|---|---|
| Ari **member** (any tree) | admitted (carve-out) | **YES** (`is_active_member`) | YES (membership gate `room.py:704-715`) | NO (owner-gated; A-4 re-points this) | NO | YES (kill-switch first, `room.py:1081-1089`) |
| Ari **non-member** (any tree) | via auto-join / explicit path | **NO** (`RoomNotFoundError` fail-closed, `repository.py:905-910`) | NO (`TOKEN_NOT_A_MEMBER`) | NO | NO | NO |
| non-Ari (any tree, incl. a member's descendant) | refused (`RoomJoinCrossTreeError`, byte-identical tree-scoped text) | **NO** | NO | NO | NO | NO |
| operator (`instances:read`) | — | **operator lane** (A-8: anchor-less `/rooms` exposes the row+roster; the messages route scopes to the owner) | — | — | — | — |

**Invariants the design now rests on (each needs a pin):**
- **I-1** No `Instance` row can ever carry the sentinel id (uuid4 minting only — no schema guard). ⇒ **P-15**.
- **I-2** The sentinel owner grants no ancestry read (chain = `{sentinel}`). ⇒ the plan's proof #5.
- **I-3** The carve-out requires an affirmative, registry-gated `agent_id == 'ari'`. ⇒ **P-20**.
- **I-4** An unresolved tree root still refuses (the carve-out waives tree *scoping*, not tree *resolution*). ⇒ the plan's proof #8.
- **I-5** `_room_readable` is byte-identical; the two callers' branches can only ever *narrow*. ⇒ the plan's proof #6.

**Negative proofs the security leg must produce.** The plan's ten (technical-analysis §1.5/§9) are sufficient in kind; add these ten and sharpen two:

| id | Proof | Expected |
|---|---|---|
| P-11 | `test_operator_list_all_shows_system_room` | anchor-less `GET /api/rooms` → the sentinel row **present** with roster — asserted and disclosed (A-8) |
| P-12 | `test_operator_messages_read_via_owner_scope` | `GET /api/rooms/{gid}/messages` without `instance_id` → 200 (sentinel member row); with a non-member `instance_id` → 404 |
| P-13 | `test_room_task_decision_refused_on_system_room` | member Ari ⇒ `TOKEN_NOT_OWNER` (or, after A-4, the tree-root decision path) |
| P-14 | `test_membership_not_hereditary` | a **descendant** of a member (non-Ari or Ari) ⇒ `RoomNotFoundError` on read / `list_members` / `unread_count` |
| P-15 | `test_sentinel_id_is_unmintable` | no `Instance` row can carry the sentinel; `get_tree_root_id` / `get_tree_ids_permanent` never return it |
| P-16 | `test_concurrent_materializer_adopts` | two concurrent creators ⇒ the loser's `create_room` raises **base `RoomError`** (NOT `MemberNameCollisionError` — `repository.py:250-269`, `:600`) ⇒ the belt re-looks-up and adopts ⇒ exactly one active row. **Note:** the plan's "catch IntegrityError" is wrong about the mechanism — `create_room` never lets a raw `IntegrityError` escape. |
| P-17 | `test_index_creation_survives_legacy_rows` | a DB seeded with ≥2 active `ari_room` rows ⇒ **boot must not abort** (this is the A-2 gate) |
| P-18 | `test_reconcile_never_carries_non_ari` | live-Ari ⇒ carried; terminal-Ari ⇒ skipped; live non-Ari ⇒ skipped; **`agent_id IS NULL` ⇒ skipped** (fail-closed, and disclosed as *unidentified*, not *non-Ari*) |
| P-19 | `test_non_ari_post_existence_oracle` | a non-Ari posting to the global id ⇒ `TOKEN_NOT_A_MEMBER` (the read side stays ambiguous) — document the disclosure |
| P-20 | `test_spawn_team_gate_precedes_ari_claim` | a caller whose registry team lacks `'ari'` ⇒ spawn `agent_id='ari'` refused at `_check_team_membership` |
| **P-7′** | `test_tree_lists_never_contain_system_room` | sharpen: scope the assertion to the **tree** route; P-11 covers the anchor-less route |
| **P-10′** | `test_global_room_cannot_be_closed` | sharpen: pin **both** layers — the tool's `TOKEN_NOT_OWNER` (`room.py:1303-1310`) *and* the repo's `RoomNotOwnerError` (`repository.py:668-671`) — or the test passes vacuously |

---

## 5. Ship rule and phase ordering (the leader's explicit question)

**Recommended ship shape — two cuts, everything else together.**

| Option | Complexity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **P — plan as written** (one cut: index + code) | Low | Low — the index makes every tree's per-tree materialization fail | Low — the footprint omits the seal map and `room_delivery.py` | **High** — boot-abort on multi-tree DBs; A-1's by-kind adopt loses tree-scoping silently | Low | ❌ not implementation-ready |
| **A — two cuts** (Cut A code + reconcile + ergonomics + prompt set; Cut B the index) | Med | High — the index lands when ≤1 active row is guaranteed | High — one cut per risk class; the index cut is mechanical | Med — the uniqueness invariant is code-level until Cut B | Med (two releases) | ✅ **recommended** |
| **B — one cut, boot-safe statement** (retire extras inside the boot transaction) | Med | Med | Low — puts data DML into a documented ADD-only method | Med — the DML-in-schema-method doctrine is broken; a failure inside that statement can abort other lanes' DDL | Low (one release) | Acceptable if the leader amends the ADD-only doctrine; otherwise ❌ |
| **C — one cut + operator pre-step** (retire legacy rows before promote, runbook) | Low | Low | Med — the invariant depends on an operator step | Med — a missed pre-step = boot abort | Low + operator attention | Belt only, never alone |

**Cut A ordering for one developer** (each step lands green; the plan's own §6.4 intermediate states are respected *given A-1*):

1. **A-1 first** — sentinel/kind constants + scope-keyed lookups + the sentinel-scoped carve-out (`models.py`, `repository.py`, `membership.py`, `service.py`). Without this, every later step can silently adopt a legacy room.
2. **Reconcile + PATH-1** — global lock key, retire→ensure→carry, **A-3** (per-room lock), **A-9/A-10** (per-member isolation, durable disclosure, `to_thread`).
3. **`agent_id` propagation (4 layers)** + the non-Ari refusal path.
4. **Root identity** — delete the B2 branch (A-14.2), roots join by short id, `role='child'`.
5. **Ergonomics** — optional `room_id` + the factory resolver (fail-closed, before any repository call) + the `room id:` block line.
6. **A-4** — proposal authority re-pointed at the member's tree root (footprint amendment).
7. **A-6** — prompt-artifact set: the four doctrine surfaces + the seal map + the regenerated manifest.
8. **Security leg + proofs** — P-1..P-20 + the corrected §9 enumeration (A-8).
9. **Containment gate** — the changed-path list, widened to the A-4/A-6 footprint amendments.

**Cut B (after Cut A is live and the legacy rows are retired):** the `.sql` (live DOWN on both drivers) + the model mirror **with dialect where-predicates** (A-7) + the PG mirror in a **fail-soft separate ensure** (the memoir-lane precedent) + the SQLite test-DB re-pin list.

**Why not "everything together"?** The index is the only element that (a) can brick the boot, (b) reddens unit tests outside the plan's re-pin list, and (c) carries the model-mirror trap. It is also the smallest, most mechanical element. Separating it removes three hazards without touching the design's substance. **The commission's "unique on system_kind" requirement is met across the two-cut sequence, not within one cut.**

**Ship together within Cut A** — A-1, A-3, A-4, A-5 and the prompt set are all preconditions for the others: a global room without a sentinel-scoped lookup, without the proposal authority, or without the corrected doctrine is worse than the status quo (the fleet is mis-taught *and* the room is half-dead).

---

## 6. Scope expansions — flagged, NOT absorbed

| # | Expansion | Why it is out | Owner |
|---|---|---|---|
| S-1 | Make `to:` wake the recipient (durable enqueue on the addressed lane) | changes `to:` from passive to waking — a **product** decision with fleet-wide cost; the commission's item F asks that routing *work*, not that `to:` become reliable | Emperor / product |
| S-2 | Per-recipient digest scope (read the `addressed_members` JSONB) | a **new read path / behaviour surface**; the KEEP list forbids unprompted surface (no schema change needed — `models.py:464-467`) | leader |
| S-3 | A protected-target registry for room delivery | **new auth surface** — explicitly forbidden by the commission's KEEP list (and none exists today) | out of scope by ruling |
| S-4 | A message-history bound / purge for the global room | the commission says do not build a purge unprompted (Q-XR-4 deferred) | deferred by ruling |
| S-5 | A room-listing tool for agents | would leak unreadable rooms' titles/messages (prior-lane hard constraint 3) | out of scope by ruling |
| S-6 | An owner-election policy for the global room | needed **only** if the proposal path is *not* re-pointed (A-4); with A-4 the member's tree root is the authority and no election is needed | contingent on A-4 |
| S-7 | Raising the member cap / a `SYSTEM_ROOM_MAX_MEMBERS` | Q-XR-1 — Emperor-level; note the effective cap is **15** Ari seats (A-14.1) | Emperor |
| S-8 | Guarding the cross-tree CAS against `waiting`/`waiting_children` | changes same-tree semantics too (the enqueue does the `waiting_children` flip anyway) ⇒ a product call, not a local fix | leader (A-12) |
| S-9 | An operator pre-step to retire legacy rows before promote | belt for A-2 only; never a substitute | operator runbook |

---

## 7. Decisions pending (not the architect's to make)

| # | Decision | Options | My recommendation | Notes |
|---|---|---|---|---|
| **D-1** | **Index placement** (A-2) | two cuts · one cut + boot-safe statement (amends the ADD-only doctrine) · operator pre-step | **two cuts** | risk appetite; the project prefers speed, but the boot-abort hazard is a *fleet* hazard, not a ceremony-speed one |
| **D-2** | **Proposal/decision authority** in the global room (A-4) | re-point at the member's tree root · accept the loss and disclose | **re-point** (restores today's semantics exactly) | requires a footprint amendment (`room_delivery.py`) |
| **D-3** | **Legacy member rows after the carry** (A-5) | leave ACTIVE + filter closed rooms from the block · mark `left` | **leave ACTIVE + filter** (preserves Q-XR-5's readable history) | changes the block contract; the leader should ratify |
| **D-4** | **Operator-lane visibility** of the global room (A-8) | disclose + pin · filter it out of the anchor-less list | **disclose + pin** | filtering adds a predicate to an operator surface (a new auth surface) |
| **D-5** | **Prompt-artifact footprint widening** (A-6) | seal map + `workflow.md` + `tools_note.md` + the guideline doc | **widen** — the plan's fallback is invalid (it fails its own AC5.6) | a plan amendment, not an implementer judgement |
| **D-6** | **`to:` semantics** (A-11/S-1) | best-effort (v1) · wake-on-addressed | **best-effort for v1**, with the prompt rule + an `unresolved` warning treated as a failure to report | product call; revisit under Q-XR-1's volume assumption |
| **D-7** | **Foreign-tree posture displacement** (A-12/S-8) | accept + disclose · guard the CAS | **accept + disclose with consequence-level wording**; decide the guard separately | the guard changes same-tree behaviour too |
| **D-8** | **DB override precondition** for `ari/rule` | operator runs a read-only check; if a `selected`/`approved` row exists for `(ari, '', rule)`, the file edit is inert for the live Ari and the row must be retired by a human | operator action, before the promote | the only DB read this review could not perform (read-only lane, no DB access) |

---

## 8. Anchor drift — corrections for the implementer and the reviewer

| Plan anchor | Correct at `0f63e145d` |
|---|---|
| `repository.py:595-597` `_raise_typed_integrity` | `:600` |
| `repository.py:250-269` | the typed classifier: a `chatrooms`-level violation ⇒ base **`RoomError`**, never `MemberNameCollisionError` |
| `joined_room_context.py:318-330` (ignore-forever) | `:308-318` |
| `joined_room_context.py:429` (PATH-2 `validate_room_join` call) | ~`:432` |
| `joined_room_context.py:383-400` | the B2 `_has_owner()` probe (instance-scoped, **not** role-scoped) |
| `joined_room_context.py:337-341` (membership) | the `join_room_in_session` **per-room-lock CONTRACT** |
| `joined_room_context.py:828-838` | the block builder's room source (membership-state filter only ⇒ double block, A-5) |
| `joined_room_context.py:855-870` | the digest build (last **3 rows of the whole room**) |
| `repository.py:1527-1539` | `list_all_rooms_with_extras` — **no read predicate** (A-8) |
| `repository.py:1645-1688` | the P-idle cursor guard (joins **all** active member rows ⇒ the sentinel's cursor-0 row) |
| `repository.py:1662-1665` / `:1183-1189` | unread = `last_read_seq`; the delivered cursor = `last_delivered_seq` (different columns) |
| `repository.py:1692-1715` | `derive_undelivered_tagged` — **tagged rows only** |
| `room.py:1210` | the `room_task_decision` owner gate (A-4) |
| `room.py:1303-1310` | the `room_close` `TOKEN_NOT_OWNER` refusal (P-10′) |
| `room.py:393-397` / `:428-431` / `:460-463` | the three input classes (the plan's `:392/:430/:462`) |
| `room_delivery.py:909` | `parent_iid = room["owner_instance_id"]` (A-4) |
| `room_delivery.py:984-991` | the addressed lane's `"digest_only"` returns (A-11) |
| `room_delivery.py:1163-1166` | "parent terminal → one-hop durable pending: do nothing" |
| `room_delivery.py:866-868` | the enqueue source `internal_agent:<author>` (A-12) |
| `room_gc.py:469-530` | P-idle participant liveness ("a MISSING row is not alive") |
| `membership.py:11` / `:39` | `ROOM_MAX_MEMBERS=16` counts ACTIVE rows **owner included** ⇒ 15 Ari seats |
| `instance.py:1909` | `:1940` (`_validate_subtree_target`; subtree READ tools only) |
| `instance.py:3194` | **not a gate** — the spawn-time team gate is `:3621` / `:4282` |
| `daemon/tools/_auth.py:89` | `:90` |
| `daemon/tools/instance.py:3604-3611` | the spawn team-membership gate (`_check_team_membership`) |
| `daemon/manager.py:1140` / `:1150-1152` / `:9389-9395` / `:10957` | the shared PG ensure: one transaction, no exception handling ⇒ a bad entry aborts the boot; the fail-soft precedent is `:1156-1161` |
| `daemon/tools/prompt_artifacts.py:265` | `check_write` — two runtime wire sites (`filesystem.py:1985`, `:2466`) |
| `daemon/services/prompt_version_service.py:120-152` | the DB is **overrides-only**; the file is the live fallback |
| `tests/unit/test_anomaly_report_duty_prompts.py` | the plan cites `tests/unit/tools/…` (×4 sites) — wrong path; the duty block is at `agents/ari/rule.md:333-337` (not `:323-327`); the manifest is **217** rows (not 215) |
| `tests/test_chart_image_delivery_e2e.py:1461/:1518` | the **seal map** (`SEALED_SHA_BASELINES`) — the plan never mentions it |
| `scripts/protection/generate_prompt_artifact_baseline.py` | the manifest generator (bare = regenerate) |

---

## 9. Open questions

1. **Does a `selected`/`approved` prompt-version row exist for `(agent_id='ari', version_tag='', artifact='rule')`?** If yes, the release-lane file edit is **inert** for the live Ari (the DB override wins) and a human must retire the row. This review had no DB access; it is the one precondition that decides whether A-6 works as written. → *Owner: operator, read-only check, before promote.*
2. **Does any deployment database (dev / demo / a prod replica) hold ≥2 active `system_kind='ari_room'` rows today?** The live prod DB holds 1 (E1) and dev holds 0 (E5), but a multi-tree environment that has been running the current code would hold one row per Ari-bearing tree. This decides whether A-2's boot-abort is hypothetical or imminent. → *Owner: operator, read-only check.*
3. **Is the effective member cap of 15 acceptable, or should the sentinel seat be excluded from `ROOM_MAX_MEMBERS`?** Q-XR-1 ruled "keep 16"; the sentinel's permanent seat makes the *usable* cap 15 Ari members. → *Owner: Emperor (Q-XR-1's own framing), with the architect's recommendation to accept 15 for v1 and disclose.*

---

## 10. Method, provenance, and gaps

**Fan-out (4 analysts, one skill each, one dimension each).** `security-design` (security matrix, sentinel truth, `agent_id` trust, index sufficiency, default-room fail-closed, proofs) · `data-flow-design` ×2 (materialization/reconcile/index-parity/retention/sentinel-owner sweep; cross-tree delivery/CAS/@short-id/protections/digest dilution/event-loop) · `trade-off-analysis` (Q-XR-6 prompt-artifact mechanism, with git archaeology). All four re-read the anchors at this worktree; the architect independently re-verified every load-bearing claim quoted above (sentinel chain, the shared PG transaction, the typed integrity classification, the addressed-lane no-op, the owner-notice target, the unread-vs-delivered-cursor column split, `list_member_rooms`, the `room_task_decision` gate, the `join_room_in_session` lock contract, the P-idle liveness rule, the seal map, the manifest rows, the duty-block line, and the prior lane's commit).

**No gaps.** All four fan-in nodes completed; no worker was re-dispatched; no node is partial.

**Boundaries observed.** Read-only: no source file, plan file, or configuration was modified; no test, build, migration, or daemon run; no database contacted (the live evidence E1–E5 is the planner's, re-reported, not re-queried); the only file this review wrote is this document, inside the worktree's planning directory.
