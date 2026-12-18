# Phase 2 — Fresh path + persistence (:11736 gate, W4, 6 hops, 2 no-hop sites) — **v5 (REVISED IN PLACE)**

**Status:** **v5 (in place) — approver iteration-001 REJECTED fixes applied: B3 (the stale M35 mirror removed — the id is created by phase4 T4.4 in `test_tool_pairing_reid_persistence.py` only), B4 (M16b added to T2.14 + §5), B5 (T2.16's B8-pin vehicle is the NEW `test_tool_pairing_reid_persistence.py` — NEVER a T-16 corpus file), anchor corrections (the `:11736` full line, the arm-(a) filter mechanism, T2.15 case (c)'s re-id site, `should_continue` :5033). The DESIGN is unchanged.**

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B3** — the stale M35 §5 mirror row (home P2) is REMOVED and T2.14 no longer claims M35: `test_reid_branch_tool_message_persists_via_c2_upsert` is created by **exactly one task** (`phase4-plan.md` T4.4) into **exactly one file** (`tests/integration/test_tool_pairing_reid_persistence.py`) | §5 (no M35 row remains) · T2.14 (the id list ends … M31, M16b — no M35) | **B3** |
| 2 | **B4** — **M16b** (`test_w2_predicate_full_condition_reid_and_moved`) added to T2.14's id list and to §5 (it was a live §2 row with no creating task). **V1-join completion (same class as B4):** **M12A/M12B** (arm-threading rows with no named creating task) and `test_reid_persisted_exactly_once` are now named by T2.14 — every P2 §5 row now has a creating task | T2.14 · §5 row M16b | **B4** + V1 |
| 3 | **B5** — T2.16's touchpoint is corrected: the B8 pin (M29) lives in the NEW `tests/integration/test_tool_pairing_reid_persistence.py` (P4-owned); **no plan row edits `tests/integration/test_tool_pairing_original_symptom.py` — it is a T-16 CORPUS file and stays byte-identical**; the "Does NOT touch" line now states this | T2.16 · the "Does NOT touch" line | **B5** |
| 4 | **Anchor: the `:11736` gate quote** — T2.5 now carries the FULL line `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):` (the relaxation targets the `getattr(...)` half; the isinstance guard stays) | T2.5 | W2 note 5 |
| 5 | **Anchor: `should_continue`** — the load-bearing read is **`graph.py:5033`** (`if getattr(last_message, 'tool_calls', None):`); `:5027` is a docstring line — the `:5027-5030` anchor is corrected in T2.4 and in the retained v3 changelog row | T2.4 · Changelog v3 row 4 | W2 note 2 |
| 6 | **Arm (a) filter mechanism specified (W2 note 4)** — the message-id filter is computed against the surgery result in the arm-(a) region `graph.py:11741-11752` (`_repair_channel = list(_repair_surgery_prefix)` → `_channel_ai_tc_ids` → `_kept_pairing`): keep only report entries whose message `.id` is in the surviving-channel AIMessage id set | T2.10 · D14 | W2 note 4 |
| 7 | **T2.15 case (c) names its re-id site (W2 note 7)** — the post-compaction convergence relies on the re-id at the **I4 post-compaction W2 re-heal** (`:11290` → the `:11293-11301` arm, which HAS the hop), NOT the log-only pre-heal at `:11243-11256` (no hop — U9) | T2.15 case (c) | W2 note 7 |

## Changelog v4

**No v4 body change in this file.** The v4 delta (BLK-1 L1b + BLK-1b rows M41-M45, BLK-2 T-16 corpus, W1 dropped_stray_ids, W2 disjoint switch ranges, W3 D44, S1 carried-TM uuid4, S2 :548 anchor, S3 sibling field in the OFF column, S4 M16 full condition, the ledger closure) lands in the files named per row in `plan-overview.md` Changelog v4. This file's v3 content is unchanged and is NOT regressed.

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **B7** — all **six hops** thread the **sibling (i)-branch TM field** beside `rewritten_messages` (T2.6/T2.7/T2.8 accumulator arms + T2.10/T2.11/T2.12 assembly arms), and arm (c)'s guard carries it too; **T2.15's second clause**: a **move-only heal records a moved-ids entry** so the F12 predicate (`:10845-10860`) stays honest | T2.6–T2.12 · T2.15 · AC2.9–AC2.12 · AC2.15 | **B7** |
| 2 | **F6** — **SW1 wraps the WHOLE F31 expression**: with SW1 OFF the gate expression at `graph.py:11736` is literally today's (`getattr(response, "tool_calls", None)`), so OFF restores today's behaviour exactly. The sentence is **character-identical** to `plan-overview.md` §6.1's F31 row | T2.5 · AC2.5 | F6 |
| 3 | **F14** — the W4 sweep anchor is **`:947`** (not `:918`) in T2.4 and in the retained v2 history rows; `:918` is inside the W4 docstring | T2.4 · the v2 changelog rows 1–2 | F14 |
| 4 | **F11** — the **W4 same-field write-back** is pinned: W4 re-ids an entry **in the field it lives in** and writes back to that SAME field (today `:981` assigns `.tool_calls` only), because a well-formed empty-id call in `tool_calls` routes to the tools node via `should_continue` (load-bearing read `graph.py:5033` — corrected in v5; `:5027` is a docstring line) and would mint `ToolMessage(tool_call_id='')` | T2.4 · AC2.4 · §5 M37 | F11 |
| 5 | **F10** — the new mutation rows for this phase's guards: **M31** (arm (b) threading), **M35** (the (i)-branch TM hop), **M37** (the same-field write-back) | §5 tests owned · `test-plan.md` §2 | F10 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **NEW hunk F31 — P2 owns `graph.py:11736`**: relax the call-site gate to `tool_calls or invalid_tool_calls` | The gate reads `tool_calls` only, and W4 early-returns on empty `tool_calls` (`:939-941`) while sweeping `tool_calls` only (`:947` — corrected in v3; `:918` is inside the W4 docstring). A Shape-A response (`tool_calls=[]`, `invalid_tool_calls=[…]`) **never reaches W4** ⇒ T2.4 was dead code and the repair landed only on the *next* dispatch. **v3 correction (F11):** Shape A is **not** the only shape langchain-openai produces — a well-formed empty-id entry parses into `tool_calls` with `id=""` (the "empty id in `tool_calls` only" shape), and Shape B is hand-built | **B1** |
| 2 | **F7 gains two sub-changes**: the early return `:939-941` and the sweep `:947` (corrected in v3 from `:918`, which is inside the W4 docstring) both cover `invalid_tool_calls` | same as above | **B1** |
| 3 | **Hop count corrected to SIX**, and the **TWO no-hop sites** named (I5 `:3919-3928`, post-compaction pre-heal `:11243-11256`) | v1 claimed five hops and one no-hop site, and wrongly asserted `:10789` "same channel objects" reaches the CLE path — `:10789` is in the try body, `:11243` in the `except ContextLengthExceededError` handler (`:10930`), and the handler rebuilds from `aget_state` (`:10945-10946`, `:11151-11152`) as fresh copies | **B3**, A-M10 |
| 4 | **T2.7 range corrected** to `:11293-11301` | Off-by-two in v1 | A-M10 |
| 5 | **T2.9 split into three owned hunks** — F13a (arm (a)), F13b (arm (b)), F13c (arm (c)) — with **arm (c)'s guard `:11784-11789` extended** and **arm (a)'s re-id list placed AFTER `_repair_channel` with a message-id-based filter** | A re-id-ONLY return through the plain arm is silently dropped by the guard; arm (a)'s channel starts with `RemoveMessage(REMOVE_ALL_MESSAGES)` (`:11741`/`:2992-2993`) so the list must come after it — but then surgery-removed AIMessages would be resurrected, and `_kept_pairing`'s tool_call_id filter cannot express "AIMessage removed by the surgery" | **A-M3**, **A-M4** |
| 6 | **T2.12 re-specified** around the three compaction cases (id preserved / phantom summarized away / compaction-introduced falsy entry) and the mid-history steady state | SC4(i) contradicted the lane's own perpetual-re-heal acceptance | **B3** |
| 7 | **NEW T2.13 — the B8 pin** (CLE → compaction → C2 under the lane's hops), with the in-lane-fix-only-if-it-trips rule | The lane's persistence rides the exact C2 return that carries the pre-existing stale-sentinel `ValueError` | **D-E** |

**Objective:** close the FRESH-response path at the commit boundary for the shape that actually occurs, and make the repair STICK — while stating the persistence story **truthfully** (six hops, two no-hop sites, conditional convergence).

**Depends on:** Phase 1 (and, transitively, the P0 canary verdict)
**Owns (hunks):** `daemon/tool_pairing_history.py:885-995`; `daemon/graph.py` `:9973-9980`, `:10792-10800`, `:10838-10844`, `:11293-11301`, `:10845-10860`, **`:11736`**, `:11766-11774`, `:11776-11781`, `:11783-11796`; `tests/unit/tool_pairing_history/test_w4_reid_fresh_path.py` (NEW); `tests/integration/test_tool_pairing_w2_reid_predicate.py` (NEW)
**Does NOT touch:** the heal's internals (P1), the classifier (P3), and **NEVER any T-16 corpus file** — `tests/integration/test_tool_pairing_original_symptom.py` is **UNTOUCHED by this lane** (it stays byte-identical; B5); the graph-level B8-pin vehicle is P4's NEW `tests/integration/test_tool_pairing_reid_persistence.py`.

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| D6 | The W2 no-healable predicate gains `rewritten_messages` as a third "something was healed" signal — **exactly one home**, `:10845-10860` | A re-id-ONLY heal is otherwise mislogged as "found nothing to heal"; the post-compaction W2 path has no such predicate and needs none | Leaving it unchanged |
| D10 | The fresh path is re-id'd at the commit boundary by W4, not at the tool node | The tools node reads the committed `tool_calls` verbatim, so a re-id there makes the future `ToolMessage` carry the renamed id (`:913-918` already documents the propagation contract) | Re-id after the tools node |
| D11 | W4 re-uses the **same** synthetic scheme as S1, anchored on the fresh response's `.id` | One scheme, one determinism story | A second scheme |
| D12 | **All SIX hop sites** must thread `rewritten_messages`, and **no seventh arm** is invented for the two log-only heal sites | Arms `:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11766-11774`, `:11776-11781`, `:11783-11796`. I5 `:3919-3928` and `:11243-11256` are log-only and are NOT claimed to persist by their own arms | Adding arms for the log-only sites (beyond the binding decision) |
| D13 | The post-compaction W2 arm gets its **own** hop | All three accumulator arms must thread the field | Primary arms only |
| D14 | Arm (a): the re-id list rides **after** `_repair_channel` and is filtered by **message id** against the surgery result (mechanism, v5: the surviving-AIMessage message-id set derived from the arm-(a) region `:11741-11752` — `_repair_channel` / `_channel_ai_tc_ids` / `_kept_pairing`) | `_repair_channel` starts with `RemoveMessage(REMOVE_ALL_MESSAGES)` (`:11741`/`:2992-2993`); the reducer truncates `right`. `_kept_pairing`'s tool_call_id filter cannot express "AIMessage removed by the surgery" | Filtering by tool_call_id (v1 wording) |
| D41 | Arm (c): the guard `:11784-11789` MUST include the re-id list | Otherwise a re-id-only return through the plain (most common) arm is silently dropped | Relying on the other accumulators being non-empty |
| D42 | The commit-boundary gate admits `tool_calls or invalid_tool_calls` | Shape A never reached W4 (B1) | Routing the fresh response through the S1 pre-step (changes the fresh path's semantics more invasively) |
| D26 | B8: **no change** to the pre-existing CLE/C2 code; pin it and fix in-lane **only if the pin shows this lane triggers it** | The lane must not absorb an unrelated defect; but it must not ride over one either | Pre-filtering sentinels in-lane unconditionally (out of fence) |


---

## 3. Tasks

| ID | Task | Exact change (in words) | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| T2.1 | Declare the re-id accumulator | A new list next to `pairing_synthesized_msgs` (`:9973`) / `pairing_remove_sentinels` (`:9980`) holding the re-id'd `AIMessage` objects | `:9973-9980` | T1.1 | R9 | AC2.1 |
| T2.2 | **W4 falsy re-id (GATED)** | The falsy pass-through at `:949-954` becomes a deterministic re-id using the SAME provider-shaped scheme, anchored on the fresh response's `.id` (uuid4 for `.id` only if it is `None` **and** the response has a falsy-id entry); same collision rule (excluding own-derived ids); reassign on the SAME object; field preserved | `:949-954` | T1.4, T1.6 | R3, R4 | AC2.2 |
| T2.3 | **W4 kept-id hole (GATED)** | Kept ids are ADDED to `existing_ids` (`:955-957`) so a second same-id entry in ONE message is re-id'd `…__dup{N}` (`:959-962`) instead of passing through | `:955-957` | T2.2 | — | AC2.3 |
| T2.4 | **W4 sweep + early return (GATED) — B1** | The sweep (`:947`) reads `tool_calls` **and** `invalid_tool_calls`; the early return (`:939-941`) admits a response whose only entries are in `invalid_tool_calls`. Both inside the SW1 guard so OFF reproduces today exactly. **Same-field write-back (F11):** W4 re-ids an entry **in place in the field it lives in** and writes back to that SAME field — today `:981` assigns `new_ai_message.tool_calls` **only**, so an entry in `invalid_tool_calls` would be re-id'd but never written back; the write-back must therefore cover the field the entry came from. This matters because a **well-formed** empty-id call in `tool_calls` routes to the tools node via `should_continue` (the load-bearing read `if getattr(last_message, 'tool_calls', None):` at `graph.py:5033`; `:5027` is a docstring line) and would mint `ToolMessage(tool_call_id='')`: W4 must re-id it **BEFORE** routing and write it back to the **same** field | `:947`, `:939-941`, `:981` | T2.2 | — | AC2.4 |
| T2.5 | **F31 — commit-boundary gate (GATED) — B1** | Relax the gate at `graph.py:11736` — whose FULL line at HEAD is `if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):` — from `getattr(response, "tool_calls", None)` to `tool_calls or invalid_tool_calls` (the `isinstance(response, AIMessage)` guard is part of the line and is NOT relaxed), so a Shape-A response actually reaches W4. **SW1 wraps the WHOLE F31 expression** — with SW1 OFF the gate expression is literally today's (`if isinstance(response, AIMessage) and getattr(response, "tool_calls", None):`), so OFF restores today's behaviour exactly | `daemon/graph.py:11736` | T2.2-T2.4 | R9 | AC2.5 |
| T2.6 | W1 arm threads the field | Third hop on `:10792-10800` extending the re-id accumulator with `_pairing_heal_report.rewritten_messages` **and the sibling (i)-branch TM field** (the re-id'd real `ToolMessage`); no-op when empty | `:10792-10800` | T2.1 | R9 | AC2.6 |
| T2.7 | W2 primary arm threads the field | Same on `:10838-10844` from `_w2_report.rewritten_messages` **and the sibling (i)-branch TM field** | `:10838-10844` | T2.6 | R9 | AC2.7 |
| T2.8 | W2 post-compaction arm threads the field | Same on **`:11293-11301`** from `_w2_compact_report.rewritten_messages` **and the sibling (i)-branch TM field** | `:11293-11301` | T2.7 | R9 | AC2.8 |
| T2.9 | Predicate extension | `:10845-10860` also requires an empty `rewritten_messages` **and an empty moved-ids entry** before logging "found no healable violation" — a **move-only heal** (an answer moved, no id re-id'd) records a moved-ids entry, so the predicate stays honest | `:10845-10860` | T2.7 | R8 | AC2.9 |
| T2.10 | **Arm (a) — F13a** | Place the re-id list **and the sibling (i)-branch TM list** **after** `_repair_channel` in the `outgoing` construction (`:11766-11774`) and filter it by **message id** against the surgery result, so a surgery-removed AIMessage is not resurrected and a surviving one is still upserted. **The filter MECHANISM (v5, W2 note 4) — LEADER AMENDMENT A1 (D46) SPLITS the predicate by list:** the arm-(a) region `graph.py:11741-11754` computes the surgery's surviving set — `_repair_channel = list(_repair_surgery_prefix)` (`:11741`), `_channel_ai_tc_ids` (the declared ids of the surviving AIMessages), `_kept_pairing`. The **re-id'd AIMessage list** keeps only entries whose message `.id` is in the surviving-message-id set derived from `_repair_channel` (all surviving message types); the **sibling (i)-branch `ToolMessage` list** keeps only entries whose `tool_call_id` is in `_channel_ai_tc_ids` (a ToolMessage's own `.id` is a different id space — filtering it by message `.id` drops every (i)-branch TM whenever arm (a) runs); an entry absent from its surviving set = removed by the surgery = dropped | `:11766-11774` | T2.6-T2.8 | R9 | AC2.10 |
| T2.11 | **Arm (b) — F13b** | Join the precall-prefix arm (`:11776-11781`) with the re-id list **and the sibling (i)-branch TM list** | `:11776-11781` | T2.6 | R9 | AC2.11 |
| T2.12 | **Arm (c) — F13c (A-M3)** | Extend the guard `:11784-11789` with the re-id list **and the sibling (i)-branch TM list** condition AND join the list construction (`:11790-11796`) | `:11783-11796` | T2.6 | R9 | AC2.12 |
| T2.13 | Write the W4 test file | NEW `test_w4_reid_fresh_path.py` with M4, M4B, M5, M22, M23, **M37** | NEW | T2.2-T2.5 | — | AC2.13 |
| T2.14 | Write the graph-level tests | NEW `test_tool_pairing_w2_reid_predicate.py` with M16 (predicate), **M16b** (the FULL predicate condition — each new term mutated separately, v5), M17 (post-compaction arm), **M12A** (W1 arm threading), **M12B** (W2 primary arm threading), **M24** (arm (c) guard), **M25** (arm (a) placement + message-id filter), **M31** (arm (b) threading), the **T2.15 convergence matrix** (`test_persistence_convergence_matrix` + `test_reid_persisted_exactly_once`). **M35 is NOT in this file (v5, B3):** `test_reid_branch_tool_message_persists_via_c2_upsert` is created by `phase4-plan.md` T4.4 in `tests/integration/test_tool_pairing_reid_persistence.py` — exactly one creating task, exactly one file | NEW | T2.8-T2.12 | — | AC2.14 |
| T2.15 | **Persistence convergence matrix (B3) — replaces v1's single assertion** | Assert all three compaction cases: **(a)** compaction preserves the phantom's message `.id` ⇒ in-place replace, position preserved, second heal's report empty; **(b)** compaction summarized the phantom away ⇒ the C2 upsert **APPENDS** the healed original at the channel tail (explicitly permitted by D13's tail rule; the wire stays clean; record the append explicitly rather than silently); **(c)** compaction introduced a new falsy entry ⇒ the next dispatch converges (second heal's report empty after it) — **the re-id site this case relies on (v5, W2 note 7) is the I4 post-compaction W2 re-heal at `:11290` → the `:11293-11301` arm, which HAS the hop** (it threads the re-id list and the sibling TM list); the log-only pre-heal at `:11243-11256` has NO hop (U9) and is NOT relied on for convergence. Separately assert the **mid-history steady state**: the second heal's report is **NOT** empty (the persisted stub is non-adjacent) and yet the payload carries **exactly one** result per declared id (move-not-mint holds). **Second clause (B7, v3):** a **move-only heal** — an answer MOVED with **no** id re-id'd — records a **moved-ids entry** in the report, and that entry is what the F12 predicate (`:10845-10860`) reads, so a move-only heal is **NOT** logged as "found no healable violation"; assert the predicate's condition on the moved-ids entry explicitly | NEW | T2.14 | R9 | AC2.15 |
| T2.16 | **B8 pin (D-E)** | Extend the harness to exercise **CLE → compaction → C2 return** with the lane's hops active: assert no `ValueError` from an absent-id `RemoveMessage` and that the promised persistence still happens. **If it trips** ⇒ the lane's changes triggered it ⇒ fix in-lane (pre-filter C2 sentinels/re-ids against the post-seam channel) and add a row; **if it does not trip** ⇒ record it in `decisions.md` as a **separate pre-existing defect** with the mechanism, and leave the pre-existing code untouched. **Vehicle (v5, B5): the NEW `tests/integration/test_tool_pairing_reid_persistence.py` (P4-owned, created by `phase4-plan.md` T4.4 as M29)** — this task supplies the case, P4 lands it there. **NEVER `tests/integration/test_tool_pairing_original_symptom.py`: that file is a T-16 CORPUS file and no plan row edits it** | `tests/integration/test_tool_pairing_reid_persistence.py` (NEW — P4-owned; the corpus file is UNTOUCHED) | T2.15 | R13 | AC2.16 |

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC2.1 | The re-id accumulator exists next to the two existing accumulators |
| AC2.2 | A fresh response with a falsy id in EITHER field is committed under a `call_<24hex>` id, on the SAME object, field preserved, and the future `ToolMessage` carries the renamed id |
| AC2.3 | With SW1 ON, two same-id entries in ONE fresh message ⇒ the second becomes `…__dup1`; with SW1 OFF ⇒ unchanged from today |
| AC2.4 | A Shape-A response (`tool_calls=[]`, `invalid_tool_calls=[…]`) reaches W4 and is re-id'd; **the re-id'd entry is written back to the SAME field it came from** (today `:981` assigns `.tool_calls` only); with SW1 OFF, W4 returns early and nothing changes |
| AC2.5 | `graph.py:11736` admits `invalid_tool_calls`-only responses (asserted by a test that a Shape-A response is re-id'd at the commit boundary, not on a later dispatch) |
| AC2.6 | W1 arm threads the field |
| AC2.7 | W2 primary arm threads the field |
| AC2.8 | W2 post-compaction arm (`:11293-11301`) threads the field |
| AC2.9 | A re-id-ONLY heal does NOT log "found no healable violation"; **a move-only heal (moved-ids entry present, no re-id) also does NOT**; a genuinely empty heal still does |
| AC2.10 | Arm (a) places the re-id list **and the sibling (i)-branch TM list** after `_repair_channel` and filters — **A1 (D46) split predicate**: AIMessage list by message `.id` ∈ the surviving-message-id set; (i)-branch TM list by `tool_call_id` ∈ `_channel_ai_tc_ids`: a surgery-removed AIMessage is NOT resurrected; a surviving one IS upserted; an (i)-branch TM whose parent survives IS carried |
| AC2.11 | Arm (b) carries the re-id list **and the sibling (i)-branch TM list** |
| AC2.12 | Arm (c) carries the re-id list **and the sibling (i)-branch TM list**, and its guard admits a re-id-ONLY return (the plain arm is the most common) |
| AC2.13 | The W4 tests (M4/M4B/M5/M22/M23) are green and non-vacuous |
| AC2.14 | The graph-level tests (M16/M17/M24/M25) are green and non-vacuous |
| AC2.15 | The three compaction cases are each asserted with their actual behaviour (replace / permitted tail append / next-dispatch convergence), the mid-history steady state is asserted as "report non-empty AND exactly one result per id", **and the move-only heal records a moved-ids entry that the F12 predicate reads** |
| AC2.16 | The B8 pin either passes (⇒ recorded as a separate pre-existing defect, code untouched) or trips (⇒ fixed in-lane and evidenced) — never silently skipped |

---

## 5. Tests owned

| Mutation row | Test id | Home |
|---|---|---|
| M4 | `test_w4_reids_empty_id_in_fresh_response` | P2 |
| M4B | `test_w4_reids_empty_id_in_invalid_tool_calls` | P2 |
| M5 | `test_w4_dedupes_within_message_duplicate_ids` | P2 |
| M22 | `test_w4_early_return_admits_invalid_only_response` (B1) | P2 |
| M23 | `test_commit_gate_admits_invalid_only_response` (B1, `:11736`) | P2 |
| M12A | `test_w1_arm_threads_rewritten_messages` | P2 |
| M12B | `test_w2_primary_arm_threads_rewritten_messages` | P2 |
| M17 | `test_w2_compact_arm_threads_rewritten_messages` | P2 |
| M16 | `test_w2_predicate_treats_reid_only_heal_as_healable` | P2 |
| M16b | `test_w2_predicate_full_condition_reid_and_moved` (S4 — the FULL predicate condition; each new term mutated separately) | P2 |
| M24 | `test_arm_c_guard_admits_reid_only_return` (A-M3) | P2 |
| M25 | `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` (A-M4) | P2 |
| M31 | `test_arm_b_threads_the_reid_and_tm_lists` (arm (b) `:11776-11781` — drop the re-id list from arm (b) ONLY ⇒ RED "a re-id-ONLY return through the precall-prefix arm is dropped") | P2 |
| M37 | `test_w4_writes_back_to_the_same_field` (F11 — write the re-id'd entry back to the field it came from; today `:981` assigns `.tool_calls` only) | P2 |
| **M46** | `test_arm_a_tm_list_filtered_by_tool_call_id` (**A1 / D46** — the (i)-branch TM predicate; filter the TM list by message `.id` against the AIMessage message-id set ⇒ RED "the (i)-branch TM is dropped on the surgery path") | P2 |
| **M47** | `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id` (**D50** — the arm-(a) rider SUBSTITUTION into `_repair_channel`; drop it ⇒ the healed entry rides after the prefix and the invariant keeps the prefix's STALE copy ⇒ RED "a surviving re-id'd AIMessage must be carried") | P2 |
| **M48** | `test_arm_b_threads_the_reid_and_tm_lists` (**D50** — the arm-(b) rider SUBSTITUTION into the precall prefix; drop it ⇒ RED "a re-id-ONLY return through the precall-prefix arm is dropped") | P2 |
| **M49** | `test_arm_a_tm_list_filtered_by_tool_call_id` (**D50** — the (i)-branch TM RE-ADD predicate; drop it ⇒ the surgery-removed TM is not re-added ⇒ RED "the (i)-branch TM whose parent survives must be carried") | P2 |
| **M50** | `test_arm_b_pairing_stub_duplicate_collapsed` (**D50 / N7** — the post-assembly no-duplicate-ids invariant; drop it ⇒ the PRE-EXISTING arm-(b) pairing-stub duplicate returns ⇒ RED "the arm-(b) pairing stub rides both the prefix and the rider list"; switch-independent by ruling) | P2 |

## 6. Risks carried

- **R9** — six hops, two no-hop sites; each hop has a row; SC4 is conditional.
- **R8** — M16.
- **R13 (B8)** — T2.16.
- **U9** — both log-only sites are disclosed, not papered over.

## 7. Exit evidence (pasteable)

```
sed -n '11734,11740p' daemon/graph.py
sed -n '10836,10862p' daemon/graph.py
sed -n '11291,11303p' daemon/graph.py
sed -n '11764,11800p' daemon/graph.py
grep -n "rewritten_messages" daemon/graph.py
grep -n "if not tool_calls\|for tc in tool_calls\|invalid_tool_calls" daemon/tool_pairing_history.py | sed -n '1,20p'
cd /home/nea/ensemble-src-wt-tool-pairing-empty-id && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh tests/unit/tool_pairing_history/ tests/integration/test_tool_pairing_w2_reid_predicate.py -p no:randomly -q
```

The `sed` excerpts must show: the relaxed `:11736` gate; all three arms threading; the predicate's third signal; arm (a)'s placement after `_repair_channel`; arm (c)'s guard carrying the re-id list.
