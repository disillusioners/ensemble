# decisions — tool-pairing-empty-id — **v6 (REVISED IN PLACE)**

**Status:** **v6 (in place) — anchor correction only: boot INFO `:11560-11585` → `:11579-11585`. No decision CHANGED — ledger hygiene.**

**This file is a LEDGER. The plan BODY is authoritative** (`plan-overview.md` + `phase0-plan.md` … `phase6-plan.md`). Every row mirrors a body statement CHARACTER-IDENTICALLY. Where a row and a body statement differ, **the body wins** and the row is the defect (POK `plan-body-ledger-agreement`). No marker grep detects this mismatch.

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` (the `logger.info` block at HEAD) | Changelog v4 row 3 · D3 row | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **D40/D41/D42 reordered** into numeric position (they sat after D45) — §1 now reads D1…D45 in numeric order; no row text changed | §1 (the D40/D41/D42 rows now sit between D39 and D43) | W3 note 6 |
| 2 | **D16 parenthetical aligned (W3 note N8)** — the v3-era "`e.body["message"]`, fallback `str(e)`" parenthetical is replaced by the D43 NEVER-RAISING ladder shape (`Mapping.get("message")` → `body["error"]["message"]` → `str(e)`) | the D16 row | W3 note N8 |
| 3 | **Changelog v4 row 2's boot-INFO anchor** updated to the v5 single-owner reading (the boot INFO line `:11579-11585` is owned by F8/P1 and names BOTH switches) | Changelog v4 row 2 | N11 |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **W3** — the (i)-branch TM hop is decision **D44** (the collision with `phase3-plan.md`'s D43 = the extraction ladder is resolved); the header now reads **D1–D44** | §1 D44 · the header of §1 | W3 |
| 2 | **W2** — the SW1 kill-switch row states that SW1 wraps the **whole** `:11736` gate expression; §6.1's F8/F30 rows cite the **disjoint** getter ranges (`:9525-9540` / `:9541-9560` — INSERTION-POINT templates) with the shared boot INFO line owned by F8 (single owner, names both switches) | the kill-switch table, SW1 row · `plan-overview.md` §6.1 | W2 |
| 3 | **W1** — the (y) drop is recorded in the payload-only `dropped_stray_ids` field, never `removed_message_ids` | §3b (the known-limitations table) · §2 (B8 note) | W1 |
| 4 | **Ledger closure** — the council's undetailed labels I/K/O/E are dispositioned (§2b) | §2b | Ledger |
| 5 | **F3 / F4 / F18 / F7** limitations recorded in one place (§3b): the 400 channel carries no family; the `ValueError` 200-body channel is non-covered; SC1(iii) is a partial disclosure; the OFF claim is lane-suite scoped | §3b | F3, F4, F18, F7 |
| 6 | **Audit residue (b)** — the phase4 B8-pin row is renumbered **D45** (it collided with phase2's D26); D26 remains the B8 decision mirrored from phase2, and the §2b/§6 ranges still read `D1–D45` | §1 header `D1–D45` · the D45 row | W3 |
| 7 | **Audit residue (c)** — §6 now states the matrix runs `M1..M45` (with letter variants) vs `A-M1..A-M11` | §6 | W3 |
## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **B7** — **D39** is rewritten: move-not-mint applies **ACROSS ALL PASSES** to every synthetic id the pre-step has EVER minted for M, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` — **re-id-provenance ids ONLY**, not "any declared id answered anywhere" (cross-message reuse stays legitimate per W1(c)). **D43 (new)** records the (i)-branch re-id'd real `ToolMessage`'s **own persistence hop** through all six hops (upsert in place, its message `.id` unchanged; no `RemoveMessage` for the vacated position) | D39 · D43 · the header "D1–D43" | **B7** |
| 2 | **F3** — **D16** is rewritten: the family runs on the **bare-`APIError` branch ONLY**; the 400-channel call at `:1003` and the four pinned literals stay **byte-unchanged** and do NOT gain the family (a 400-channel body carrying a NEW literal stays terminal — disclosed as U24). The SW1 kill-switch row now names the **whole `:11736` gate expression** | D16 · the kill-switch table's SW1 row · **§3b "Known limitations of this lane" (new)** | F3 |
| 3 | **F4** — the harvest WARN's scope is recorded as the **bare-`openai.APIError` branch only** (the 400 channel is not harvested) | the note under the kill-switch table · §3b | F4 |
| 4 | **F9** — the **A-M5** map row is reworded: the uuid4 confinement is **folded into T1.4** (the standalone task T1.4b is **DELETED** in v3) and the uuid4 must persist via `rewritten_messages` | the A-M5 row in the amendment map | F9 |
| 5 | **F6** — **D19** is aligned **character-identically** to `phase3-plan.md`'s D19 row (the body wins: "The channel hunk sits … before `:1059`") | the D19 row | F6 |
| 6 | **F18 / F19 / F7** — **§3b** (new) discloses the four known limitations: the 400 channel carries no family; the `ValueError` 200-body channel is non-covered; **SC1(iii) is a PARTIAL disclosure**; the OFF claim is **lane-suite scoped** | §3b | F18, F19, F7 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **D3 amended** → provider-shaped `call_`+24hex deterministic id | U1 under-weighted; no synthetic `tool_call_id` has ever shipped from this fleet | D-B, A-M2 |
| 2 | **H3 → "Deferred follow-up"** with the exact evidence it would need; **L2/L3 → the same follow-up** | Leader ruling D-A + the probe/heal alignment doctrine | D-A, B5, B6 |
| 3 | **Watchover `graph.py:13701` → document-and-defer** with its bounded failure mode | Out of the lane's fence; a probe is a follow-up | D-D, A-M7 |
| 4 | **A-M9 (third stub text) → follow-up** with the dishonest-cause caveat | Not wire-correctness | A-M9 |
| 5 | **A-M11 (F9–F13 redundancy) → hypothesis**, to be settled by the round-trip pin | Runtime reducer behaviour is unverified; not a removal basis | A-M11 |
| 6 | **B8 → pre-existing defect record** (fix in-lane only if the pin trips) | The lane must neither absorb nor ride over it | D-E |
| 7 | **Two boot-time kill-switches** recorded, with the restart-not-flip consequence | The gate table is only honest if the switch semantics are stated | A-M1 / D5 |
| 8 | **Mutation-row ↔ amendment-item map** added | `M*` (mutation rows) and `A-M*` (architecture amendments) are different sequences and were collision-prone | — |

---

## 1. Decision log (D1–D51)

| ID | Decision | Rationale | Rejected alternatives | Phase |
|---|---|---|---|---|
| D1 | **Adopt candidate (c) RE-ID + ANSWER** as the fleet semantics for empty tool_call ids — two seams (S1 pre-send heal pre-step; S2 commit-boundary W4) plus the hardenings that survive v2 (H1 at the commit boundary, H2 gated) | `semantics-decision.md` v2 §Decision — THE BINDING DECISION. An empty id is a real wire-declared call; the live 400 is the *pairing* flavour, so the gateway reaches its pairing check and complains about the **missing answer**; the fix supplies that answer with production-proven machinery and changes nothing else about what executes | (a) ANSWER with `""` (cannot represent two empty ids; inverts 12 truthiness guards); (b) DROP/SANITIZE (drops declared intent, routing/payload divergence, no precedent) | Global |
| D2 | S1 and the probe leg live INSIDE the shared helpers, never per-site | `_ensure_full_history_pairing` (`graph.py:591-691`, **heal call `:696`**) is the single choke point for all five agent-loop invoke sites | Per-site insertion | P1 |
| D3 | **v2-AMENDED.** Provider-shaped synthetic id: `call_` + 24 lowercase hex from `sha256(f"{msg.id}\|{ordinal}")[:24]` — deterministic, distinct per entry, id-format-class risk retired; forensics in `additional_kwargs["tool_pairing_reid"]` (wire-inertness pinned by U8) | No synthetic `tool_call_id` has ever shipped from this fleet (every stub reuses the provider's id: `tool_pairing_history.py:344`, `graph.py:569`, `instance_messaging.py:554`); the only in-repo id-shape handling is display-only (`long_tool_nudge.py:1153`) | `tc-synth-` namespace (v1 — first non-provider-shaped id on the wire); uuid4 per mint (non-deterministic) | P1 |
| D4 | `_tc_id_from_entry` UNCHANGED; visibility via `_iter_falsy_id_entries` | A sentinel would make the truthiness-guarded consumers act with a WRONG key (the candidate-(a) blast radius) | Sentinel/`""` return | P1 |
| D5 | SW1 `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS`, default ON, **boot-time**, gating L1 + S1 + W4's gated branches + H2. A U1 refusal needs a **restart**, not a flag flip | OFF must restore today byte-for-byte; the value installs once at config resolution | Per-call env read | P1 |
| D6 | The W2 no-healable predicate gains `rewritten_messages` — **exactly one home** (`:10845-10860`) | A re-id-ONLY heal is otherwise mislogged; the post-compaction W2 path has no predicate and needs none | Leaving it unchanged | P2 |
| D7 | **H2 (GATED)**: order-preserving union dedupe; the falsy-id skip REMAINS | Closes the Shape-B double-*stub* cascade at the source; the `:1217` pin survives | Consumer-side dedupe | P1 |
| D8 | **H3 is OUT of the lane.** `removed_duplicate_indices` stays unused | Alters turns HEAD calls CLEAN; keep-first premise unproven for persisted synths; D39 makes it unnecessary. See §2 | Gating H3 (still alters clean turns when ON) | P1 |
| D9 | Re-id is assigned on the **SAME AIMessage object** — new lists of new entries; **never `model_copy`**; entries never move between fields | Identity-based removal (`:719-727`) + rebuild substitution (`:476`): a copy either triggers a `RemoveMessage` or leaves the payload unfixed | v1's `model_copy` wording | P1 |
| D10 | The fresh path is re-id'd at the commit boundary by W4, not at the tool node | The tools node reads the committed `tool_calls` verbatim (`:913-918`) | Re-id after the tools node | P2 |
| D11 | W4 re-uses the SAME scheme as S1 | One determinism story | A second scheme | P2 |
| D12 | **SIX** hop sites must thread `rewritten_messages`; **no seventh** arm is invented for the two log-only heal sites | Arms `:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11766-11774`, `:11776-11781`, `:11783-11796` | Adding arms for the log-only sites | P2 |
| D13 | The post-compaction W2 arm gets its OWN hop | All three accumulator arms must thread the field | Primary arms only | P2 |
| D14 | Arm (a): the re-id list rides **after** `_repair_channel`, filtered by **message id** | `_repair_channel` starts with `RemoveMessage(REMOVE_ALL_MESSAGES)` (`:11741`/`:2992-2993`); `_kept_pairing`'s tool_call_id filter cannot express "AIMessage removed by the surgery" | v1's tool_call_id filter | P2 |
| D15 | The four pinned literals keep positions 1-4 **byte-identical**; the normalized family R1–R4 is matched after them | Reordering changes the reported signature for pinned bodies | Inserting a family rule above the canon | P3 |
| D16 | **v3-AMENDED (v5 parenthetical aligned to D43).** Match on the **extracted provider message** — through the **NEVER-RAISING ladder** (`Mapping.get("message")` → `body["error"]["message"]` → `str(e)`; D43) — on the **bare-`APIError` branch ONLY**. The 400-channel call at `llm_error_classifier.py:1003` (inside `except openai.BadRequestError` `:990`) and the four pinned literals (`:473-478`) stay **BYTE-UNCHANGED** and do **NOT** gain the normalized family. `e.body`/`e.code` ARE available (`openai/_exceptions.py:39-63`) — the v1 premise "the code is not available in a stable form" was mechanically wrong | The envelope is noise and the code is irrelevant to matching; `:1003` and the four literals are PINNED, and the live channel is the bare-`APIError` branch — extending the 400 channel would churn pinned behaviour for no fleet benefit | Whole-envelope matching; code-based matching; adding the family to the 400 channel (a 400-channel body carrying a NEW literal stays **terminal** — disclosed as U24 / a follow-up) | P3 |
| D17 | `ToolPairingInvalidError` stays OUT of `TRANSIENT_EXCEPTIONS` | W2 owns the single bounded retry; the `:574-577` pin must stay GREEN | Adding it (unbounded retry) | P3 |
| D18 | The family ships **PROVISIONAL** until a verbatim live body is captured, the replay runs on the **observed** class, and the second-failure reraise is asserted | U2/U14: zero hits across six log files | Shipping as verified | P3 |
| D19 | The channel hunk sits **after** `_matches_usage_limit` (`:1052`) and `classify_transient_apierror_body` (`:1055-1058`), before `:1059` | Usage-limit and transient classification must keep exact precedence; a pairing body must never be re-typed as transient/quota | Inserting the check earlier (would steal precedence) | P3 |
| D20 | SW2 `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` is **separate** from SW1, **boot-time** | Independent blast radii: re-id semantics vs reactive trigger surface | One merged switch | P3 |
| D21 | The harvest WARN is **ungated** | Gating it would blind the only instrument that can close U2/U14 | Gating under SW2 | P3 |
| D22 | The fails-at-base proof runs in a THROWAWAY DETACHED worktree at the base commit | The canonical mutation/gate shape | Stashing the lane tree | P4 |
| D23 | The mutation matrix runs in a THROWAWAY DETACHED worktree at the lane tip | The lane tree is never left mutated | Mutating the lane tree | P4 |
| D24 | The outgoing payload is captured at the choke point AND re-checked on the wire, and the wire assertion proves **one result per declared id** | Helper-level assertions prove nothing about what the gateway sees; arity is the B7 correctness property | Helper-level only | P4 |
| D25 | A missing `_convert_message_to_dict` symbol FAILS the test | A silently-skipped wire assertion is a vacuous gate | `importorskip` | P4 |
| D26 | **B8**: no change to the pre-existing CLE/C2 code; pin it and fix in-lane **only if the pin shows this lane triggers it** | Neither absorb an unrelated defect nor ride over one | Pre-emptive in-lane pre-filtering | P2, P4 |
| D27 | **Tier 2** whole-tree dual-side | The diff touches `daemon/graph.py`, on the mechanical core-seam list | Tier 1 | P5 |
| D28 | BASE leg FIRST, never concurrent | The digest canon | Concurrent legs | P5 |
| D29 | The digest FORM travels with each sha | Cross-form comparison false-mismatches | Bare sha | P5 |
| D30 | The verdict is a SET comparison | Sets, not counts | Count comparison | P5 |
| D31 | The lane's packs are registered in `PACKS.md` | "A pack that is not registered is not gate-verifiable" | Ad-hoc packs | P5 |
| D32 | **v2 — a scoped OFF leg is part of the gate** | The gate table's "what OFF restores" is testable and must be tested | Trusting the table | P5 |
| D33 | The version slot is DERIVED LIVE and NEVER reserved | POK `release-03`; a burned slot is cured by a NEW slot | Treating `v0.32.83` as a reservation | P6 |
| D34 | The bump is a POST-TIP commit ON `latest`; the ANNOTATED tag sits AT the bump | POK `release-01` + `landing-02`; `git describe --tags --exact-match HEAD` must equal `$VERSION` (`stage.sh:205-209`) | Tagging at a merge with a later bump | P6 |
| D35 | The bump touches **FIVE** files in ONE commit | `pyproject.toml:3`, `daemon/__init__.py:3`, `uv.lock:482`, `tests/test_api.py:227` (asserts the literal), `CHANGELOG.md`. `frontend/package.json:3` is `"0.0.0"` ⇒ FE files are assert-UNCHANGED | Bumping only `pyproject.toml` (the API version test goes RED) | P6 |
| D36 | `ENSEMBLE_ROLLBACK_SAFE=1` explicit, only because the tag-to-tag migration delta is EMPTY | `stage.sh` derives it by a full-history DDL grep and exits 78 on legacy trees | Letting stage derive it | P6 |
| D37 | No second disk gate; the 12 GiB bypass is **NOT** pre-authorized | The gate ships at `stage.sh:249`/`lib.sh:2426`; the bypass is an operator decision journaled `headroom_bypassed:true` | Adding a gate; pre-authorizing the bypass | P6 |
| D38 | **NO live promote** | staging never touches `current`; the Emperor's ceremony owns the flip | Promoting | P6 |
| D39 | **Move-not-mint** is part of S1: before answering id X, reuse/move an existing `ToolMessage` with `tool_call_id == X` into the adjacent block. It applies **ACROSS ALL PASSES** to every synthetic id the pre-step has EVER minted for M, read from the D3 forensic marker `additional_kwargs["tool_pairing_reid"]` — **re-id-provenance ids ONLY**, not "any declared id answered anywhere" (cross-message reuse stays legitimate per W1(c)) | 1 declared / 2 answered is worse than the 2013 it replaces; the wire invariant is exactly one result per declared id. Scoping the move to this pass's ids was the B7 defect: dispatch 2 minted a SECOND stub ⇒ 1 declared / 2 answered | Minting unconditionally (v1); scoping the move to this pass's ids (the B7 defect) | P1 |
| D40 | **L2/L3 are OUT of the probe**; only L1 remains | Probe/heal alignment: no persisted-path heal action exists for either leg | Keeping L2 and accepting perpetual re-flag | P1 |
| D41 | Arm (c): the guard `:11784-11789` MUST include the re-id list | A re-id-only return through the plain arm is otherwise silently dropped | Relying on other accumulators | P2 |
| D42 | The commit-boundary gate admits `tool_calls or invalid_tool_calls` | Shape A never reached W4 (B1) | Routing the fresh response through S1 | P2 |
| D43 | **The provider message is extracted through a NEVER-RAISING ladder**: `Mapping.get("message")` → `body["error"]["message"]` → `str(e)`. A missing key, a `None` body, or a non-mapping body falls through to the next rung; the ladder never raises `KeyError`/`TypeError` | An unhandled `KeyError`/`TypeError` inside the classifier would crash the agent turn — a worse outcome than a missed signature | Direct `e.body["message"]` indexing |
| D44 | **The (i)-branch re-id'd real `ToolMessage` gets its OWN persistence hop** — a sibling report field (or a widened `rewritten_messages`) carried through **all six hops** (arms `:10792-10800`, `:10838-10844`, `:11293-11301`; assembly arms `:11766-11774`, `:11776-11781`, `:11783-11796`), so the persisted TM is **upserted in place** (its message `.id` is unchanged) rather than appended again. No `RemoveMessage` is emitted for the vacated position | Without the hop, dispatch ≥2 ships `tool_call_id=''` — the re-id'd TM never reaches the checkpoint, so the persisted stray stays and a second stub is minted (B7) | Re-using the existing `rewritten_messages` field without widening it (the field carries `AIMessage`s, not `ToolMessage`s); a seventh arm for the two log-only sites (out of fence, U9) | P1, P2 |
| D45 | The B8 pin asserts the C2 return path under the lane's hops and **does not** fix the pre-existing code unless it trips | The lane must neither absorb an unrelated defect nor ride over one | Pre-emptive in-lane pre-filtering | P4 |
| D46 | **LEADER AMENDMENT A1 (2026-12-17) — the arm-(a) surgery filter SPLITS the predicate by list.** The re-id'd AIMessage list filters by message `.id` ∈ the surviving-message-id set derived from `_repair_channel` (all surviving message types); the sibling (i)-branch `ToolMessage` list filters by `tool_call_id` ∈ `_channel_ai_tc_ids` (the declared tool_call ids of the surviving AIMessages) | A `ToolMessage`'s own `.id` is a different id space and no AIMessage message-id set exists at HEAD (`graph.py:11741-11754`) — the pre-amendment single predicate dropped every (i)-branch TM on the surgery path, making D44's hop dead there. Mutation row **M46** | Keeping the single message-id predicate for both lists | P2 |
| D47 | **LEADER AMENDMENT A2 (2026-12-17) — the SW2 read path is EXPLICIT and cycle-free.** `daemon/config.py:44-47` imports `daemon.llm_error_classifier` at module level ⇒ a module-level `from .config import ...` in the classifier is a hard import cycle (daemon would not boot). The classifier reads SW2 via a **function-local import inside the F28 block** (`get_tool_pairing_signature_family_enabled`) or a **push-install** from `load_config` (mirroring `configure_transient_channel_patterns`, `config.py:11596`). Added test imports `daemon.llm_error_classifier` and `daemon.config` in BOTH orders (subprocess) | The module-import graph is config → classifier one-way; the plan's "No cycle" claim was a data-flow claim only. An import-cycle regression must go RED | A module-level classifier→config import; an unstated read path | P3 |
| D48 | **LEADER AMENDMENT A3 (2026-12-17, after the P0 canary) — the U1 canary request MUST include a minimal leading user turn** (the real wire shape) before the assistant tool_call + matching tool message. Verdict taxonomy UNCHANGED: ACCEPTED = 2xx (record HTTP status + finish_reason); REFUSED = 400 whose body matches the PAIRING FAMILY ⇒ STOP; INCONCLUSIVE = anything else **including the 1214 structural class** ⇒ retry, max 3, then STOP/BLOCKED | The exact-canary shape (assistant tool_call + tool message, NO user turn) returned HTTP 400 `upstream_error_code 1214` "The messages parameter is illegal" — a structural message-list rule, NOT a pairing-family body (INCONCLUSIVE, not REFUSED). The diagnostic carrying the IDENTICAL synthetic `call_<24hex>` pair plus a leading user turn returned HTTP 200 (finish_reason stop) ⇒ **U1 = ACCEPTED on the diagnostic** — the gateway accepts provider-shaped synthetic ids in the real wire shape | Keeping the user-less two-message list (provider-illegal) | P0 |
| D50 | **LEADER RULING (2026-12-17, code-review council B-IMPL-1): the POST-ASSEMBLY NO-DUPLICATE-IDS invariant is SWITCH-INDEPENDENT.** Arms (a)/(b) must SUBSTITUTE each re-id'd rider into the `_repair_channel` / `outgoing_prefix` prefix by `.id` (position-preserving) and APPEND only entries ABSENT from the prefix (absent AIMessage riders are dropped — M25's intent; absent TMs — the M46 surgery-removed shape — are still appended, gated by a re-add predicate that reads BOTH `tool_calls` and `invalid_tool_calls`). A logged post-assembly invariant enforces "no duplicate ids after the sentinel" (keep first) and runs under BOTH switch states, so it also collapses the PRE-EXISTING arm-(b) `pairing_synthesized_msgs` stub duplication (council N7: stubs inserted in place at `graph.py:9287` ride both the prefix `:9315` and the rider list `:11908` at BASE, and `RemoveMessage(id=…)` placed BEFORE the sentinel is discarded by the reducer slice) | On the `REMOVE_ALL_MESSAGES`-first path `add_messages` returns `right[remove_all_idx+1:]` with NO id-merge (`langgraph/graph/message.py:212-213`; the `merged_by_id` upsert `:215-235` runs only on the non-sentinel path), so a rider that is already present in the prefix is duplicated in the channel ⇒ 1 declared / 2 answered (B7) on the surgery/precall paths | Leaving the riders appended after the prefix (the reviewed defect) | P2/P4 |
| D51 | **T-15 REVIEWER RULING (2026-12-18, gate tip `604420fc0`): the two RENAMED classifier tests — `test_2013_invalid_params_typed_pairing_invalid` and `test_invalid_params_2013_typed_not_usage_limit` (`tests/unit/test_llm_error_classifier.py:1205`, `:1650`) — are EXPECTED CHURN, not net-new red, and each pins SW2 ON via the §5.3 mechanism (2) GETTER MONKEYPATCH (`monkeypatch.setattr(daemon.config, "get_tool_pairing_signature_family_enabled", lambda: True)` at `:1211-1216` / `:1656-1661`).** The T-7/T-8 comparison form is the NODE-ID-ONLY digest: a renamed node is compared under its NEW id and adjudicated against its OLD id's verdict — a rename is never counted as a net-new failure, and a vanished old id is never counted as a resolved red without its rename mapping. | The classifier reads SW2 through a function-local import at call time (`llm_error_classifier.py:662`, `:664`), so an env flip is vacuous on an imported module and the boot-time cached getter must be bypassed, not shadowed; both tests drive the bare `openai.APIError` channel where the pairing signature is SW2-gated (`:664`) BEFORE `_matches_pairing_invalid` (`:666`), so under ambient SW2=OFF the 2013 body is never typed `ToolPairingInvalidError` — the pin is what exercises the ON path, and the OFF leg stays owned by M27. No assertion weakened (the −2 lines are the two old `def` signatures; the +16 are two `def ...(self, monkeypatch)` lines + two 7-line pin blocks; `monkeypatch` restores the attribute at teardown). | An env-level `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=1` flip (vacuous — boot-time cached getter); counting the renames as net-new red; comparing digests on file-level counts instead of node ids | P4 / T-7 |

---

## 2. Deferred follow-ups (v2 — with the evidence each would need)

| Item | Why deferred | Evidence it would need to land |
|---|---|---|
| **G6 — arm-(b) orphan pairing stubs for summarized-away parents** (re-review ledger item, 2026-12-17) | Out of this lane by ruling:
  the arm-(b) `pairing_synthesized_msgs` filtering is NOT changed here (D50 collapsed the *duplicate*, not the *orphan*). An orphan stub whose
  parent AIMessage was summarized away persists in the precall prefix | a follow-up that filters arm (b)'s stubs with `_precall_declared_ids`
  (the both-fields declared-id set of the precall prefix) + a mutation row |
| **H3 — duplicate-`ToolMessage` keep-first removal** (was F5, mutation row M9) | It **alters turns HEAD calls CLEAN** (the probe is set-based `:826-831` with membership `:850-855`) and writes the checkpoint via `RemoveMessage` (`:725`→`:733`→`graph.py:10797-10800`). Its keep-first premise — "real TMs precede synths" — is proven only for Phase-1-minted synths (block-end `:573-574`); **persisted** synths are appended at the channel end (`:10792-10795`) with no ordering guarantee | (i) a proof of the actual partner-synth-vs-real-TM ordering inside one block on a **persisted** history (probe the real shapes, not the mint order); (ii) an explicit decision on whether the removed TM's `RemoveMessage` sentinel is threaded (channel write vs payload-only); (iii) a pin that the partner-synth exemption (`:631-637`, keyed on the **message** id `:348-361`) is evaluated BEFORE any duplicate check; (iv) a kill-switch, since the effect is visible on clean turns |
| **L2 — within-message duplicate NON-empty ids (probe leg)** | No persisted-path heal action exists; only W4's `__dup{N}` (`:959-962`) touches it, and only on the fresh path. A probe leg without a heal re-flags every dispatch and mislogs the W2 no-healable predicate every retry | a persisted-path heal action that de-duplicates a **declaration** — which requires deciding whether removing one of two same-id entries is inside semantics (c) (it is a removal, not a re-id) |
| **L3 — duplicate TMs in one block (probe leg)** | Died with H3 | the same evidence as H3 |
| **A-M9 — third re-id-provenance stub text** ("the provider returned an empty tool_call id; the call was not executed") | Not wire-correctness. **Caveat to carry:** after re-id, a `tool_calls`-field entry has a normal id, so `_extract_invalid_only_ids` (`:288-312`) does not classify it as invalid and the model receives `PARTNER_SYNTH_TEXT` — *"daemon restart/crash"* — a **false cause** for a call the proxy mangled | a text-selection mechanism keyed on re-id provenance (not on field membership), plus a decision on whether the wording is user-visible |
| **Watchover send probe (`graph.py:13701`)** | Out of fence (D-D). It ships typed history with no choke point and mints `ToolMessage(tool_call_id=tc.get("id",""))` at `:14300` | the bounded failure mode is already characterized (a 400 becomes fail-closed "mistake" verdicts `:13757-13777`, **not a brick**); a `has_pairing_violations` probe before the send is a cheap follow-up |
| **Shape-B declaration de-duplication** (the same non-empty id in both fields declared twice) | Nothing in (c) de-duplicates a *declaration*; H2 dedupes the id SET, not the wire array, so it only prevents the double-stub cascade. Caught reactively by family R1 and terminating loudly | a semantics decision on declaration removal (see L2's note) |
| **A-M11 — are F9–F13 largely redundant under in-place mutation?** | **Hypothesis only.** `full_messages = [SystemMessage] + list(messages)` copies the list, not the elements, so the channel may already hold the mutated objects; the upsert matters where the payload was rebuilt with copies (precall compaction `:10777-10778`, post-compaction `:10945-10946`/`:11151-11152`). Runtime reducer behaviour is UNVERIFIED | the F22 round-trip pin + a reducer-behaviour probe. **F9–F13 are NOT removed on this basis.** |
| **B8 — pre-existing stale-sentinel `ValueError`** | **Recorded as a separate pre-existing defect** (D-E): W1-arm sentinels are collected pre-invoke (`:10796-10800`) → the invoke raises CLE → the handler persists the compaction replacement through the seam (`:11095-11102`) whose builder rewrites the channel under `REMOVE_ALL_MESSAGES` (`compaction.py:386-392`) → a heal-removed id inside the summarised span is now absent → `add_messages` raises on an absent-id `RemoveMessage` (langgraph 1.0.9 `graph/message.py:227-230`) → the node raises at superstep end after a successful invoke, nothing persists. **Live occurrence UNVERIFIED.** | if the M29 pin trips, this lane **broke it** ⇒ fix in-lane (pre-filter C2 sentinels/re-ids against the post-seam channel); otherwise it lands as its own defect ticket |

---

## 2b. Ledger closure (v4) — the council's undetailed labels, dispositioned

The council's remaining labels are now dispositioned, so the ledger does not stay open:

| Council label | Meaning | Disposition |
|---|---|---|
| **I** | F7 invalid-field assignment target | **Covered by the F11 W4 same-field write-back pin (M37)** — W4 writes the re-id'd entry back to the field it came from |
| **K** | L1 probe falsy-id scope | **Covered by F12 + L1b** (M38 for the both-fields scope; M41/M42 for the stray-TM heal) |
| **O** | Choke-point-per-site coverage | **Covered by the five invoke-site rows** (§5.1) — agentic independently verified all five; **M13** covers I5 |
| **E** | M23 redundant RED reason | **Minor-text fold** in M23's row |

---

## 3. Kill-switches (v2 — both BOOT-TIME)

| Switch | Default | Gates | What OFF restores | Consequence to state in the release |
|---|---|---|---|---|
| `ENSEMBLE_TOOL_PAIRING_REID_EMPTY_IDS` (SW1) | ON | L1 probe leg · S1 pre-step (re-id, pair-or-stub, **cross-pass move-not-mint** keyed on the D3 marker, forensic marker) · W4 falsy branch · W4 kept-id hole · W4 invalid sweep · W4 early-return relaxation · H2 dedupe · **the WHOLE `:11736` gate expression** (SW1 wraps the entire F31 expression, so OFF restores today's gate literally) | today's blindness exactly: probe CLEAN on a phantom-only history; no synthetic id; no TM moved; W4 leaves falsy ids untouched; H2 returns today's union | **A U1 refusal needs a RESTART, not a flag flip** — the value installs once at config resolution |
| `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY` (SW2) | ON | the normalized family R1–R4 + the bare-`APIError` channel block | today's four-literal match, and a live-class body takes the terminal re-raise (no reactive heal) — **with the ONE intentional additive diagnostic still present: the ungated F29 harvest WARN fires (its never-raising ladder, D43, is evaluated unconditionally; D21/B2)** | Same boot-time semantics |

The harvest WARN is **ungated** by design (bounded diagnostic; gating it would blind U2/U14). It fires on the **bare-`openai.APIError` branch only** — the 400 channel (`:1003`) keeps the four pinned literals byte-unchanged and is **not** harvested.

---

## 3b. Known limitations of this lane (disclosed, not fixed)

| Limitation | What it means on the wire | Disclosed in |
|---|---|---|
| **The 400 channel carries no family** | `llm_error_classifier.py:1003` keeps the four pinned literals byte-unchanged ⇒ a 400-channel body carrying one of the three NEW literals stays **terminal** (no `ToolPairingInvalidError`, no reactive heal) | `plan-overview.md` §10 U24 · `phase3-plan.md` T3.4/T3.9 · `phase6-plan.md` T6.13 (f) · `gate-and-release.md` §3.9 (6) |
| **The `ValueError` 200-body channel is non-covered** | `llm_error_classifier.py:1087-1106` gains **no** pairing check and **no** harvest ⇒ a pairing body arriving on it stays unpaired | `plan-overview.md` §10 U23 · `phase3-plan.md` T3.9 · `phase6-plan.md` T6.13 (f) · `gate-and-release.md` §3.9 (6) |
| **SC1(iii) is a PARTIAL disclosure** | within-message unique declarations and duplicate-`ToolMessage` blocks are **not enforced** on the persisted history; H3 was dropped; family R1 makes the Shape-B shape **loud**, not fixed | `plan-overview.md` §8 SC1 · `phase6-plan.md` T6.13 (g) · `gate-and-release.md` §3.9 (7) |
| **The OFF claim is lane-suite scoped** | the OFF leg proves the OFF behaviour over the lane's own suites; **no whole-tree OFF identity is claimed**. The one intentional additive diagnostic under OFF is the ungated F29 harvest WARN — which SW2=0 leaves UNCONDITIONAL (its never-raising extraction ladder, D43, is still evaluated to feed it; the re-raise is today's terminal re-raise unchanged — the identical story in `phase3-plan.md` T3.2/T3.3, `plan-overview.md` §6.1 F28+F29 + SC8, `gate-and-release.md` T-14) | `plan-overview.md` §6.1 SC8 · `test-plan.md` §4.8/§4.9 · `gate-and-release.md` T-14/T-16 |

---

## 4. Risk register

R1–R7 are carried from `semantics-decision.md` (v2-amended); R8–R15 are plan-anchored.

| ID | Risk | Impact | Likelihood | Mitigation | Owner |
|---|---|---|---|---|---|
| R1 | Gateway rejects the synthetic id shape (U1) | high | low (v2: provider-shaped id reduces it) | **P0's canary is the gate** — REFUSED ⇒ STOP, no strip-mode pre-build, the leader rules; SW1 restores legacy semantics if a refusal appears later | P0, P1 |
| R2 | Mid-history phantom answered twice (**v2: widened by (c)**) | high | certain without the fix | **Move-not-mint** + the "exactly one result per declared id" wire assertion (fails-at-base + canary). Pre-existing non-empty-phantom case untouched | P1, P4 |
| R3 | Un-repairable malformed entries cannot be re-id'd | medium | medium | Bounded perpetual re-heal; never mint a falsy-`tool_call_id` stub for them | P1 |
| R4 | Fresh-response re-id changes the attribution identity | low | — | No functional change — cosmetic | P2 |
| R5 | `.id` instability breaks determinism | high | low | M3 + U5 + R5 round-trip pins | P1, P4 |
| R6 | Gateways MORE lenient than MiniMax | low | — | Harmless | — |
| R7 | Probe cost (+1 leg on the existing O(n) pass) | low | — | Probe-perf pins stay GREEN | P1 |
| R8 | W2 predicate mislabels a re-id-only heal | medium | medium | M16 | P2 |
| R9 | Re-id applied but never persisted | high | medium | Six hop sites, each with a row; SC4 **conditional**; two no-hop sites disclosed | P2, P4 |
| R10 | Version bump breaks `tests/test_api.py:227` | medium | high if forgotten | Five files, one commit; scoped leg | P6 |
| R11 | Release cut on a burned/wrong slot | medium | low | Slot derived live; never re-cut | P6 |
| R12 | 12 GiB disk gate refuses the stage | medium | medium | Exit 78 = documented HOLD; bypass **not** pre-authorized | P6 |
| R13 | Pre-existing stale-sentinel `ValueError` (B8) | high | unknown | M29 pin; fix in-lane only if it trips | P4 |
| R14 | Family over-matches, burning one provider call per unhealable body | low | medium | R3 excludes args/schema bodies; heal-once bounds it; SW2 disables | P3 |
| R15 | Harvest WARN leaks args or secrets | medium | medium | ≤300 chars, no args, redaction, sha256 prefix; M28 | P3 |
| R16 | The W5 belt's `ValueError` escapes unclassified at the three invoke sites outside the classified wrapper (`graph.py:11167`, `:11579`, `:11622`) | low | low (unreachable by design — W5 removed the only known emptying path) | Accepted by design (G3): the belt is a loud tripwire, not a recovery path — a new emptying path fails loudly instead of shipping `invoke([])` to the provider | P2/P4 |

---

## 5. UNVERIFIED ledger

U1–U8 from `semantics-decision.md`; U9–U22 plan-anchored.

| ID | Statement | Status | Closure | Owner |
|---|---|---|---|---|
| U1 | Gateway acceptance of a synthetic non-empty id | **CLOSED-or-STOPPING at P0** | the canary | P0 |
| U2 | Exact provider literals for the family | **NOT OBTAINED** (zero hits across six log files, Dec 15–16) | harvest WARN + the verified-live transition | P0, P3 |
| U3 | Live incident shape A vs B | OPEN | live transcript when available | P0 |
| U4 | Streaming aggregation path; live `OPENAI_STREAMING` value | OPEN (indirect proof: the bare-`APIError` log line) | confirm the live config | P2 |
| U5 | `add_messages` replace-preserves-position | OPEN → pinned | F22 | P4 |
| U6 | ToolNode zero-call behaviour | RECORDED (moot under (c)) | — | — |
| U7 | `""`⇄`""` pairing | MOOT | — | — |
| U8 | `additional_kwargs` wire-inertness for the forensic marker | OPEN / optional | wire-capture pin if the marker ships | P1 |
| **U9** | **TWO** heal sites have **no** persistence hop: I5 `:3919-3928` and the post-compaction pre-heal `:11243-11256` (both log-only). `:10789` does **not** reach the CLE path — it is in the try body, `:11243` is in the `except ContextLengthExceededError` handler (`:10930`), and the handler rebuilds from `aget_state` (`:10945-10946`, `:11151-11152`) | OPEN (verified at HEAD) | T2.15's persisted-exactly-once assertion | P2 |
| U10 | The signature pins are NOT in `tests/unit/test_llm_error_classifier.py`; they live in `test_full_history_heal.py::TestToolPairingInvalidSignature` (`:1090`) | OPEN → corrected in this plan | the corrected test ids | P3 |
| U11 | `removed_duplicate_indices` has no producer | OPEN (and stays that way — H3 dropped) | the deferred follow-up | — |
| U12 | `tests/test_api.py:227` asserts the version literal | OPEN → handled by D32 | the five-file bump | P6 |
| U13 | `_convert_message_to_dict` is private | OPEN | the test asserts availability and fails loud | P4 |
| U14 | The family strings remain brief/architect-sourced | OPEN | the PROVISIONAL label + harvest | P3 |
| U15 | The gateway's validation order (pairing vs id-format) | OPEN | not determinable from a four-body corpus | — |
| U16 | Whether the fleet's live `OPENAI_STREAMING` is true | OPEN | `.env` not read (constraint); the log line is indirect proof | — |
| U17 | Live occurrence of the B8 `ValueError` | OPEN | M29 pin | P4 |
| U18 | Runtime reducer behaviour for in-place-mutated messages (A-M11) | OPEN | F22 round-trip pin (never assumed) | P4 |
| U19 | Whether a persisted partner-synth can precede a real TM in one block (H3's premise) | OPEN — **unproven**, which is part of why H3 is out | the deferred follow-up's evidence (i) | — |
| U20 | Whether the surgery's hoisted messages carry fresh ids (arm (a)'s filter predicate) | OPEN | the arm (a) test | P2 |
| U21 | Whether the CLE seam write can drop a heal-removed id from the summarised span (B8 variant) | OPEN | M29 | P4 |
| U22 | The checkpoint-blob id-padding routine named in the brief | **NOT FOUND** in this worktree | — | — |

---

## 6. Mutation rows ↔ architecture amendments (disambiguation map)

The mutation matrix uses `M1..M45` (with letter-suffixed variants such as `M1b`, `M3B`, `M10B`, `M12A`, `M16b`); the architecture review's amendment items are `A-M1..A-M11`. They are **different sequences** and previously collided.

| Amendment item | Meaning | Folded as | Mutation row(s) |
|---|---|---|---|
| A-M1 | Gate H2/H3/T2.3/T2.4 | H2/T2.3/T2.4 gated under SW1; H3 dropped | M6, M5, M4B, M14 |
| A-M2 | Provider-shaped id + forensic marker | D3 amended | M3, M19 |
| A-M3 | Extend arm (c)'s guard | F13c | M24 |
| A-M4 | Arm (a) placement + message-id filter | F13a | M25 |
| A-M5 | uuid4 confined to the falsy branch (folded into **T1.4** — the standalone task T1.4b is DELETED in v3; the uuid4 must persist via `rewritten_messages`) | T1.4 | M20 |
| A-M6 | Collision loop excludes own-derived ids | T1.4c | M3B |
| A-M7 | Watchover send | document-and-defer | — |
| A-M8 | Classifier package (family, spelling, R4, args exclusion, harvest, U2 record, separate switch) | F14/F28/F29/F30 | M10, M10B, M11, M26, M27, M28 |
| A-M9 | Third stub text | follow-up | — |
| A-M10 | Citation drift (`:677`→`:696`; 6 hops) | all phase files | — |
| A-M11 | F9–F13 redundancy | hypothesis | M12A/M12B/M17/M12D + the F22 pin |

---

## 7. Ledger hygiene

- Every §1 row mirrors a phase-file decision row character-identically in its Decision and Rationale text; the `Phase` column proves each has a home.
- Every §4 row mirrors `plan-overview.md` §7.
- Every §5 row mirrors `plan-overview.md` §10.
- **Zero hits is an orphan**: a decision, risk, unverified item, test id or pin id appearing here with no body counterpart (or vice versa) is a defect repaired in the LEDGER (the body wins).
- Statuses close ONLY on pasteable evidence (a command + its output), never on a status word.

---

## 8. Leader-approved implementation amendments (2026-12-17) — A1 / A2 (approver iteration 003 blocking items B7/B8)

These two amendments OVERRIDE the plan text where they conflict; the affected phase rows carry matching text
(`phase2-plan.md` T2.10/AC2.10/§5 M46; `phase3-plan.md` T3.2/T3.5/AC3.5; `plan-overview.md` §5.2 module graph + §6 F13a/F28+F29;
`test-plan.md` §2 M46 + §3).

### A1 — arm-(a) surgery filter SPLITS the predicate by list (D46)

- **Re-id'd AIMessage list**: keep only entries whose message `.id` is in the surviving-message-id set derived from
  `_repair_channel` (`graph.py:11741-11754`) — a set of `m.id` over ALL surviving message types in `_repair_channel`, so a
  surgery-removed AIMessage is not resurrected and a surviving one is upserted.
- **Sibling (i)-branch `ToolMessage` list**: keep only entries whose `tool_call_id` is in `_channel_ai_tc_ids` (already
  computed at HEAD as the declared `tool_call` ids of the surviving AIMessages). A ToolMessage's own `.id` is a different
  id space — filtering the TM list by message `.id` drops every (i)-branch TM when arm (a) runs, making D44's hop dead on
  the surgery path.
- **AC2.10 speaks of both lists.** **New mutation row M46** (`test-plan.md` §2, `phase2-plan.md` §5): mutate the TM
  predicate (filter the (i)-branch TM list by message `.id` against the AIMessage message-id set — the pre-amendment single
  predicate) ⇒ RED "the (i)-branch TM is dropped on the surgery path".

### A2 — SW2 read path explicit; module-import graph corrected (D47)

- `daemon/config.py:44-47` imports `daemon.llm_error_classifier` at module level ("no import cycle: llm_error_classifier
  only imports .response_validation / httpx / openai / langchain_core"). A module-level `from .config import ...` inside the
  classifier closes the loop — both import orders fail and the daemon would not boot.
- **Access path (one of two, stated in code):** (i) a **function-local import inside the F28 block**
  (`from .config import get_tool_pairing_signature_family_enabled`) — the getter is cached at boot by `load_config`; or
  (ii) a **push-install** `configure_tool_pairing_signature_family(enabled)` called from `load_config` beside
  `configure_transient_channel_patterns` (`config.py:11596`/`:11611`). Whichever is chosen: the getter stays the single
  access path for `tool_pairing_history.py`; the classifier never imports `config` at module level.
- **Added test (P3):** import `daemon.llm_error_classifier` then `daemon.config`, and the reverse order (two subprocesses)
  — both must exit 0 so an import-cycle regression goes RED. Home:
  `tests/unit/tool_pairing_history/test_pairing_classifier_signatures.py` as
  `test_classifier_config_import_cycle_free_both_orders`.
- §5.2's "No cycle" sentence is CORRECTED: the module-import graph is config → classifier (one way); the data-flow
  claim (classifier never imports the graph) stands.

---

## 9. Runner additions — arm-(a) TM predicate (A1)

| Row | Guard | File | Mutation | Test id | RED reason | Home |
|---|---|---|---|---|---|---|
| M46 | Arm (a) (i)-branch TM predicate | `daemon/graph.py` arm (a) region (`:11741-11754` / `:11766-11774`) | Filter the (i)-branch TM list by message `.id` against the surviving-AIMessage message-id set (the pre-amendment single predicate) | `test_arm_a_tm_list_filtered_by_tool_call_id` | The (i)-branch TM is dropped whenever arm (a) runs (1 declared / 2 answered on the surgery path) | P2 |

---

## 10b. Implementation clarification recorded during P2 — F31's SW1 wrap (D49)

**D49 (P2, 2026-12-17).** The F31 gate at `graph.py:11813` is spelled
`isinstance(response, AIMessage) and (getattr(response, "tool_calls", None) or (SW1 and getattr(response, "invalid_tool_calls", None)))`
— i.e. **SW1 wraps the RELAXED TERM, not the whole gate expression.** Rationale: the gate also guards the pre-existing
duplicate re-id (`dedupe_incoming_tool_call_ids`); a literal whole-expression wrap would make the gate False under SW1=0 and
**disable that pre-existing behaviour**, violating the binding invariant "SW1 OFF restores today's behaviour exactly" (SC8) and
the approver's own note that "'gate expression is literally today's FULL line' is unachievable as source text — the behavioural
reading holds". With SW1=0 the expression reduces to today's full line for every input (pinned by
`test_commit_gate_off_keeps_today_gate` + `test_sw1_off_falsy_passthrough_and_duplicate_guard_live`).

## 10. Leader-approved implementation amendment A3 (2026-12-17, after the P0 canary) — the leading user turn (D48)

Ruled by the leader after the P0 canary returned INCONCLUSIVE ×3 (`upstream_error_code 1214`, structural), with the
diagnostic probe returning HTTP 200 on the identical synthetic pair when a user turn precedes.

- **The canary request MUST carry a minimal leading user turn** — `{"role":"user","content":"<short>"}` — before the
  assistant `tool_call` message and the matching `tool` message (the real wire shape; the user-less assistant+tool list is
  provider-illegal).
- **U1 = ACCEPTED on the diagnostic** (`preflight-evidence.md` T0.0): the 3 original attempts stay recorded as
  INCONCLUSIVE (structural, 1214). One further canary run is made under the amended spec for a clean ACCEPTED record
  (HTTP status + finish_reason + time).
- **Verdict taxonomy UNCHANGED**: ACCEPTED = 2xx; REFUSED = 400 pairing-family body ⇒ STOP; INCONCLUSIVE = anything else
  (the 1214 structural class included) ⇒ retry, max 3, then STOP/BLOCKED.
- Mirrored in `phase0-plan.md` T0.0 + AC0.0, `test-plan.md` §4.7, `gate-and-release.md` §4.7.

---

## 11. Leader ruling D50 — the post-assembly no-duplicate-ids invariant is SWITCH-INDEPENDENT

Ruled 2026-12-17 on the code-review council's **B-IMPL-1** (REJECTED tip `9b33306b4`).

- **The invariant**: after assembly, the outgoing list carries **no duplicate message ids after the sentinel** (keep first).
  It is enforced under **both** switch states — it is a correctness bug fix, not a gated feature.
- **Arms (a)/(b) mechanics**: SUBSTITUTE each re-id'd entry into the prefix by `.id` (position-preserving — a no-op in
  production, where it is the same object) and APPEND only entries ABSENT from the prefix. AIMessage riders absent from the
  prefix are **dropped**, not resurrected (M25's intent). TMs absent from the prefix (the M46 surgery-removed shape) are
  still appended, gated by the re-add predicate, which reads **BOTH** `tool_calls` and `invalid_tool_calls`.
- **Switch-independence — the OFF-state (SW1=0, SW2=0) observable diff list vs base, COMPLETE (v2, Y2 fold — five items + N4,
  each labelled bug-fix or diagnostic, none of them gated)**:
  - **Payload (2)** — (1) arm-(b) pairing-stub duplicate collapsed (**bug fix**, disclosed) ; (2) arm-(a) `_kept_pairing` now keeps an
    `invalid_tool_calls`-sourced stub because `_channel_ai_tc_ids` reads BOTH fields (`graph.py:12097`) (**benign bug fix**, previously
    undisclosed).
  - **Log (2)** — (3) the ungated F29 harvest WARN (**diagnostic**, disclosed) ; (4) the harvest's redaction body
    (`llm_error_classifier.py:643`) (**diagnostic**, previously undisclosed).
  - **Boot (1)** — (5) the boot INFO line prints the **resolved bool** (`config.py:11754-11759`) instead of the raw env string
    (**diagnostic**, previously undisclosed).
  - **N4 (listed separately)** — the classifier's SW2 read is **fail-loud on a MALFORMED value**; a booted daemon never reaches it
    (SW2 is boot-resolved in `load_config`), so this only surfaces on a cold-cache programmatic read.
  In T-16, any base-vs-HEAD(SW=0) diff attributable **solely** to one of these five is reported per node as the disclosed exception;
  **any other diff is a regression**.
- **New rows**: M47 (arm (a) exactly one entry per re-id'd id), M48 (arm (b)), M49 (the M46 shape through the real
  reducer), M50 (the N7 arm-(b) stub collapse) — plus the W1/W2/W4/W5 warning rows.
