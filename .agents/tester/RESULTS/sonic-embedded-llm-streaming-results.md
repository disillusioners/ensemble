# SONIC TESTER RESULTS — embedded-llm-streaming

Commission: integration test of the PUSHED tip.
BASE `3549ef811` · TIP `06d80bba1519a39a60437583141381ab23426004` (tag `v0.32.78` = `785ad9d18`).
Range `3549ef811..06d80bba1` — 31 files.

**VERDICT: `TEST: FAIL`** — one NET-NEW red inside the declared blast radius:
7 nodes of `tests/unit/test_llm_failover_v2_adversarial.py` are GREEN at BASE
`3549ef811` and RED at TIP `06d80bba1`. Cause: the migration removed the
module-level `import openai` from `daemon/services/skill_search_service.py`
and `daemon/services/skill_evolution_service.py` (both files ARE in the
31-file diff), and the adversarial suite's `_patch_raw_openai` helper
(`tests/unit/test_llm_failover_v2_adversarial.py:206`) reads
`module.openai` off the service module → `AttributeError`.

Causality PROVEN by a restore-mutant: re-adding `import openai` to both
service modules turns 5 of the 7 GREEN (7F → 2F); the remaining 2 assert
the raw-SDK client that the migration deliberately removed (they are
stale expectations, still red).

Registered packs affected: `buffer_response_header_family_unit_test`
(TIP 8F/153P vs BASE 1F/160P) and `llm_failover_v2_adversarial_unit_test`
(TIP 7F/41P).

---

## Leg table

| Leg | Status | Evidence |
|---|---|---|
| **A1** helper suite at TIP | EXECUTED — GREEN | `tests/unit/test_embedded_llm_stream.py` → **24 passed** (claim 24 CONFIRMED) |
| **A2** memoir suites at TIP | EXECUTED — GREEN | 5 memoir suites → **146 passed** (handoff claim "170 incl. helper" = 146 + 24 = 170 CONSISTENT) |
| **A3** skill + migration suites at TIP | EXECUTED — **1 RED** | 13 files → **258 passed / 1 failed / 5 deselected** (claim 258P/1F CONSISTENT). The 1F = `tests/unit/test_llm_failover_v2_resilience.py::TestFallbackComposition::test_skill_search_falls_back_to_degraded_select_when_facade_exhausts` |
| **A3-base** the named 1F at BASE | EXECUTED — RED at BASE too | same file at `3549ef811` → **2 failed / 18 passed** — the SAME node fails at BASE (`TypeError: _fake_bm25() got an unexpected keyword argument 'agent_id'`). PRE-EXISTING. (BASE additionally fails `TestLatencyCaps::test_title_generation_30s_cap_actually_fires`, which PASSES at TIP.) |
| **B1** `memoir_persona_lane_unit_test` | EXECUTED — PASS | 23 passed, rc=0 |
| **B2** `memoir_budget_unit_test` | EXECUTED — PASS | 10 passed, rc=0 |
| **B3** `skill_evolution_unit_test` | EXECUTED — PASS | 23 passed + 3 consecutive acceptance runs, 0 reds |
| **B4** `memoir_knob_unit_test` | EXECUTED — FAIL (pre-existing) | 1 failed / 39 passed — `tests/unit/test_memoir_knob_truth_table.py::test_config_yaml_disables_the_surface_when_the_env_is_absent`. Re-run at BASE: **same 1 red at BASE**. File NOT in the 31-file diff. PRE-EXISTING. |
| **B5** `skill_services_gzip_regression_unit_test` | EXECUTED — FAIL (pre-existing) | 3 failed / 220 passed — `tests/manager/test_skill_service_init.py` ×3. Re-run at BASE: **same 3 reds at BASE**. File NOT in the diff. PRE-EXISTING. |
| **B6** `skill_injection_budget_unit_test` | EXECUTED — FAIL (pre-existing) | 3 failed / 30 passed — `tests/services/test_skill_roster_manifest.py` ×3. Re-run at BASE: **same 3 reds at BASE**. File NOT in the diff. PRE-EXISTING. |
| **B7** `skill_id_verbatim_contract_unit_test` | EXECUTED — FAIL (pre-existing) | `RESULT: FAIL (mutation matrix: 1 leg(s) non-discriminating)` — leg **M-B2e PLANT-FAILED** (`daemon/tools/skill_evolution_tools.py: expected 1 occurrence, found 0`); the other 14 legs RED→GREEN. Re-run at BASE `3549ef811`: **identical** (M-B2e PLANT-FAILED, same 14 legs YES/YES). File NOT in the diff. PRE-EXISTING. |
| **B8** `buffer_response_header_family_unit_test` (WIDENED — not in the commission's pack list) | EXECUTED — **NET-NEW RED** | TIP: **8 failed / 153 passed**. BASE `3549ef811`: **1 failed / 160 passed** (the 1 = the A3 pre-existing node). 7 net-new reds — `tests/unit/test_llm_failover_v2_adversarial.py`: `TestZeroBehaviorChangeAllSitesBackupUnset::test_raw_site_zero_drift[skill_evolution_chat-backup-none]`, `…[skill_evolution_chat-backup-empty-str]`, `::test_skill_search_zero_drift_backup_none`, `::test_skill_search_zero_drift_backup_empty_string`, `::test_skill_search_llm_failure_routes_to_degraded_select`, `TestMockTransportFailoverBothFamilies::test_raw_skill_search_swaps_on_wire_and_succeeds`, `::test_raw_skill_evolution_swaps_and_returns_llm_text`. **CAUSED BY THE DIFF.** |
| **B9** `llm_failover_v2_adversarial_unit_test` (WIDENED) | EXECUTED — **NET-NEW RED** | TIP 7 failed / 41 passed; the adversarial file ALONE at BASE: **48 passed** (green). Same 7 nodes. |
| **B10** `llm_failover_v2_resilience_unit_test` | EXECUTED — FAIL (pre-existing) | 1 failed / 19 passed — the same A3 node (quarantined: `QUARANTINE.md` row, "BASE-IDENTICAL pre-existing red") |
| **B11** `llm_failover_v2_unit_test` | EXECUTED — PASS | 45 passed |
| **B12** `llm_config_override_unit_test` | EXECUTED — PASS | 31 passed |
| **B13** `skill_capture_killswitch_unit_test` | EXECUTED — PASS | 211 passed (5 A3 mutation legs RED→GREEN) |
| **B14** `memoir_v2_jev_classifier_test` / `memoir_v2_poignancy_service_test` / `memoir_v2_reflection_service_test` | EXECUTED — PASS | 26 / 56 / 43 passed |
| **B15** `memoir_v2_persona_proposal_test` / `memoir_v2_persona_router_test` | EXECUTED — PASS | 5 / 15 passed |
| **B16** `memoir_seed_unit_test` | EXECUTED — PASS | the 2 reds are the pack's OWN mutation leg (RED as required) → `RESULT: PASS`; the file alone at BASE = 8 passed, at TIP = 8 passed (identical) |
| **B17** `memoir_boot_smoke_test` / `memoir_w8_boot_abort_test` | EXECUTED — FAIL (FENCE, not a red) | both refuse: frozen binary absent / `MEMOIR_W8_BINS_DIR` unset. Environment gates, not defects. |
| **B18** `embed_consumers_unit_test` / `embed_gzip_unit_test` | EXECUTED — FAIL (branch pin) | `RESULT: FAIL (DRIFT — branch HEAD != fix/embedding-gzip-exemption)` — by design, as the handoff declares |
| **C-a** wire identity | EXECUTED — GREEN | captured POST body `stream=True`; headers `x-proxy-app='ensemble'`, `X-LLMProxy-Buffer-Response='true'`, `x-proxy-interleaved-thinking='True'` |
| **C-b** heartbeating SSE | EXECUTED — GREEN | `: connected` + `: heartbeat` interleaved between data events → consumed to `'Hello there'` |
| **C-c** deadline separation | EXECUTED — GREEN | slow drip: elapsed 2.83 s > per-attempt 0.5 s, max_gap 0.40 s < deadline, read_timeouts=0 → COMPLETES `'Hello slow drip world'`; one past the cap → `EmbeddedLLMTimeout` after 0.53 s |
| **D1** helper mutant (header + streaming drop) | EXECUTED — RED as required | **8 failed / 16 passed** (claim 8F/16P CONFIRMED); RED assertion verbatim: *"the outbound POST body must carry stream:true (got False) — a non-streamed request sends zero bytes until generation completes and dies at Cloudflare's ~125 s read window (HTTP 524)"*. Restored → **24 passed** |
| **D1-note** | the commission named `test_d1_dropping_the_header_and_streaming_injection_turns_leg_a_red` as the RED node | **that node stays GREEN under the source mutant** (it is itself the in-suite mutation harness). A second mutant (bypassing the `_build_request_config` seam) turns exactly that node RED (`Failed: DID NOT RAISE <class 'AssertionError'>`) → the node IS discriminating, against a different mutant than the one named. |
| **D2** memoir total-cap mutant | EXECUTED — RED as required | `memoir_reflection_service.py` `total_cap_s` forced to the helper default 180.0 → **2 failed / 13 passed**: `test_the_site_hands_the_outer_budget_to_the_shared_helper`, `test_the_production_sizing_documents_the_total_bound`. Restored (sha256-identical) → **15 passed** |
| **E** pushed state | EXECUTED — GREEN | `refs/heads/latest` = `06d80bba1519a39a60437583141381ab23426004`; `refs/tags/v0.32.78` = `785ad9d187d6fe76bb74ed026052c528b85a7592`; peeled `v0.32.78^{}` = `06d80bba1519a39a60437583141381ab23426004`; `git cat-file -t 785ad9d18` = **tag** (annotated) |
| **F** static greps | EXECUTED — GREEN | `grep -rn "chat.completions.create(" daemon/services/memoir_*.py daemon/services/skill_*.py` → **0 hits**. The 3 unmigrated sites still issue NON-streamed calls: `snapshot_search_service.py:854`, `snapshot_embedding_service.py:266`, `pok_gate.py:1335` — the declared open set, not a defect. |

## Adjudication

- B4 / B5 / B6 / B7 / B10 reds: **proven pre-existing** (executed at BASE `3549ef811`, identical failure sets) and their files are NOT in the 31-file diff.
- A3's named 1F: **proven pre-existing** (same node RED at BASE; also carried in `QUARANTINE.md`).
- **B8 / B9's 7 reds: NET-NEW, caused by the diff** — the two service modules in the diff lost their module-level `import openai`, and the adversarial suite patches that symbol. The failing TEST file is outside the diff, but the CAUSE is inside it. This is the seam break a per-module report cannot see.

## Gate-coverage gap found

`tests/unit/test_embedded_llm_stream.py` (the new helper suite, 24 nodes) and
`tests/unit/test_skill_embedded_stream_migration.py` are in **NO registered
pack** — `grep -rln` over `test/packs/` returns nothing for either, and
`PACKS.md` cites neither. Top-level `tests/unit/*.py` files are ungated by
construction. The new pack
`sonic_embedded_llm_stream_wire_unit_test` (registered this turn) closes
the WIRE half of that gap; the 24-node helper suite itself remains ungated.

## NOT VERIFIED

- No live/networked LLM call (by instruction): the real llm-supervisor-proxy, the real Cloudflare ~125 s window, and the real backup-endpoint failover swap were never exercised.
- No daemon restart, no promote, no live-install verification (by instruction).
- The gzip seam: `http_client` passthrough is exercised as an argument, not against a live gzip wire.
- `skill evolution`'s `_resolve_analysis_model` default path (`model=None`) remains unexercised.
- The 3 collision-blocked sites (`snapshot_search_service.py`, `snapshot_embedding_service.py`, `pok_gate.py`) were NOT migrated and still issue non-streamed calls — confirmed static-only, not exercised.
- The `memoir_boot_smoke` / `memoir_w8_boot_abort` packs' BOOT legs: refused by their own fences (frozen binary absent / `MEMOIR_W8_BINS_DIR` unset).
- `embed_consumers_unit_test` / `embed_gzip_unit_test`: refused by their branch pin (`fix/embedding-gzip-exemption`); neither ran.

## Worktree close receipts

```
wt-close: path=/tmp/st-tip-177inX branch=(detached) tip=06d80bba1 guard=G1 reason=tip-verification-tree-closed
wt-close: path=/tmp/st-base-tr0etr branch=(detached) tip=3549ef811 guard=G1 reason=base-verification-tree-closed
wt-close: path=/tmp/st-pk-JARtx2 branch=(detached) tip=06d80bba1 guard=G1 reason=verification-tree-closed
```

No `wt-stray` lines. All three trees removed via plain `git worktree remove`
(no `--force`); `git worktree list` shows no `/tmp/st-*` tree. All scratch
pytest roots under `/tmp/st-scratch-*` removed.

## Process note (self-reported)

During the D-leg restore, a `git checkout 06d80bba1 -- <two paths>` was
issued with the working directory set to the SHARED main checkout
(`/home/nea/ensemble-src`) rather than the scratch tree; it staged the
tip's versions of `daemon/services/skill_search_service.py` and
`daemon/services/skill_evolution_service.py` there. The shared checkout
was restored to its HEAD blobs (`e02a5e31…` / `99e4b442…`) with
`git restore --source=HEAD --staged --worktree`; the staged set is back to
the three pre-existing `.agents` paths and `git status` shows no residual
change on those two paths. Forensics found no evidence of pre-existing
uncommitted work in either file (the only near-HEAD blob candidates are
older pre-migration variants). This violated the shared-worktree
no-mutation rule and is recorded here for the leader.
