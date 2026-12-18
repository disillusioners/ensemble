# Phase 4 — Tests (fails-at-base, full mutation matrix, harness, round-trip pins, B8 pin) — **v6 (REVISED IN PLACE)**

**Status:** **v6 (in place) — the four D50 rows M47–M50 are added and EXECUTED (commit `17d3f1fba`, leader ruling 2026-12-17, council B-IMPL-1): the matrix is re-counted at 53 live rows (3 dropped, 27 added since v2, 4 added at v6 — the "43" figure under-counted; `test-plan.md` §2 carries 53 `^\| M[0-9]` rows at v6 — 54 row ids in the matrix file counting the `M1b`/`M3B`/`M4B`/`M10B`/`M16b` suffixed ids). The B8 pin's vehicle is the NEW `test_tool_pairing_reid_persistence.py` (B5) and M35's creating task is T4.4 (B3) — both already correct in this file. The v6 change adds M47/M48/M49/M50 only: their test bodies live in P2's `test_tool_pairing_w2_reid_predicate.py` (no new file), their matrix EXECUTION rows and the guard-sweep entries are recorded in `research/mutation-matrix.md`, and their home rows are in `test-plan.md` §2/§3 + `phase2-plan.md` §5.**

## Changelog v6

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **B6** — T4.1/AC4.1 now carry the three-shape list verbatim from `test-plan.md` §1.1: (1) empty id in `tool_calls` only, (2) Shape A (invalid-only), (3) Shape B (id in both fields); the fails-at-base RED is recorded per shape; T4.2 covers all three | T4.1 · AC4.1 · T4.2 | **B6** |
| 2 | **Hygiene** — AC4.4 now lists M35 among the rows T4.4 exercises (M12D, M13, M29, M35) | AC4.4 | one-liner |
| 3 | **Anchor: boot INFO** — `:11560-11585` → `:11579-11585` | T0.11 not present here (none) | anchor |

## Changelog v5

**Regenerated from the verified body state (grep-proof protocol) — every row is carried by a body line in this file.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **Count corrected** — "43 live rows" → **49 live rows** in the status line, the retained v3 changelog row, and T4.6 (the v3 figure was a miscount; the approver counted 49 and `test-plan.md` §2 carries 49 rows at v5) | the status line · Changelog v3 row 2 · T4.6 | W3 note N3 |
| 2 | **M18 creating-task naming (V1 join)** — T4.1/T4.2 now name **M18** and its three §1 ids explicitly (the ids were in `test-plan.md` §1 and §5 but no task text named them) | T4.1 · T4.2 | V1 (B4's principle) |

## Changelog v4

**Regenerated from the verified body state (grep-proof protocol of v3) — every row is carried by a body line in this file or in the file it names.**

| # | Change | Body anchor (grep-verified) | Closes |
|---|---|---|---|
| 1 | **BLK-2 (option i)** — the P1 unit class and the P4 harness tests land in **NEW files** (`tests/unit/tool_pairing_history/test_reid_empty_id.py`, `tests/integration/test_tool_pairing_reid_persistence.py`), NOT as extensions of `test_full_history_heal.py` / `test_tool_pairing_original_symptom.py` — so both existing files stay **byte-identical** and can join the T-16 pre-existing corpus | §Owns (files) · T4.4 · §5 tests owned · the exit-evidence greps | BLK-2 |
| 2 | **M35's home** is the NEW integration file (the (i)-branch TM hop is graph-level, not unit-level) | §5 tests owned | BLK-2 |

## Changelog v3

**Regenerated from the verified body state — every row is carried by a body line in this file.**

| # | Change | Body anchor | Closes |
|---|---|---|---|
| 1 | **F10** — the guard sweep now enumerates every **new** guard the v3 folds introduce: L1 both-fields, the pre-step-before-Phase-1 ordering, move-not-mint across dispatches, F4 field preservation, the (i)-branch TM hop, arm (b) threading, the W4 same-field write-back, the four-pinned-literal byte identity, the F28 ordering/precedence, the F28 extraction ladder, and "no two TMs for one id after a move" — a guard with no row is still a PLAN DEFECT | T4.7 (the sweep list) | F10 |
| 2 | **F10 (minor)** — the matrix counts are corrected: **49 live rows, 3 dropped** (the v2 "26 live rows / eight added" figures were wrong, and the interim "43" figure was also a miscount — corrected to 49 in v5) and the v2 history row now says **eleven** added plus the v3 rows M30–M40 | the v2 changelog row 1 · T4.6 · the status line | F10 |
| 3 | **F11 / F12 / F1 / F2 / B7** — the rows M37 (same-field write-back), M38 (L1 both fields), M40 (no two TMs for one id), M39 (the extraction ladder), M34 (move-not-mint across dispatches) and M35 (the (i)-branch TM hop) execute here as part of the **full matrix** | T4.6 (the full matrix execution) | F10, F11, F12, F1, F2, B7 |

## Changelog v2 (retained for history)

| # | Change | Why | Closes |
|---|---|---|---|
| 1 | **Three mutations dropped** (M7/L2, M8/L3, M9/H3) and **eleven added** (M19 same-object identity, M20 uuid4 confinement, M21 move-not-mint, M22 W4 early return, M23 commit gate, M24 arm (c) guard, M25 arm (a) placement/filter, M26 channel, M27 SW2, M28 harvest, M29 B8 pin) — **plus the v3 rows M30–M40** (F28 ordering/precedence, arm (b) threading, F4 field preservation, pre-step-before-Phase-1 ordering, move-not-mint across dispatches, the (i)-branch TM hop, four-pinned-literal byte identity, W4 same-field write-back, L1 both-fields, the F28 extraction ladder, no-two-TMs-for-one-id) | Every remaining guard has a row; the dropped rows have no guard left to mutate | D-A, B1, B4, B5, B7, B2, A-M3, A-M4 |
| 2 | **Wire assertion strengthened** to "exactly one result per declared id" | B7 is a correctness requirement now | **B7** |
| 3 | **M29 — the B8 pin** added to the integration harness | D-E: pin it; fix in-lane only if it trips | **B8** |
| 4 | **§2.3 the PROVISIONAL → verified-live transition** defined | U2/U14 must be closable by a defined mechanism, not by hope | **A-M8** |
| 5 | M10's test home corrected | `tests/unit/test_llm_error_classifier.py` has zero `ToolPairingInvalidError` refs | A-M10 |

**Objective:** prove the change the only way a fleet-critical core-seam change can be proven — RED at base for the exact reason, every guard able to fail, persistence and choke-point claims proven at the graph level, and the two load-bearing library facts (U5, R5) pinned against the INSTALLED versions.

**Depends on:** Phases 1, 2, 3
**Owns (files):** `tests/unit/tool_pairing_history/test_reid_fails_at_base.py` (NEW); `tests/unit/tool_pairing_history/test_reid_persistence_roundtrip.py` (NEW); `tests/integration/test_tool_pairing_reid_persistence.py` (NEW — replaces the former extension of `test_tool_pairing_original_symptom.py`, which stays byte-identical for the T-16 corpus). **Owns the EXECUTION of the whole mutation matrix.**

---

## 2. Decisions (this phase's slice)

| ID | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| D22 | The fails-at-base proof runs in a THROWAWAY DETACHED worktree at the base commit with the same file copied in | The canonical mutation/gate shape — never the shared dirty checkout | Stashing/reverting the lane tree |
| D23 | The mutation matrix runs in a THROWAWAY DETACHED worktree at the lane tip | The lane tree can never be left mutated | Mutating the lane tree (only with a byte-identical restore + sha proof) |
| D24 | The outgoing payload is captured at the choke point AND re-checked on the wire; the wire assertion also proves **one result per declared id** | Asserting only the helper-level list proves nothing about what the gateway sees, and arity is the B7 correctness property | Helper-level assertions only |
| D25 | A missing `_convert_message_to_dict` symbol FAILS the test (U13) | A silently-skipped wire assertion is a vacuous gate | `importorskip` |
| D45 | The B8 pin asserts the C2 return path under the lane's hops and **does not** fix the pre-existing code unless it trips | The lane must neither absorb an unrelated defect nor ride over one | Pre-emptive in-lane pre-filtering |


---

## 3. Tasks

| ID | Task | Exact change / action | Touchpoints | Depends on | Risks | AC |
|---|---|---|---|---|---|---|
| T4.1 | Write the fails-at-base test | NEW `test_reid_fails_at_base.py`, class `TestReidFailsAtBase` (**M18** — the §1 ids: `test_outgoing_payload_has_no_empty_tool_call_ids` and `test_exactly_one_result_per_declared_id` land here): a history with one `id=""` tool_call plus one valid `id="call_abc"`, in **all THREE shapes (v6, B6 — verbatim from `test-plan.md` §1.1)**: (1) **"empty id in `tool_calls` only"** (langchain-openai `_convert_dict_to_message`, `base.py:195-202`, for a well-formed-args empty-id call — the shape that motivates the W4 same-field write-back M37), (2) **Shape A (invalid-only)**, (3) **Shape B (id in both fields)**; run through `_ensure_full_history_pairing`; assert (a) every declared id non-empty, (b) exactly one `ToolMessage` per declared id in the adjacent block, (c) **exactly one result per declared id anywhere in the payload** (B7); the fails-at-base RED is recorded **per shape** | NEW | P1, P2 | R9 | AC4.1 |
| T4.2 | Add the wire-shape assertion | Convert each healed message with `langchain_openai.chat_models.base._convert_message_to_dict`; assert zero empty ids in the declared `tool_calls` array, zero empty `tool_call_id`s on `tool` messages, and **exactly one `tool` message per declared id** on the wire (**M18's** `test_wire_shape_has_no_empty_tool_call_ids`). The wire-shape assertion covers **all three shapes above** (v6, B6). Assert the symbol's availability and FAIL LOUD if absent | same file | T4.1 | — | AC4.2 |
| T4.3 | RED-at-base proof | Copy the file into a DETACHED worktree at base `f7149382f`; it MUST be RED for "an empty declared id reached the outgoing payload" — not an import/collection/missing-symbol error. Record command, node id, failure text. Then GREEN in the lane tree | base worktree + lane | T4.1 | — | AC4.3 |
| T4.4 | Graph-level harness tests | NEW `tests/integration/test_tool_pairing_reid_persistence.py` (NOT an extension of `test_tool_pairing_original_symptom.py` — that file stays byte-identical so it can join the T-16 corpus; reuse its harness pattern at `:11-16`): **M12D** `test_w1_persists_reid_via_c2_upsert`; **M13** `test_preterminal_site_receives_sanitized_payload` (I5 `:3919`→`:3930`, zero falsy ids); **M29** `test_cle_compaction_c2_return_has_no_absent_id_valueerror` (B8: CLE → compaction → C2 with the lane's hops; assert no `ValueError` and that the promised persistence still happened); **M35** `test_reid_branch_tool_message_persists_via_c2_upsert`. Existing tests — including the non-transient pin at `:574-577` in the untouched file — stay GREEN | NEW | P1, P2 | R13 | AC4.4 |
| T4.5 | Round-trip pins | NEW `test_reid_persistence_roundtrip.py`: **U5** `add_messages` REPLACE-preserves-position against the INSTALLED langgraph; **R5** message `.id` preserved across a checkpoint round-trip so the synthetic id is stable. These also settle A-M11's redundancy **hypothesis** empirically (if the hops are redundant, the pin will show it; the hops are NOT removed on hypothesis) | NEW | P1 | R5 | AC4.5 |
| T4.6 | Execute the FULL matrix | Every row of `test-plan.md` §2 (**53 live rows**, v6 re-count — 49 at v5 + the four D50 rows M47–M50) in the canon shape: mutate → scrubbed pytest → RED for the EXACT stated reason → restore byte-identically (sha256 printed + compared; ABORT on mismatch). Record per row: guard, file:line, revert, command, node id, RED reason, before/after sha | throwaway worktree | T4.1-T4.5 | — | AC4.6 |
| T4.7 | Guard sweep | Enumerate every changed guard and confirm each has a row. The list to sweep: L1 probe (**both fields**) · companion helper · S1 pre-step (**before the Phase-1 walk**) · synthetic mint · collision loop · pair-or-stub · **move-not-mint** · **move-not-mint across dispatches** · **same-object reassignment** · **uuid4 confinement** · **F4 field preservation** · **no two TMs for one id after a move** · H2 dedupe · `rewritten_messages` field (via its consumers) · **(i)-branch TM hop** · the three accumulator arms · the three assembly arms · **arm (c) guard** · **arm (b) threading** · **arm (a) placement/filter** · W2 predicate · W4 falsy branch · **W4 same-field write-back** · **W4 early return** · W4 kept-id hole · W4 invalid sweep · **the `:11736` commit gate** · SW1 · `_tc_id_from_entry` contract · pinned literals · **four pinned literals byte identity** · **normalized family** · **the channel hunk** · **F28 ordering / precedence** · **F28 extraction ladder** · **SW2** · **the harvest WARN** · the wire-shape invariant. A guard with no row is a PLAN DEFECT and is reported before the gate | (sweep note) | T4.6 | — | AC4.7 |
| T4.8 | Run the lane's scoped suites | `tests/unit/tool_pairing_history/`, `tests/unit/tool_pairing_history_gate/`, `tests/unit/graph/test_injection_tool_pairing.py`, `tests/unit/test_compaction.py`, `tests/unit/test_llm_error_classifier.py`, `tests/integration/test_tool_pairing_original_symptom.py`, `..._v2.py`, `..._new_signature_e2e.py`, `..._w2_reid_predicate.py` — all GREEN | lane tree | T4.1-T4.6 | — | AC4.8 |
| T4.9 | Record the PROVISIONAL ledger | For each of R1–R4, record OBSERVED/PROVISIONAL per §2.3 | (evidence note) | T4.1 | R14 | AC4.9 |

---

## 2.3 PROVISIONAL → verified-live transition (binding definition)

A family rule moves from **PROVISIONAL** to **verified-live** only when **all three** hold:
1. a **verbatim** provider body is captured from a live log with `file:line` + timestamp (no paraphrase, no reconstruction from the code);
2. the replay test runs on the **observed exception class** (bare `openai.APIError` with `body={"error":{…}}` — or `BadRequestError` if that is what was observed) and raises `ToolPairingInvalidError` with the expected signature;
3. the **second-failure reraise** is asserted (bounded retry, loud terminal).

Until then the rule ships with the PROVISIONAL label, the harvest WARN live, and SW2 available. At stage time with no capture: ship PROVISIONAL, do **not** gate the canary on it (the canary is what produces the body).

---

## 4. Acceptance criteria

| ID | Criterion |
|---|---|
| AC4.1 | The fails-at-base test asserts non-emptiness, adjacent-block arity, and payload-wide "exactly one result per declared id", in **all three shapes (v6, B6)**: (1) empty id in `tool_calls` only, (2) Shape A (invalid-only), (3) Shape B (id in both fields) |
| AC4.2 | The wire-shape assertion finds zero empty ids **and** exactly one `tool` message per declared id; a missing private symbol fails the test |
| AC4.3 | RED at base for the stated reason (recorded with command + node id + text) and GREEN at the tip |
| AC4.4 | M12D, M13, M29, **M35** are green and non-vacuous; the existing tests (incl. `:574-577`) stay GREEN; the B8 pin's outcome is recorded as "passes ⇒ separate pre-existing defect" or "trips ⇒ fixed in-lane" |
| AC4.5 | The U5 and R5 pins are green against the installed langgraph and fail loud if the installed behaviour differs |
| AC4.6 | Every live row was executed, produced RED for its exact reason, and restored byte-identically (before == after sha) |
| AC4.7 | The guard sweep enumerated every listed guard and found no orphan; any gap was reported as a plan defect before the gate |
| AC4.8 | All scoped suites GREEN |
| AC4.9 | Every family rule carries an explicit OBSERVED/PROVISIONAL label per §2.3 |

---

## 5. Tests owned

| File | Test ids | Rows |
|---|---|---|
| `test_reid_fails_at_base.py` (NEW) | `test_outgoing_payload_has_no_empty_tool_call_ids`, `test_wire_shape_has_no_empty_tool_call_ids`, `test_exactly_one_result_per_declared_id` | M18 |
| `test_tool_pairing_reid_persistence.py` (NEW) | `test_w1_persists_reid_via_c2_upsert`, `test_preterminal_site_receives_sanitized_payload`, `test_cle_compaction_c2_return_has_no_absent_id_valueerror`, `test_reid_branch_tool_message_persists_via_c2_upsert` | M12D, M13, **M29**, **M35** |
| `test_reid_persistence_roundtrip.py` (NEW) | `test_add_messages_replace_preserves_position`, `test_message_id_preserved_across_checkpoint_roundtrip` | U5 / R5 pins |
| `test_tool_pairing_w2_reid_predicate.py` (P2's file — the D50 rows ride its existing nodes, no new file) | `test_arm_a_places_reid_list_after_repair_channel_and_filters_by_id`, `test_arm_b_threads_the_reid_and_tm_lists`, `test_arm_a_tm_list_filtered_by_tool_call_id`, `test_arm_b_pairing_stub_duplicate_collapsed` | **M47**, **M48**, **M49**, **M50** (D50 — the matrix EXECUTION of the four new rows lives here; the test bodies are P2's) |

## 6. Risks carried

- **R5**, **R9**, **R13 (B8)**, **R14** (PROVISIONAL labelling), **U13** (private symbol).

## 7. Exit evidence (pasteable)

```
ls tests/unit/tool_pairing_history/test_reid_fails_at_base.py tests/unit/tool_pairing_history/test_reid_persistence_roundtrip.py
grep -n "def test_" tests/unit/tool_pairing_history/test_reid_fails_at_base.py
grep -n "def test_w1_persists_reid_via_c2_upsert\|def test_preterminal_site_receives_sanitized_payload\|def test_cle_compaction_c2_return_has_no_absent_id_valueerror\|def test_reid_branch_tool_message_persists_via_c2_upsert" tests/integration/test_tool_pairing_reid_persistence.py
cd /home/nea/ensemble-src-wt-tool-pairing-empty-id && ENSEMBLE_SELF_ENV=dev timeout 300 ./scripts/run_tests_scrubbed.sh tests/unit/tool_pairing_history/ tests/unit/tool_pairing_history_gate/ tests/unit/graph/test_injection_tool_pairing.py tests/unit/test_compaction.py tests/unit/test_llm_error_classifier.py tests/integration/test_tool_pairing_original_symptom.py tests/integration/test_tool_pairing_original_symptom_v2.py tests/integration/test_tool_pairing_new_signature_e2e.py tests/integration/test_tool_pairing_w2_reid_predicate.py tests/integration/test_tool_pairing_reid_persistence.py -p no:randomly -q
```

The mutation evidence is a table (one row per live row) carrying the sha256 before/after for every mutated file.
