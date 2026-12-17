# Phase 1 — Pairing guard, id-agnostic (S1 + L1 + gated H2 + report field + switch #1) — **v6 (REVISED IN PLACE)**

**Status:** **v5 (in place) — approver iteration-001 REJECTED fixes applied: B1 (AC1.6(iii)/M20(iii) split by phantom position per SC4/F12), B3 (the stale M35 mirror in §5 removed — the id is created by phase4 T4.4 only), B4 (M45 added to T1.8), anchor corrections (tool_node mint sites, config insertion-point templates, boot-INFO single owner, the (x) MOVE during the Phase-1 rebuild). The DESIGN is unchanged — semantics (c), L1b, M41–M45, dropped_stray_ids, D43–D45 all stay.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) | T1.6 · Changelog v5 row 8 | anchor |
| 2 | **Anchor: tool_node mint sites** — added `:977`/`:1204` (the `tool_call_id=` lines) to the three citations | Changelog v4 row 3 · T1.4a PRECONDITION · Changelog v5 row 9 | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file. A row that could not be grep-verified is absent.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B1** — **AC1.6(iii)/M20(iii) split by phantom position** (the old "second report is empty" clause was unsatisfiable under the plan's own cross-pass move-not-mint): (a) **mid-history, persisted** ⇒ the second heal is **move-only** (moved-ids entry present, `rewritten_messages` empty, `synthesized` empty, exactly one stub in the payload, wire 1:1); (b) **tail-adjacent persisted** ⇒ probe CLEAN (`tool_pairing_history.py:854-855`, `graph.py:689-690`) ⇒ **no heal**, report empty, no stub minted; (c) **non-persisted re-heal** ⇒ `rewritten_messages` non-empty and the **same S** recomputed | AC1.6 (the position-split (iii)) · §5 M20 | **B1** |
| 2 | **B3** — the stale M35 mirror row (home P2) is REMOVED from §5; the test id `test_reid_branch_tool_message_persists_via_c2_upsert` is created by **exactly one task** (`phase4-plan.md` T4.4) into **exactly one file** (`tests/integration/test_tool_pairing_reid_persistence.py`) | §5 (no M35 row remains; T1.8 unchanged on M35) | **B3** |
| 3 | **B4** — **M45** added to T1.8's P1 id list (it was a live §2 row with no creating task) | T1.8 (the id list ends … M41, M42, M43, M44, **M45**) | **B4** |
| 4 | **Anchor fix** — the ToolMessage mint citation is corrected: `langgraph/prebuilt/tool_node.py:268` is a **docstring line**; the real mint sites are **`:974-979` and `:1201-1206`** | T1.4a (the S1 PRECONDITION sentence) · Changelog v4 row 3 | W1 note 2 |
| 5 | **(x)-branch placement (W1 note 1)** — the stray-TM **(x) MOVE happens during the Phase-1 rebuild**, exactly like the (ii) MOVE — never in the pre-step before `:460`/`:464` (F1: `n` and `next_non_tool_after` are computed on the ORIGINAL list) | T1.4 (the stray-TM rule's placement sentence) | W1 note 1 |
| 6 | **AC1.4 same-object pin extended (W1 note 9)** — the SAME-object rule is explicit for the **(i)-branch re-id'd real `ToolMessage`** too (its `tool_call_id` is reassigned on the SAME ToolMessage object; its message `.id` is unchanged, which is what the D44 hop upserts by) | AC1.4 | W1 note 9 |
| 7 | **Traceability (W3 note N2)** — M41–M44 rows ADDED to §5 (they were in T1.8 and `test-plan.md` §2 but absent from this file's §5) | §5 rows M41/M42/M43/M44 | W3 note N2 |
| 8 | **Insertion-point template + boot-INFO single owner (W2 note 1 + N11)** — T1.6's `:9525-9560` mirror is declared an **INSERTION-POINT template** (the ranges are the symptom-repair getters at HEAD — insert, never overwrite); the shared boot INFO line `:11579-11585` is **owned by F8 (P1)** and names BOTH switches — T1.6 writes it; `phase3-plan.md` T3.5 only asserts it | T1.6 | W2 note 1, N11 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file or in the file it names. A row that could not be grep-verified is absent.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-1** — NEW probe leg **L1b "stray falsy TM"**: any `ToolMessage` with `tool_call_id` in {`''`/`None`} anywhere in the payload ⇒ violation; **ordered AFTER L1**; its heal action IS (x)/(y); healthy payload ⇒ no flag (no-op); probe-perf pins stay GREEN (one truthiness check inside the existing pass, no second pass) | T1.5b · AC1.8b | BLK-1 |
| 2 | **W1** — the (y) drop is recorded in the NEW payload-only report field **`dropped_stray_ids`**, NEVER in `removed_message_ids` (which threads PERSISTED `RemoveMessage` sentinels at `graph.py:10797-10800` and would trip the B8 absent-id `ValueError`) | T1.4 (the stray-TM rule) · T1.5b | W1 |
| 3 | **S1** — T1.4a PRECONDITION: a carried TM whose `.id is None` gets a **uuid4** (the tools node mints TMs with NO id — `langgraph/prebuilt/tool_node.py` real mint sites `:974-979`/`:1201-1206` — `:977`/`:1204` are the `tool_call_id=` lines inside those blocks; `:268` is a DOCSTRING line; `add_messages` would APPEND it ⇒ 1 declared / 2 answered) | T1.4a · §5 M45 | S1 |
| 4 | **S2** — the anchor is the **per-id loop `for tc_id in missing:` at `:548`** (the comprehension is `:542-545`, `if missing:` is `:546`), not `:542-545` | T1.4a | S2 |
| 5 | **W3** — the (i)-hop decision is renumbered **D44** (D43 stays the classifier's extraction ladder in `phase3-plan.md:47`) | §2 decisions, the D44 row | W3 |
| 6 | **BLK-1b** — the new mutation rows M41 (revert (x)), M42 (revert (y)), M43 (drop the D3 marker WRITE), M44 (record the pre-salt id), M45 (carried TM `.id is None`) | §5 tests owned · `test-plan.md` §2 | BLK-1b |

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **B7 (option (a))** — T1.4 and T1.4a carry the **cross-pass move-not-mint** keyed on the D3 marker `additional_kwargs["tool_pairing_reid"]` (re-id-provenance ids ONLY — not "any declared id answered anywhere"; cross-message reuse stays legitimate per W1(c)); the marker records the **FINAL minted ids**; the (i)-branch re-id'd real TM gets **its own persistence hop** through all six hops; the **stray-TM rule (x)/(y)** is stated; a **move-only heal records a moved-ids entry** so the F12 predicate stays honest | T1.4 · T1.4a · D39 · **D43 (new)** | **B7** |
| 2 | **F1** — the MOVE happens during the **Phase-1 rebuild**: `n` (`:460`) and `next_non_tool_after` (`:464`) are computed on the **ORIGINAL** list, so the pre-step must not mutate `messages` before `:460`; the moved source TM is **suppressed at its original position** ⇒ **no two TMs for one id** (M40) | T1.4a | F1 |
| 3 | **F9** — **T1.4b is DELETED**; its uuid4 confinement is **folded into T1.4's falsy-entry branch** (and the uuid4 **MUST persist via `rewritten_messages`**); **AC1.6 re-scoped** to the three assertions (healthy None-id ⇒ no id and not in `rewritten_messages`; falsy-entry None-id ⇒ uuid4 assigned AND present in `rewritten_messages`; simulated C2 upsert + reload ⇒ same S, empty report, one stub) plus the negative "no `partner-synth-*` stray with an undeclared `tool_call_id` survives two dispatches" | T1.4 (the folded uuid4 clause) · AC1.6 · §5 M20 | F9 |
| 4 | **F12** — **L1 flags falsy ids in BOTH** `tool_calls` and `invalid_tool_calls` (the falsy definition: `''` or `None`); the mutation row is M38 | T1.5 · AC1.8 · §5 M38 | F12 |
| 5 | **F17** — "**falsy** = `''` or `None` only** (a whitespace-only id is TRUTHY and out of scope)" is stated in T1.4; **T1.4c** now names the **exact hashed string** (`call_` + 24 hex from `sha256(f"{msg.id}\|{ordinal}")[:24]`) and defines "**free**" (no AIMessage entry declares it AND no `ToolMessage` carries it as a declared/answered id, excluding this message's own derived ids) | T1.4 · T1.4c | F17 |
| 6 | **F10** — the new mutation rows for this phase's guards: **M32** (F4 field preservation), **M33** (pre-step before the Phase-1 walk), **M34** (move-not-mint across dispatches), **M38** (L1 both fields), **M40** (no two TMs for one id) | §5 tests owned · `test-plan.md` §2 | F10 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **F5 (H3 dup-TM keep-first) REMOVED from the lane**, and the `removed_duplicate_indices` repurposing with it | H3 alters turns HEAD calls CLEAN (probe set-based `:826-831`, membership `:850-855`), writes the checkpoint via `RemoveMessage`, and its keep-first premise is proven only for Phase-1-minted synths — persisted synths append at the channel end with no ordering guarantee. Move-not-mint makes it unnecessary | **D-A**, B6 |
| 2 | **L3 removed** (died with H3) and **L2 removed** (no persisted-path heal action) — **L1 only** | Probe legs must have a heal action in the same pass; an unhealable leg re-flags forever and mislogs the W2 no-healable predicate | **B5** |
| 3 | **D3 amended**: synthetic id is **provider-shaped** `call_`+24 hex from `sha256(msg.id\|ordinal)`; no namespace; forensics in `additional_kwargs` | No synthetic `tool_call_id` has ever shipped from this fleet; a provider-shaped id retires the id-format class of U1 at zero cost | **D-B**, A-M2 |
| 4 | **T1.4 now pins the mutation shape**: SAME AIMessage object, reassign `.tool_calls` / `.invalid_tool_calls` with NEW lists of NEW dicts, **never `model_copy`** | The heal's removal computation is identity-based (`:719-727`) and the rebuild substitutes `new_list` (`:476`); a `model_copy` either drops the persisted message via a sentinel or silently no-ops | **B4** |
| 5 | **T1.4a added — move-not-mint** (a correctness requirement, not an optimisation) | Naive minting turns a loud 2013 into a silent double-answer on every mid-history phantom | **B7** |
| 6 | **T1.4b added — uuid4 confined** to the falsy-entry branch; a freshly-id'd healthy message must never ride `outgoing` | A pre-pass uuid4 gives healthy None-id messages a new `add_messages` key ⇒ duplicate append | **A-M5** |
| 7 | **T1.4c added — collision loop excludes ids derived from this message** | "Bump k until free" is non-idempotent when a prior re-id did not persist (heal #2 mints a different id, orphaning the first stub) | **A-M6** |
| 8 | **H2 gated** under SW1 | Ungated, H2 breaks SC8's byte-for-byte claim | **A-M1** |
| 9 | Choke-point citation corrected to `graph.py:696` | v1 cited `:677`; the heal call is `:696` | A-M10 |

**Objective:** make the pairing machinery SEE an empty `tool_call` id and give it a **provider-shaped, deterministic, answerable** identity — without inverting any existing truthiness contract, without ever producing two answers for one id, and behind a boot-time switch that restores today's blindness exactly.

**Depends on:** Phase 0 (**including the U1 canary ACCEPTED verdict** — on REFUSED this phase does not start)
**Owns (hunks):** `daemon/tool_pairing_history.py` `:162-206`, NEW helper after `:227`, `:230-285`, `:385-744`, `:747-862`; `daemon/config.py` (SW1); `tests/unit/tool_pairing_history/test_reid_empty_id.py` (NEW — `test_full_history_heal.py` is NOT touched, so it stays byte-identical for the T-16 corpus)
**Does NOT touch:** `:885-995` (P2), `daemon/graph.py` (P2), `daemon/llm_error_classifier.py` (P3).

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| D2 | The pre-step and the probe leg live INSIDE the shared helpers, never per-site | `_ensure_full_history_pairing` (`graph.py:591-691`, **heal call `:696`**) is the single choke point for all five agent-loop invoke sites; per-site insertion multiplies the implementation ×5 and misses the compaction W3 snap | Per-site insertion |
| D3 | **Provider-shaped** synthetic id: `call_` + 24 lowercase hex from `sha256(f"{msg.id}\|{ordinal}")[:24]` — deterministic, distinct per entry, id-format-class risk retired; forensics in `additional_kwargs["tool_pairing_reid"]`, which **records the FINAL minted ids** (the collision salt may bump them) | No synthetic `tool_call_id` has ever shipped from this fleet; in-repo id-shape handling is display-only (`long_tool_nudge.py:1153`); the provider shape is the class the gateway demonstrably accepts | `tc-synth-` namespace (v1 — first non-provider-shaped id ever on the wire); uuid4 per mint (non-deterministic) |
| D4 | `_tc_id_from_entry` UNCHANGED (returns `None` for falsy); visibility via the NEW companion helper | A sentinel would make the truthiness-guarded consumers act with a WRONG key (the candidate-(a) blast radius) | Sentinel/`""` return |
| D5 | SW1 `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`, default ON, **boot-time**, gating L1 + S1 + W4's three gated branches + H2 | OFF must restore today's behaviour byte-for-byte; boot-time because the value installs once at config resolution | A per-call env read (non-deterministic within a process) |
| D7 | **H2 (GATED)**: the union in `_extract_tool_call_ids` is order-preserving-deduped; the falsy-id skip REMAINS | Closes the Shape-B double-*stub* cascade at the source; the extractor's falsy contract (the `:1217` pin) is unchanged | Dedupe in the consumer |
| D8 | **H3 is OUT of the lane**; `removed_duplicate_indices` stays unused | Alters turns HEAD calls CLEAN; keep-first premise unproven for persisted synths; move-not-mint (D39) makes it unnecessary | Gating H3 (still alters clean turns when ON) |
| D9 | The re-id is assigned on the **SAME AIMessage object** — new lists of new entries, `.tool_calls`/`.invalid_tool_calls` reassigned; **never `model_copy`**; entries never move between lists | Identity-based removal (`:719-727`) + rebuild substitution (`:476`): a copy either triggers a `RemoveMessage` (position change) or leaves the payload unfixed | `model_copy(update=…)` (v1 wording — self-contradictory, breaks identity) |
| D39 | **Move-not-mint** is part of S1: before answering id X, reuse/move an existing `ToolMessage` with `tool_call_id == X` (anywhere in the payload) into the adjacent block. It applies **ACROSS ALL PASSES** to every synthetic id the pre-step has EVER minted for M, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` — **re-id-provenance ids ONLY**, not "any declared id answered anywhere" (cross-message reuse stays legitimate per W1(c)) | 1 declared / 2 answered is a worse failure than the 2013 it replaces; the wire invariant is exactly one result per declared id. Scoping the move to this pass's ids was the B7 defect: dispatch 2 minted a SECOND stub ⇒ 1 declared / 2 answered | Minting unconditionally (v1); scoping the move to this pass's ids (the B7 defect) |
| D44 | **The (i)-branch re-id'd real `ToolMessage` gets its OWN persistence hop** — a sibling report field (or a widened `rewritten_messages`) carried through **all six hops** (arms `:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11766-11774`, `:11776-11781`, `:11783-11796`), so the persisted TM is **upserted in place** (its message `.id` is unchanged) rather than appended again. No `RemoveMessage` is emitted for the vacated position | Without the hop, dispatch ≥2 ships `tool_call_id=''` — the re-id'd TM never reaches the checkpoint, so the persisted stray stays and a second stub is minted (B7) | Re-using the existing `rewritten_messages` field without widening it (the field carries `AIMessage`s, not `ToolMessage`s); a seventh arm for the two log-only sites (out of fence, U9) |
| D40 | **L2/L3 are OUT of the probe**; only L1 remains | Probe/heal alignment: no persisted-path heal action exists for either leg | Keeping L2 and accepting perpetual re-flag |


---

## 3. Tasks

| ID | Task | Exact change (in words) | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| T1.1 | Add the `rewritten_messages` report field | One field on `ToolPairingHealReport` holding the re-id'd `AIMessage` objects (default empty). Docstring: "callers thread them into the C2 return so `add_messages` upserts them by `.id`" | `:162-206` | — | R9 | AC1.1 |
| T1.2 | Add `_iter_falsy_id_entries` | New module-level generator after `_tc_id_from_entry` (`:227`) and before `_extract_tool_call_ids` (`:230`): yields `(entry, field, ordinal)` for every entry of `tool_calls` then `invalid_tool_calls` whose id is falsy; handles dict and object entries; `ordinal` counts across both fields in wire order | NEW after `:227` | T1.1 | R3 | AC1.2 |
| T1.3 | **H2 (GATED)** — dedupe the union | Order-preserving dedupe of the returned union (`dict.fromkeys` semantics); the falsy-id skip at `:272`/`:279` REMAINS; the whole change sits inside an SW1 guard | `:230-285` | T1.2 | — | AC1.3 |
| T1.4 | **S1 pre-step (GATED) — v3 (B7 option (a))** | Insert BEFORE Phase 1 (`:479`). **Terminology: "falsy" = `''` or `None` only — a whitespace-only id is TRUTHY and out of scope.** For each `AIMessage`: enumerate falsy-id entries; mint `call_`+24hex from `sha256(f"{msg.id}\|{ordinal}")[:24]`; **assign on the SAME message object** by reassigning `.tool_calls` / `.invalid_tool_calls` to NEW lists of NEW entry dicts (never `model_copy`) — record the message in `report.rewritten_messages`; apply the collision loop (see T1.4c). **Move-not-mint applies ACROSS ALL PASSES to every synthetic id the pre-step has EVER minted for M** (re-id-provenance ids only, read from `additional_kwargs["tool_pairing_reid"]` — NOT "any declared id answered anywhere"; cross-message reuse stays legitimate per W1(c) `graph.py:608-614`/`tool_pairing_history.py:420-429`). Ordered answer resolution per entry: **(i)** adjacent block holds a REAL `ToolMessage` with a falsy `tool_call_id` ⇒ re-id that TM to the synthetic (the real result is preserved) — **this re-id'd TM is carried by the sibling report field (the (i)-branch hop, see T1.4a) and MUST persist through all six hops**; **(i-b)** the D3 marker records the **FINAL minted ids** (collision salt may bump ordinals); **(ii)** else an existing TM ANYWHERE in the payload has `tool_call_id == synthetic` ⇒ **MOVE** it into the adjacent block (no mint); **(iii)** else leave it to the EXISTING missing-computation, which mints the existing partner-synth stub. **Leader addition (NO falsy `tool_call_id` ever reaches the wire):** a stray TM with `tool_call_id ""/None` anywhere in the payload is **(x)** re-id'd to the unanswered re-id-provenance S and moved adjacent (persisted via the new hop, see T1.4a) when such an S exists, else **(y)** dropped from the payload (payload-only, perpetual re-heal; recorded in the NEW report field `dropped_stray_ids` (payload-only; `removed_message_ids` is untouched — W1); **no** persisted `RemoveMessage` in this lane). **The (x) MOVE happens during the Phase-1 rebuild, exactly like the (ii) MOVE (T1.4a/F1) — never in the pre-step before `:460`/`:464`** (mutating `messages` there would corrupt both computations; the moved stray TM is suppressed at its original position like any moved source TM). NEVER mint a stub with a falsy `tool_call_id`. Entries never move between the two fields. **uuid4 confinement (A-M5, folded in from the deleted T1.4b):** when a message's `.id` is `None`, mint a uuid4 and assign it **only inside the falsy-entry branch**, only for messages that actually have a falsy-id entry — a healthy `None`-id message is NEVER given one. **The uuid4 MUST persist via `rewritten_messages`**: langgraph `add_messages` mints a uuid4 ONLY for `None`-id entries of left AND right and APPENDS new ids at the channel end (`langgraph/graph/message.py:202-208` / `:231-233`) — a uuid4 that is not carried by `rewritten_messages` is re-minted on every dispatch ⇒ a new S ⇒ the prior partner-synth stub is orphaned | `:385-744` | T1.1, T1.2 | R2, R3, R5, R9 | AC1.4 |
| T1.4a | **Move-not-mint (GATED) — B7, option (a)** | Implemented in Phase 1's **per-id loop `for tc_id in missing:` (`:548`)** BEFORE `_make_synth_tool_message` (`:568`): for every id in the pre-step's synthetic set, search the whole payload for an existing TM with `tool_call_id == id`; if found, **MOVE** it (remove at source, insert at end of the adjacent block) instead of minting. **The MOVE happens during the Phase-1 rebuild, not before it:** `n = len(messages)` (`:460`) and `next_non_tool_after` (`:464`) are computed on the **ORIGINAL** list — the pre-step MUST NOT mutate `messages` before `:460` (mutating it there would corrupt both); the moved source TM is **suppressed at its original position** (the rebuild substitutes the new list at `:476`), so the payload carries **exactly one** `ToolMessage` per id — no two TMs for one id. **(i)-branch persistence hop:** add a sibling report field (or widen `rewritten_messages`) carrying the re-id'd TM's message `.id` through the **same six hops** (arms `:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11766-11774`, `:11776-11781`, `:11783-11796`) so the persisted TM is upserted in place rather than appended again. **PRECONDITION (S1, correctness): a carried TM whose `.id is None` is APPENDED, not upserted** — the tools node mints `ToolMessage(content=..., tool_call_id=...)` with **NO message id** (`langgraph/prebuilt/tool_node.py` real mint sites `:974-979` and `:1201-1206` — `:977`/`:1204` are the `tool_call_id=` lines inside those blocks; `:268` is a docstring line), and `add_messages` mints a uuid4 only for `None`-id entries and appends at the channel end ⇒ 1 declared / 2 answered. So: **mint a uuid4 and assign it to the carried TM when its `.id` is None** (exactly as the AIMessage branch already does), and carry it through the same hop. The TM's message `.id` is otherwise unchanged; **no `RemoveMessage` is emitted** for the vacated position. **A move-only heal records a moved-ids entry** in the report so the F12 predicate (`:10845-10860`) stays honest — a moved answer IS a heal, even when no id was re-id'd. Scope: ids minted by the pre-step in **any** pass (provenance read from `additional_kwargs["tool_pairing_reid"]`), not "any declared id answered anywhere" | `:385-744` (Phase 1 + Phase 2 interaction) | T1.4 | R2, R9 | AC1.5 |
| T1.4c | **Collision loop (GATED) — A-M6** | The synthetic id is exactly `call_` + `sha256(f"{msg.id}\|{ordinal}")[:24]` (24 lowercase hex). **"Free" is defined precisely:** a candidate id is free when **no AIMessage entry in the payload declares it** AND **no `ToolMessage` in the payload carries it as a declared/answered id** — **excluding the ids derived from this same message** (the other synthetics this pass minted for it, and any prior-persisted stub answering it). The collision bump is **deterministic**: recomputing on the same input yields the same id, so a repeated heal on unpersisted state does not mint a second synthetic. **The D3 forensic marker records the FINAL minted ids** (the salt may bump them) | `:385-744` | T1.4 | R5 | AC1.7 |
| T1.5 | **Probe leg L1 only (GATED)** | In `has_pairing_violations`: any declared entry with a falsy id ⇒ violation. **L1 flags falsy ids in BOTH fields** — `tool_calls` AND `invalid_tool_calls` (the falsy definition: `''` or `None`; a whitespace-only id is truthy and out of scope). The existing adjacency and block-ownership legs keep their exact meaning and early-return positions. Cross-message id reuse stays un-flagged. **No L2, no L3.** Single left-to-right O(n) pass — no second pass | `:747-862` | T1.2 | R7 | AC1.8 |
| T1.5b | **Probe leg L1b "stray falsy TM" (GATED) — BLK-1** | New leg in `has_pairing_violations` (same single O(n) pass, **AFTER L1**): **any `ToolMessage` whose `tool_call_id` is in {`''`/`None`}** anywhere in the payload ⇒ violation. Heal action (x)/(y): (x) re-id the stray TM to the unanswered re-id-provenance S and **move it adjacent** (persisted via the (i)-branch hop) when such an S exists; else (y) **drop it from the payload** — payload-only, perpetual re-heal, recorded in the NEW report field `dropped_stray_ids` (NOT `removed_message_ids` — W1). **Healthy-turn no-op:** a healthy payload has no falsy-id `ToolMessage`, so L1b never flags (probe stays CLEAN, heal is a no-op). **Probe-perf pin:** `tests/unit/tool_pairing_history_gate/test_probe_perf*.py` must stay GREEN — L1b adds ONE truthiness check per `ToolMessage` inside the existing pass; **no second pass, no allocation** | `:747-862` (L1b leg) · `:385-744` (heal) · `:162-206` (new field) | T1.5 | R7 | AC1.8b |
| T1.6 | SW1 in `daemon/config.py` | Resolver reading `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`; default ON when absent/empty; RAISE on an unrecognized non-empty value (mirror `_parse_bool_switch` / `_resolve_symptom_repair_ladder` at `:9525-9560` — **an INSERTION-POINT template: those ranges are the symptom-repair getters at HEAD; the SW1 getter is INSERTED (never overwrites them), with SW2's getter inserted after it, disjoint**); cached no-arg getter; install once at config-resolution time; **the shared boot INFO line `:11579-11585` is OWNED BY THIS TASK (F8 — single owner)** and names BOTH switch env var names (so `phase3-plan.md` T3.5 asserts it and does NOT edit it). The getter is the ONLY access path used by `tool_pairing_history.py` | `daemon/config.py` near `:9525-9560` (insertion) + the boot INFO `:11579-11585` (F8-owned, names both switches) | — | — | AC1.9 |
| T1.7 | Wire SW1 into L1 + S1 + H2 | With SW1 OFF: the probe reports CLEAN on a phantom-only history; the heal mints no synthetic, moves no TM, and rewrites nothing; H2 returns the v1 union | `:747-862`, `:385-744`, `:230-285` | T1.6, T1.3-T1.5 | — | AC1.10 |
| T1.8 | Write P1's unit suite | New class in NEW `test_reid_empty_id.py` (NOT an extension of `test_full_history_heal.py` — that file stays byte-identical for the T-16 corpus) carrying the P1 ids of `test-plan.md` §2 (M1, M1b, M2, M3, M3B, M6, M14, M15, M19, M20, M21, M32, M33, M34, M38, M40, M41, M42, M43, M44, **M45**). Follow the file's conventions (literal message lists, direct helper calls, rationale in docstrings) | `test_reid_empty_id.py` | T1.3-T1.7 | — | AC1.11 |
| T1.9 | Assert the surviving pins | `:1217` (`test_extract_tool_call_ids_skips_malformed_invalid_entry`), both `removed_duplicate_indices == []` pins, the four canonical-literal pins, the probe-perf pins, the compaction ↔ validator pin (`test_compaction.py:5523`) — all GREEN, **no edits** (P1 edits no file outside its hunk list) | (no edits) | T1.8 | — | AC1.12 |

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC1.1 | `ToolPairingHealReport` carries `rewritten_messages` (default empty) with a docstring stating the caller contract |
| AC1.2 | `_iter_falsy_id_entries` exists between `:227` and `:230`, yields `(entry, field, ordinal)` for dict and object entries, and counts ordinals across both fields in wire order |
| AC1.3 | With SW1 ON, `_extract_tool_call_ids` returns a deduped union and the `:1217` pin is GREEN; with SW1 OFF it returns today's union |
| AC1.4 | A falsy-id entry is re-id'd to `call_<24hex>` **on the same AIMessage object** (identity preserved: the object is not replaced and does not acquire a `RemoveMessage`); the entry stays in its original field; the re-id'd message appears in `rewritten_messages`; **the SAME-object rule is explicit for the (i)-branch re-id'd real `ToolMessage` too** — its `tool_call_id` is reassigned on the SAME `ToolMessage` object (no copy, no `model_copy`), and its message `.id` is unchanged, which is exactly what the D44 sibling-field hop upserts by; no stub is ever minted with a falsy `tool_call_id` |
| AC1.5 | **Move-not-mint:** when an answer for the minted id already exists anywhere in the payload, it is MOVED into the adjacent block and **no second `ToolMessage` for that id exists anywhere in the payload afterwards** (no two TMs for one id); a move-only heal records a **moved-ids entry** in the report |
| AC1.6 | **uuid4 confinement (re-scoped v3; (iii) SPLIT BY PHANTOM POSITION, v5 — B1; aligned with `plan-overview.md` §8 SC4 + F12):** (i) a **healthy** message with `.id is None` gets **no** id and does **not** appear in `rewritten_messages`; (ii) a message with a **falsy-id entry** and `.id is None` gets a **uuid4 assigned AND appears in `rewritten_messages`**; **(iii) the re-heal steady state is split by phantom position — the single "second report is empty" clause is DELETED (it was unsatisfiable under the plan's own cross-pass move-not-mint):** **(iii-a) mid-history, persisted** — the second heal is **MOVE-ONLY**: a **moved-ids entry is present** (F12's moved-ids record — a moved answer IS a heal), `rewritten_messages` is **EMPTY** (no re-id this pass — the re-id persisted), `synthesized` is **EMPTY** (no second stub is minted — the existing answer is MOVED, cross-pass, keyed on the D3 marker), **exactly one stub** for S exists in the payload, and the wire is **1:1** (exactly one result per declared id); **(iii-b) tail-adjacent, persisted** — the probe is **CLEAN** (`tool_pairing_history.py:854-855`, `graph.py:689-690`): **no heal runs at all**, the report is empty because nothing ran, and **no stub is minted**; **(iii-c) non-persisted re-heal** (the prior heal never reached a checkpoint write) — `rewritten_messages` is **NON-empty** (the re-id rides again) and the **same S** is recomputed from the same `(msg.id, ordinal)`; (iv) **negative:** no `partner-synth-*` stray carrying an undeclared `tool_call_id` survives two dispatches |
| AC1.7 | **Collision determinism:** given an existing id in the payload that collides, the mint is deterministic and re-running the heal on the same input yields the SAME id (no second synthetic, no orphaned stub) |
| AC1.8b | **L1b "stray falsy TM":** the probe flags any `ToolMessage` with `tool_call_id` in {`''`/`None`}; the heal applies (x)/(y); a healthy payload is probe-CLEAN (no-op); the probe-perf pins stay GREEN (one truthiness check per `ToolMessage` inside the existing pass; no second pass) |
| AC1.8 | The probe returns `True` for a phantom-only history (Shape A and Shape B variants) — **L1 flags a falsy id in `tool_calls` AND a falsy id in `invalid_tool_calls`** — and `False` for a history that is clean under the new semantics; **no L2/L3 behaviour exists** (a within-message duplicate and a duplicate-TM block both remain probe-CLEAN, matching HEAD) |
| AC1.9 | SW1 resolves default-ON, raises on an unrecognized value, installs once at config resolution, and emits a boot INFO line naming `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS` |
| AC1.10 | With SW1 OFF: probe CLEAN on a phantom-only history, no synthetic minted, no TM moved, nothing rewritten |
| AC1.11 | P1's suite is green and non-vacuous (each row goes RED under its mutation in P4) |
| AC1.12 | Every pin in T1.9 is GREEN |

---

## 5. Tests owned

| Mutation row | Test id | Home |
|---|---|---|
| M1 | `test_probe_flags_empty_id_entry` (Shape A + Shape B) | P1 |
| M1b | `test_falsy_id_helper_sees_empty_and_missing_ids` | P1 |
| M2 | `test_heal_reids_empty_id_entry_and_synthesizes_stub` + `test_heal_reids_empty_id_entry_pairs_adjacent_real_tm` | P1 |
| M3 | `test_empty_id_reid_deterministic_and_idempotent_across_heals` | P1 |
| M3B | `test_synthetic_id_collision_is_deterministic_and_excludes_own_derived_ids` (A-M6) | P1 |
| M6 | `test_extract_tool_call_ids_dedupes_duplicate_ids_in_union` (H2, gated) | P1 |
| M14 | `test_kill_switch_restores_legacy_blindness` (SW1) | P1 |
| M15 | `test_tc_id_from_entry_returns_none_for_falsy_ids` | P1 |
| M19 | `test_reid_preserves_message_object_identity` (B4 — same object; no `model_copy`) | P1 |
| M20 | `test_uuid4_confined_to_falsy_entry_branch` (A-M5 — re-scoped v3; **(iii) SPLIT BY PHANTOM POSITION, v5 — B1**, aligned with SC4/F12: healthy None-id ⇒ no id + not in `rewritten_messages`; falsy-entry None-id ⇒ uuid4 assigned AND present in `rewritten_messages`; **(iii-a) mid-history persisted ⇒ move-only second heal: moved-ids entry present, `rewritten_messages` EMPTY, `synthesized` EMPTY, exactly one stub, wire 1:1; (iii-b) tail-adjacent persisted ⇒ probe CLEAN (`:854-855`/`graph.py:689-690`), no heal, empty report, no stub minted; (iii-c) non-persisted re-heal ⇒ `rewritten_messages` NON-empty, same S recomputed**; negative: no `partner-synth-*` stray with an undeclared `tool_call_id` survives two dispatches) | P1 |
| M41 | `test_l1b_revert_x_falsy_tm_ships` (BLK-1b — revert (x): the falsy TM ships) | P1 |
| M42 | `test_l1b_revert_y_stray_survives` (BLK-1b — revert the (y) drop: the stray survives) | P1 |
| M43 | `test_marker_write_dropped_second_stub_at_dispatch_2` (BLK-1b — drop the D3 marker WRITE ⇒ second stub at dispatch 2) | P1 |
| M44 | `test_pre_salt_id_recorded_idempotence_regression` (BLK-1b — record the pre-salt id ⇒ idempotence/collision regression) | P1 |
| M21 | `test_move_not_mint_yields_exactly_one_result_per_id` (B7) | P1 |
| M33 | `test_pre_step_runs_before_phase_1_walk` (pre-step-before-Phase-1 ordering — relocate the pre-step after the Phase-1 walk ⇒ no stub is minted) | P1 |
| M32 | `test_reid_entry_never_moves_between_fields` (F4 field preservation — move a re-id'd entry across `tool_calls`/`invalid_tool_calls` ⇒ RED) | P1 |
| M34 | `test_move_not_mint_holds_across_dispatches` (B7 — the dispatch-2 **persisted** shape: after the re-id persists, dispatch 2 MUST NOT mint a second stub) | P1 |
| M38 | `test_probe_flags_falsy_id_in_invalid_tool_calls` (F12 — L1 flags falsy ids in BOTH fields) | P1 |
| M40 | `test_no_two_tool_messages_for_one_id_after_a_move` (F1 — the moved source TM is suppressed at its original position; `n`/`:460` and `next_non_tool_after`/`:464` are computed on the ORIGINAL list) | P1 |
| M45 | `test_carried_tm_none_id_gets_uuid4` (S1 — a carried TM with `.id is None` gets a uuid4 so `add_messages` upserts instead of appending) | P1 |

Full matrix: `test-plan.md` §2.

## 6. Risks carried

- **R2** — mitigated by T1.4a (move-not-mint) and asserted by M21.
- **R3** — the pre-step must skip entries it cannot re-id and must not mint a falsy-`tool_call_id` stub for them (M2's negative assertion).
- **R5** — the synthetic id is anchored on the message `.id`; U5/R5 pins (P4) prove stability.
- **R7** — the probe gains ONE leg inside the existing pass; probe-perf pins stay GREEN.
- **R9** — P1 only PRODUCES `rewritten_messages`; P2 persists it.

## 7. Exit evidence (pasteable)

```
grep -n "rewritten_messages\|_iter_falsy_id_entries\|tool_pairing_reid" daemon/tool_pairing_history.py
grep -n "call_\|sha256" daemon/tool_pairing_history.py | head -20
grep -n "model_copy" daemon/tool_pairing_history.py
grep -n "ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS" daemon/config.py daemon/tool_pairing_history.py
grep -c "removed_duplicate_indices" daemon/tool_pairing_history.py
cd /home/nea/ensemble-src-wt-tool-pairing-empty-id && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh tests/unit/tool_pairing_history/test_full_history_heal.py tests/unit/tool_pairing_history_gate/ -p no:randomly -q
```

`grep -n "model_copy" daemon/tool_pairing_history.py` must show **no new** occurrence in the pre-step (the W4 precedent at `:967` may remain — that is a different seam and its object-return contract is already correct). `removed_duplicate_indices` must still have **no producer** (H3 dropped).
