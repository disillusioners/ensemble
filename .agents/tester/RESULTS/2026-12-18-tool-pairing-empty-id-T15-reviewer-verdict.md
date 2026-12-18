# T-15 Reviewer Verdict — tool-pairing-empty-id @ gate tip `604420fc0`

- **Date:** 2026-12-18 (UTC)
- **Reviewer:** reviewer[v2] (controller). Verification by worker `review-worker-t15-gate-tip` (`fe27678e-776c-4c3c-aaf7-385dc78d8e53`), skill `code-review`. Unabridged worker evidence: `shared_meta_kv` keys `review.t15.remainder.1…9` (`count=9`, END marker present).
- **Branch / worktree:** `feature/tool-pairing-empty-id` · `/home/nea/ensemble-src-wt-tool-pairing-empty-id`
- **Base:** `f7149382f` · **Last code-approved tip:** `f46af608e` · **Gate tip (HEAD, verified):** `604420fc015f86795d1af9ac9c501dbc56d2f18d`
- **Tester gate report (sibling artifact):** `2026-12-18-tool-pairing-empty-id-gate.md` — OVERALL PASS at `604420fc0` (re-gate addendum :98-145). This verdict is the separate reviewer-owned artifact that report points at (its :74 / :142).
- **Checklist source:** `gate-and-release.md` T-15 row (:111) + BLK-1b (:24).

## Verdict: **APPROVED** — 0 blocking · 4 non-blocking notes (§6)

The Tier-2 gate tip is approved for staging. Every T-15 presence/absence item and every v4 guard is confirmed at the tip with `file:line` evidence (§3). The `daemon/` delta since the code-approved tip is docstring-only (§1). The one test-mechanism change is the §5.3 getter-monkeypatch pin and weakens nothing (§2).

## Scope and method

- Delta `f46af608e..604420fc0` = exactly 2 commits: `f8e02205d` (pre-gate housekeeping) and `604420fc0` (gate T-7). Measured numstat: `daemon/graph.py` +1/−1 (the ONLY daemon change); `tests/unit/test_llm_error_classifier.py` +16/−2; `tests/integration/test_tool_pairing_w2_reid_predicate.py` +7/−0; 7 tracked planning files; `research/base-collected-nodes.txt` untracked (−48603).
- Read-only static verification: no pytest, build, daemon boot, DB contact, git writes, or file edits by the worker; repo never copied to /tmp. Experiments: stdlib `ast` docstring-stripped parity on two file pairs; `sha256sum` of two files. Behavioural claims rest on the tester gate report (cited, not reproduced).

## 1. `daemon/` delta — DOCSTRING-ONLY: PASS

- Single hunk, `daemon/graph.py:9568`, inside `_declared_tool_call_ids`: "must be re-addable. The twin derivation at graph.py:11826" → "must be re-addable. The single shared derivation at graph.py:12097".
- AST proof (docstrings stripped, `ast.dump` compared): `graph.py` at `f46af608e` vs `604420fc0` → **identical**. No statement, signature, decorator, import, constant, default, or control-flow change; nothing removed.
- This is the W3 fix from the `f46af608e` review: "11826" now appears nowhere in `daemon/`, `tests/`, `.agents/`. The new anchor resolves: `graph.py:12097` = `_channel_ai_tc_ids = _declared_tool_call_ids(_repair_channel)`, consumed by the pairing-placeholder filter (`:12102`) and the (i)-branch re-add predicate (`:12122`).

## 2. Test deltas — PASS

`tests/unit/test_llm_error_classifier.py` (+16/−2), on the two renamed tests `test_2013_invalid_params_typed_pairing_invalid` and `test_invalid_params_2013_typed_not_usage_limit`:

- **(i) Getter monkeypatch, not an env flip** — `:1211-1216` and `:1656-1661`: `import daemon.config as config_module` + `monkeypatch.setattr(config_module, "get_tool_pairing_signature_family_enabled", lambda: True)`. The classifier reads the switch through a function-local import at call time (`llm_error_classifier.py:662`, `:664`), so the patched attribute is re-read on every call; the cached boot-time global is bypassed, not shadowed. This is test-plan §5.3 mechanism (2); an env flip would not work.
- **(ii) Non-vacuous** — both tests drive the bare `openai.APIError` channel (`_bare_api_error`, `:1041-1043`). On that channel the pairing signature is SW2-gated (`:664`) before `_matches_pairing_invalid` (`:666`), so under ambient SW2=OFF the 2013 body would never be typed `ToolPairingInvalidError`; the pin is what makes the assertion exercise the ON path. The OFF leg stays owned by M27 (`test_tool_pairing_new_signature_e2e.py` monkeypatches the same getter to False/True at `:101`/`:118`).
- **(iii) No assertion weakened** — the −2 lines are exactly the two old `def` signatures; the +16 are two new `def ...(self, monkeypatch)` lines + two 7-line pin blocks. Retained verbatim: `pytest.raises(ToolPairingInvalidError)`, `exc_info.value.original is original`, and in `..._not_usage_limit` also `not isinstance(..., UsageLimitError)` and `not isinstance(..., TransientLLMError)` (`:1222-1225`, `:1667-1672`).
- **(iv) No state leak** — the `monkeypatch` fixture restores `daemon.config.get_tool_pairing_signature_family_enabled` at teardown; the module cache global is never touched.

`tests/integration/test_tool_pairing_w2_reid_predicate.py` (+7/−0): docstring-only (AST-minus-docstrings identical to `f46af608e`) — the N5-requested fixture-specific note at `:862-867` ("parent AI is LAST in the surgery prefix (tail == adjacent) — a placement property of THIS fixture, NOT a general placement invariant"; G1 ledgered).

## 3. T-15 checklist — 16/16 PASS (evidence at `604420fc0`)

| # | Item | Evidence | Verdict |
|---|------|----------|---------|
| 1 | F31 gate admits `invalid_tool_calls` under SW1 (base-era `:11736` re-anchored) | `graph.py:12066-12072` `_w4_gate_admits_response = isinstance(response, AIMessage) and (getattr(response,"tool_calls",None) or (_tool_pairing_reid_switch_on() and getattr(response,"invalid_tool_calls",None)))` | PASS |
| 2 | F28 channel block after usage-limit/transient, before the terminal raise | `llm_error_classifier.py:1243` usage-limit → `:1246` transient → `:1251-1264` F28 pairing block → `:1267` harvest WARN → `:1269` terminal re-raise | PASS |
| 3 | Move-not-mint present (marker-driven, cross-pass) | `tool_pairing_history.py:872-881` case (ii) moves an existing answer; `:603-623` marker read; `:805-807` marker write; `:1209-1215` applied move | PASS |
| 4 | S1 reassigns on the SAME AIMessage (no `model_copy`) | `tool_pairing_history.py:800-801` `msg.tool_calls = rebuilt[...]` / `msg.invalid_tool_calls = rebuilt[...]`; `model_copy` in the S1 range 735-815 → 0 hits (the `:1871` hit is the pre-existing W4 dedupe path, unchanged from base) | PASS |
| 5 | H3 / L2 / L3 absent | `removed_duplicate_indices` has no producer (only the field `:238` + docstring `:183`); no L2/L3 probe leg | PASS |
| 6 | L1b present and ordered after L1 | `tool_pairing_history.py:1582-1588` L1 (AIMessage branch) → `:1616-1621` L1b (ToolMessage branch); docstring `:1500` | PASS |
| 7 | (x) re-id AND (y) drop both implemented | `:921-931` (x) re-id + move to the adjacent block; `:934-937` (y) drop → `plan.dropped` + `report.dropped_stray_ids` | PASS |
| 8 | (y) recorded in `dropped_stray_ids`, NEVER in `removed_message_ids` | producer `:937` → `report.dropped_stray_ids` (`:248`); the removal-id builder `:1441-1453` skips the dropped objects (`:1448-1453`) so `removed_message_ids` (`:1464`) never receives them. Consumers of `dropped_stray_ids`: `:1471`, `:1481` (log only). Consumers of `removed_message_ids`: `graph.py:3937,3942,11069,11072,11126,11129,11143,11553,11559,11603,11606` — none reads dropped ids | PASS |
| 9 | D3 marker records the FINAL minted ids | `tool_pairing_history.py:805-807` `_write_reid_marker_ids(msg, list(dict.fromkeys(list(prior_marker_ids)+minted)))` — written AFTER the salt collision loop (`:775-791`); W4 fresh path `:1916-1918` likewise | PASS |
| 10 | M41–M44 have rows | `research/mutation-matrix.md:77-80` | PASS |
| 11 | M47–M58 present | `research/mutation-matrix.md:83-94` | PASS |
| 12 | Matrix is the single anchor owner | declared at `test-plan.md:160` + `gate-and-release.md:3`; §2 rows M46–M58 de-duplicated (`test-plan.md:214-225`, anchors live in the matrix). 11 older §2 rows still carry `file:line` cells with base-era anchors (M1, M23, M24, M25, M12D, M13, M10, M30, M31, M36, M37) — pre-existing at `f46af608e`, see note 1 | PASS (note 1) |
| 13 | SC8 / D50 §11 / T-16 name the five SW=0 diffs + N4 identically, tip anchors | `plan-overview.md:294`, `decisions.md:346-356`, `gate-and-release.md:111` — all three name payload (1)(2) / log (3)(4) / boot (5) + N4 and cite `graph.py:12097`, `llm_error_classifier.py:643`, `config.py:11754-11759`; every cited line opens on its subject | PASS |
| 14 | Nine T-16 corpus files untouched | `git diff --numstat` over `f46af608e..604420fc0` AND `f7149382f..604420fc0` → 0/0 on all nine (`test_full_history_heal.py`, `test_w2_wiring.py`, `test_interleave_pin.py`, `test_idempotence.py`, `test_probe_perf.py`, `test_probe_perf_invalid.py`, `test_tool_pairing_original_symptom.py`, `test_tool_pairing_original_symptom_v2.py`, `test_compaction.py`) | PASS |
| 15 | 400 channel byte-unchanged vs base | `ToolPairingInvalidError.SIGNATURES` tuple byte-identical (base `:473-478` vs tip `:475-480`, same four literals); the whole `except openai.BadRequestError` block byte-identical | PASS |
| 16 | D51 consistent with the test change | the pin is plan-consistent (§5.3 mechanism 2; matrix `:8` switch-flip mechanism); `decisions.md` has no D51 row (log ends at D50, `:66`) — the tester's "D51 expected churn" label has no plan-side row, see note 2 | PASS (note 2) |

## 4. Prior housekeeping (`f8e02205d`) — landed

- **W1 re-anchors: PASS.** D50 §11 → `graph.py:12097` (opens on `_channel_ai_tc_ids`), `llm_error_classifier.py:643` (opens on the redaction `.sub`); SC8 `:294` and T-16 `:111` → same three anchors; R16 `decisions.md:197` → `graph.py:11167/11579/11622` (each opens on its `_refuse_empty_messages(...)` belt site). Stale-anchor grep over the planning dir for "12032-12037", "classifier.py:598", ":11104", ":11516", ":11559", ":1664", ":1768", ":991", "11826" → 0 hits.
- **W2 single-owner: PARTIAL** — the M46–M58 de-duplication landed; the 11 older §2 rows keep base-era anchors (pre-existing; note 1).
- **W3 docstring: PASS** (§1).
- **N1: PASS** — SC8 `:294` now reads "Disclosed as the OFF-state diff list is COMPLETE (Y2, v2): payload (1)…(2)…; log (3)…(4)…; boot (5)…; plus N4's fail-loud". Residual: the §8 cross-reference at `plan-overview.md:326` still carries the "TWO stated exceptions" wording (byte-identical to `f46af608e`; note 4).
- **N2: PASS** — matrix `:17` names all 7 differing functions incl. the nested `agent_node` (`graph.py:9869`) and `_run_with_classification` (`llm_error_classifier.py:1170`); both anchors resolve.
- **N3: PASS** — matrix `:9` "62 rows, 61 RED-as-stated, M29 the sole PIN-DID-NOT-TRIP"; table counted: 62 rows, 61 RED, 1 non-RED (M29, `:65`).
- **N4: PASS** — matrix `:28-29` records the M50 (`assert 2 == 1`) and M56 (stray ships) re-runs with restore shas; independently re-computed at the tip: `daemon/graph.py` `8dd2f79a…3515d93cd` MATCH, `daemon/tool_pairing_history.py` `7fe80caa…92f96fb76` MATCH.

## 5. Gate-tip commit (`604420fc0`)

- **Matrix top block:** one line (`:9`) → "Summary counts (CURRENT, 2026-12-18): 62 rows, 61 RED-as-stated, M29 the sole PIN-DID-NOT-TRIP". Consistent with the gate report (T-10 25/25 RED-as-stated; restore shas match the tip). No matrix row cites `test_llm_error_classifier.py` line numbers. The only planning-dir citation of that file's lines is `research/langchain-semantics.md:363` (`:1208`, `:1644`): `:1208` still correct; `:1644` now points at the preceding test's blank line (1-line cosmetic drift, node id unchanged; note 4).
- **`base-collected-nodes.txt` untracking: PASS** — not in the index; working-tree copy gone; `base-digest-meta.md:10` / `:35` point at the surviving copy `.ephemeral/tester/RESULTS/evidence/tool-pairing-empty-id/base-leg/nodes.txt` (48,603 lines, verified) and give the re-collect command, so T-8 classification stays reproducible.
- **`.agents/tester/PACKS.md` (modified, uncommitted): PASS** — the diff is the lane's registration block only (+18/−0): three pack rows (`tool_pairing_lane_unit_test` 84 nodes, `tool_pairing_lane_integration_test` 23 nodes, `llm_error_classifier_unit_test` 125 nodes), one group-timing row, the fence/contract prose and the OFF-legs note ("125 passed at SW=1 and 125 passed at SW=0"); NEWEST-FIRST; no other content touched.

## 6. Non-blocking notes and reviewer rulings (docs/evidence-commit housekeeping — none touches code)

1. **11 older matrix / test-plan §2 rows carry base-era anchors** (matrix `:33` M1, `:48` M13, `:59` M23, `:72` M36, `:73` M37 and the matching §2 cells). Pre-existing at `f46af608e`; outside the W1 scope already ruled; not in the T-10 re-run set, so the gate's mutation evidence is unaffected. **Ruling:** accept for the gate; re-anchor in the giter's evidence commit so "single anchor owner" is literally true.
2. **D51 has no `decisions.md` row.** **Ruling:** add one (the two renames + the §5.3 getter-monkeypatch pin) in the evidence commit — a decision id cited by the gate report must exist in the log.
3. **`.agents/tester/PACKS.md` is modified-but-uncommitted**, as are the gate report, the packs-block and LESSONS files, and this verdict. **Ruling:** the giter commits them together as the evidence commit (T-2 is a deliverable; a stage cut from a clean tree would drop the registration). This verdict file is intentionally NOT committed by the reviewer.
4. **Cosmetic anchors:** `research/langchain-semantics.md:363` `:1644` (1-line drift) and the `plan-overview.md:326` "TWO stated exceptions" cross-reference wording — fold into the same docs pass.

**Pre-stage condition:** the staged code tree (`daemon/`, `tests/`) must remain byte-identical to `604420fc0`. Any code change after this verdict re-runs the Tier-2 gate and this checklist.

## 7. Not verified / unverified-by-execution

- No pytest, build, daemon boot, or DB contact by the reviewer side. Behavioural claims rest on the tester gate report (overall PASS at `604420fc0`; T-7 net-new = 0 after adjudication; classifier 125/125 at SW=1 and SW=0; 184-file planning-reader population NEW = empty) — cited, not reproduced.
- UNVERIFIED-BY-EXECUTION (not run): `tests/unit/test_llm_error_classifier.py` with `ENSEMBLE_TOOL_PAIRING_SIGNATURE_FAMILY=0` and `=1` (expect 125/125 both ways); the same file with the pin removed (re-derives the ambient-RED claim); the lane suite.
- The 11 old-row anchors were flagged, not re-anchored (read-only). All `file:line` above are the worker's reads at `604420fc0`; the controller aggregated and did not re-read source.

## 8. Session trail

- Plan review (v6): REJECTED on B7 scope-vs-claim → plan v7 + D46–D49.
- Implementation review @ `9b33306b4` (council `2ff91fd0-b774-4bab-9bfe-f369edbfcac6`): REJECTED on B-IMPL-1 (sentinel-first arms persisted each re-id'd rider twice) + W1–W6 + N1–N9 → D50.
- Fix re-review @ `685e70e5b` (council `aca88d93-1767-4d75-912c-f3ec9c4da2f6`): APPROVE WITH NOTES — B-IMPL-1 closed; Y1–Y5 + G-folds.
- Fold + hygiene pass @ `f46af608e` (worker `bae4f18b-46f8-44b9-84fe-8fc8a6776bb2`): APPROVE WITH NOTES — code approved; housekeeping list.
- T-15 @ `604420fc0` (worker `fe27678e-776c-4c3c-aaf7-385dc78d8e53`): **APPROVED** (this artifact).

— END OF T-15 REVIEWER VERDICT
