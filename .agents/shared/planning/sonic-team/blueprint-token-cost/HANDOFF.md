# HANDOFF — blueprint-token-cost (sonic commission, standard path)

HANDOFF_PATH = .agents/shared/planning/sonic-team/blueprint-token-cost/HANDOFF.md
Integration branch: `sonic/blueprint-token-cost` (task worktree `/home/nea/ensemble-src-wt-btcost`)
Lane base `origin/latest` at plan-open = `6fd1a34fe954fba53e30413c2b4ce70c7c765621`; `origin/latest` did NOT move during waves 1–3 (fetched at every merge). The FINALIZE fetch result is in the developer report to sonic-leader.
Round 1 (v0.32.115): content tip `a65ba40ca` → HANDOFF commit `bf75b3bde` → FINALIZE merge `fc54e7102` = tag `v0.32.115` = origin/latest (pushed, staged; its stage was NOT re-cut — the payload carries neither CHANGELOG nor HANDOFF, no `.agents/` in the payload).
Fix re-dispatch #1 (this revision, 2026-12-21): module tips `350078106` (M11 kv-tool-gate) / `c6549e26d` (M12 kv-measure-docs) / `c795269b4` + `4b7e72cf2` (M13 release-bump2) merged into `sonic/btcost-fix1`; content tip before this HANDOFF revision = `8451692bf`; this commit lands on top of it; tag `v0.32.116` is cut at the HANDOFF-inclusive tip (= `origin/latest` after the push). Delta vs `fc54e7102`: `daemon/services/context_messages.py` (the ONLY production change), the harness, the regenerated after-receipts, the forensics doc, `CHANGELOG.md`, the 4 version files, the new pin file `tests/unit/test_kv_ambient_tool_gate.py`, this HANDOFF — the 35 slimmed docstrings and every round-1 module are byte-identical.
Release mode: STAGE ONLY — no promote, no restart, no live config change (the ceremony is the Emperor's).
Emperor's words (verbatim): "The blueprint look like very bloat (lot of text - consume token) when inject to ensemble instance message. Let find solution to improve. We need optimize token cost."
Self-test on the merged content (`a65ba40ca`): pytest gate over 35 files (the 7 new pin files + harness unit + `tests/test_loader.py` + tool-selection golden + phase0 quick wins + schema registry + the six pok suites + live_views + image_tools + tmp-image substrate + context_tools + system_log + shared_meta_kv + privileged system-log + blueprint_tools + chart audit + image_gen + skill_feedback + critical_notes + board_link + view_write + kms_attach + chart_tools + prompt-artifact baseline) → **1198 passed in 177 s** (re-measured on `fc54e7102`: 1198 passed in 179 s — pytest's own count, with `test_slim_marker_inherit.py` in the run contributing its 3 tests); fix-round gate on `8451692bf`: 1446 passed + 1 skipped in 207 s over 41 files (the round-1 35-file gate + test_kv_ambient_tool_gate.py + test_context_messages.py + test_kv_ambient_fresh_c3.py + the three ari exact-count pin files); `tests/test_api.py -k test_health_check` 1 passed (0.32.116 pin); prompt baseline OK 217; ari census pack FAIL with exactly one pre-existing gaia line and NO ari line; 7-file harness recipe 157 passed; `tests/test_api.py -k test_health_check` → 1 passed (the 0.32.115 pin, M9 self-test); `sha256sum -c agents/.prompt-artifacts.sha256` → 217 OK / 0 failed and `generate_prompt_artifact_baseline.py --check --tree .` → `PROMPT-BASELINE: OK` (ZERO agent-file edits in this commission — no baseline regen, no seal re-pin needed); `git diff --stat 6fd1a34fe..HEAD -- daemon/migrations/versions/` → empty (ZERO migrations).

## Files touched across modules

**M1 `btcost-harness`** — branch `sonic/btcost-harness` @ `8c751df2e` (merged `--no-ff` as `92b37520a`)
- `tests/benchmarks/measure_injected_context.py` (NEW, 1,386 lines) — the durable per-section injected-context harness (system-prompt sections via the REAL loaders, tool schema per role + top-25 tools, every persistent `[SYSTEM CONTEXT]` block via the REAL builders with fixed offline fixtures, `per_call_total` with stated components; both encodings; AC11-style import guard; receipt writer hard-asserts no `/home/`).
- `tests/unit/test_injected_context_harness.py` (NEW, 18 tests).
- `.agents/shared/planning/token-cost-optimization/btcost_baseline_tokens.{json,txt}` (NEW) — the BEFORE receipts on base `6fd1a34fe`.

**M2 `core-swap`** — `sonic/btcost-core-swap` @ `8a7b3f465` (merged as `64a240975`)
- `daemon/tools/_schema_registry.py` — `_full_doc_for` honours an opt-in `_slim_doc_target` marker beside the QW1 allowlist (two-path contract; kill switch restores every target).
- `daemon/loader.py` — `load_tools_doc_for_agent` emits the `Use tool_help("tool_name") for detailed documentation.` footer ONCE per block (was once per category).
- `tests/unit/tools/test_slim_doc_swap_marker.py` (NEW, 4 tests).

**M3 `slim-pok`** — `sonic/btcost-slim-pok` @ `a6f2e9bb2` (merged as `5b30a4af2`): `daemon/tools/pok.py` (6 tools), `tests/unit/tools/test_slim_docstrings_pok.py` (NEW, 10 tests).
**M4 `slim-image-views`** — `sonic/btcost-slim-image-views` @ `8a946bdd8` (merged as `8525f8987`): `daemon/tools/image_tools.py` (4 tools), `daemon/tools/live_views.py` (`view_link`), `tests/unit/tools/test_slim_docstrings_image_views.py` (NEW, 16 tests).
**M5 `slim-ctx-kv-logs`** — `sonic/btcost-slim-ctx-kv-logs` @ `3527c63da` (merged as `71bdea422`): `daemon/tools/context_tools.py` (2), `daemon/tools/shared_meta_kv_tools.py` (1), `daemon/tools/system_log_tools.py` (4), `tests/unit/tools/test_slim_docstrings_ctx_kv_logs.py` (NEW, 5 tests).
**M6 `slim-blueprint`** — `sonic/btcost-slim-blueprint` @ `a7b0c0756` (merged as `b615bdfaa`): `daemon/tools/blueprint.py` (10 tools), `tests/unit/tools/test_slim_docstrings_blueprint.py` (NEW, 93 cases).
**M7 `slim-misc`** — `sonic/btcost-slim-misc` @ `65060e8d8` (merged as `5b1fa7e19`): `daemon/tools/board_link.py`, `chart_tools.py`, `critical_notes.py`, `image_gen.py`, `infra.py`, `skill_tools.py`, `view_write.py` (7 tools), `tests/unit/tools/test_slim_docstrings_misc.py` (NEW, 8 tests).

**M8 `after-docs`** — `sonic/btcost-after-docs` @ `efc338995` (merged as `1e308476a`): `.agents/shared/planning/token-cost-optimization/btcost_current_tokens.{json,txt}` (NEW — AFTER receipts on `5b1fa7e19`), `btcost_forensics_proposal.md` (NEW — Phase-1 seam map, bloat classes, ranked (a)/(b)/(c) proposal).
**M9 `release-bump`** — `sonic/btcost-release-bump` @ `fe6890d09` + docs-only revision `55d1415b7` (merged as `a65ba40ca`): `CHANGELOG.md`, `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` — 0.32.114 → **0.32.115** via `scripts/bump_version.py patch`.
**M10 `marker-inherit`** — `sonic/btcost-marker-inherit` @ `6574d4fc4` (merged as `cf9e90a0f`): `daemon/tools/instance.py` (`_slim_doc_target` added to `_TOOL_INHERITED_ATTRS`), `tests/unit/tools/test_slim_marker_inherit.py` (NEW).

**Fix re-dispatch #1 (front-door steer 2026-12-21 ~03:00Z; the ONE fix attempt):**
- **M11 `kv-tool-gate`** — `sonic/btcost-kv-tool-gate` @ `350078106` (merged as `c99e85626`): `daemon/services/context_messages.py` (`ambient_kv_tool_held`, `kv_ambient_require_tool_enabled`, `_ambient_kv_gate`, three emission sites), `tests/unit/test_kv_ambient_tool_gate.py` (NEW, 41 tests).
- **M12 `kv-measure-docs`** — `sonic/btcost-kv-measure-docs` @ `c6549e26d` (merged as `95ed266de`): `tests/benchmarks/measure_injected_context.py` (10 KB populated-partition row + gate-aware `per_call_total`), `btcost_current_tokens.{json,txt}` (REGENERATED), `btcost_forensics_proposal.md` (C1 → B5 implemented).
- **M13 `release-bump2`** — `sonic/btcost-release-bump2` @ `c795269b4` + revision `4b7e72cf2` (merged as `599318f29` + the revision merge): `CHANGELOG.md` (R5 correction + the v0.32.116 section), `pyproject.toml`, `daemon/__init__.py`, `tests/test_api.py`, `uv.lock` (0.32.115 → 0.32.116).

**Integration layer (this run)**: this `HANDOFF.md` (round 1 + the fix-round revision). Zero merge conflicts across all 13 module merges.

## What changed

**1. Measurement (the deliverable the Emperor asked for first).** `tests/benchmarks/measure_injected_context.py` renders, per agent, everything the LLM is sent — system-prompt sections, post-cache appends, the tool schema (total / description share / top-25 tools), and every persistent `[SYSTEM CONTEXT]` block — and prints a per-section token table in BOTH `cl100k_base` and `o200k_base` with the cadence of each row (tiktoken 0.12.0; deterministic fixtures; no DB; no network; the encoder is pinned offline per POK token-cost-03). Run: `python tests/benchmarks/measure_injected_context.py --label <baseline|current> --agents ari,leader,... --json <path> --text <path>` (no flags = print only, writes nothing). Before/after receipts are committed side by side in `.agents/shared/planning/token-cost-optimization/`.

**Per-call injected context, before → after (cl100k_base; components = system prompt + tool schema + blueprint(scope_on) + project_json + critical_notes + history + shared_meta_kv + pok; receipts are authoritative):**

| agent | before | after | delta |
|---|---|---|---|
| ari | 71,397 | 65,714 | −5,683 (−8.0 %) |
| leader | 51,304 | 46,060 | −5,244 (−10.2 %) |
| sonic-leader | 32,361 | 29,363 | −2,998 (−9.3 %) |
| developer | 41,481 | 36,983 | −4,498 (−10.8 %) |
| worker | 39,663 | 34,726 | −4,937 (−12.4 %) |
| tester | 52,184 | 47,149 | −5,035 (−9.6 %) |
| explorer | 19,812 | 16,754 | −3,058 (−15.4 %) |
| sonic-coder | 21,013 | 18,048 | −2,965 (−14.1 %) |

Fix round (v0.32.116): ari 65,723 (this tree before the gate; +9 vs the v0.32.115 receipt from the qa lane's `view_qa_publish` description in the FINALIZE merge) → 63,418 — the ambient KV block (2,305 tok) is suppressed for the non-holder; every other row unchanged (receipts regenerated on the fix-round tree).

**Tool schema, before → after (cl100k_base):** ari 33,013 → 27,440 (−16.9 %) · leader 22,287 → 17,109 (−23.2 %) · sonic-leader 12,873 → 9,963 (−22.6 %) · developer 18,079 → 13,658 (−24.5 %) · worker 20,190 → 15,363 (−23.9 %) · tester 21,479 → 16,543 (−23.0 %) · explorer 8,377 → 5,352 (−36.1 %) · sonic-coder 10,137 → 7,227 (−28.7 %). Description share, ari: 14,974 → 9,975 (−33.4 %); leader 11,403 → 6,766 (−40.7 %); explorer 5,585 → 2,887 (−48.3 %). Tool COUNT per role is unchanged (167/107/55/67/87/90/28/40).

**Dynamic tools-doc footer dedupe:** ari 374 → 264, leader 261 → 195, sonic-leader 231 → 143, developer 203 → 126, worker 842 → 732, tester 801 → 702, explorer 101 → 68, sonic-coder 148 → 93 (cl100k_base; the only system-prompt change — every other system-prompt section is byte-identical).

**Where the remaining per-call cost sits (baseline, cl100k_base, unchanged by this commission):** ari `tools_note.md` 12,370 (the single largest prompt block); blueprint scoped 2,213 (tool-less roles) / compact 424 (tester, explorer); Related-Project JSON 2,257 (fixture; 16,384-char cap); ambient Shared Meta KV 2,305 (offline 45-key ~7.1 KB fixture; front door reports ~10 KB live ≈ 2.3–2.4k); POK 693 (cap 2,900 chars); BM25 skills 1,249 (fixture); scope guide 311; room block ceiling 753; memoir declared budgets 9,000; snapshot digest ceiling 25,000.

**2. Tool-schema slimming — 35 high-payload tools (behavior-preserving, kill-switch reversible).** Each tool now serializes a concise model-facing `__doc__` (first-sentence meaning, every parameter with a one-line meaning, every refusal/error contract, every authorization/safety clause) and carries the pre-change text in `_full_doc_` — byte-identical to the old `__doc__` for 30 of the 35 targets; the five exceptions are loss-free unions with a pre-existing `_full_doc_`: `generate_chart` / `skill_feedback` / `view_write` drop only the duplicated first summary line (it already heads the pre-existing full doc); `board_link` drops the old `Returns:` example block, which the pre-existing `_full_doc_` already carries as the five-line shape + typed envelopes; `view_link`'s slim doc leaves the "RESTRICTED at the gate (privileged entry…)" paragraph and the "plaintext passcode NEVER crosses any log line" sentence in `_full_doc_` only (enforcement is upstream of the tool, so no behaviour change); `project_cn_add`'s "Truncation never substitutes for this rejection" sentence is full-doc-only by the pin's design. Reachable through `tool_help("<name>")` (which previously returned "No detailed documentation available." for 27 of the 35 — 8 already carried a `_full_doc_`). The swap is the house QW1 pattern: `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` restores the full text for every target; parameter schemas are byte-identical in both states (pinned per tool). Targets: `pok_upsert`/`pok_query`/`pok_gate_answer`/`pok_curate`/`pok_census`/`pok_reslug`; `image_save`/`image_list`/`image_get`/`explain_image`; `view_link`; `shared_meta_kv`; `list_context`/`read_context`; `ens_system_log_search`/`_read`/`_tail`/`_list`; the ten `blueprint_*` tools; `generate_chart`, `generate_image`, `skill_feedback`, `project_cn_add`, `kms_attach`, `board_link`, `view_write`. `_slim_doc_target` is inherited across `_rebuild_structured_tool` so a future workdir/read-scope wrap cannot silently drop the kill-switch restore. Achieved slim ratios (chars): pok 45 % of old, image-views 33–46 %, blueprint 36–55 %, misc 41–73 % — the floor is the mandatory keep-list, not the aim.

**3. Proposal split (full detail + seam map with file:line anchors in `btcost_forensics_proposal.md`).**
- **(a) behavior-preserving — IMPLEMENTED:** A1 the 35-tool `_full_doc_` swap; A2 tools-doc footer dedupe; A3 marker inheritance.
- **(a) NOT implemented (safe, small, next):** A4 compact-JSON rendering of the Shared Meta KV block (`indent=None` — same data, fewer whitespace tokens; needs a byte-stability check against the stable-id supersede tests).
- **(b) structural — B5 IMPLEMENTED in the fix round by front-door order (steer 2026-12-21 ~03:00Z, seat relay; a BEHAVIOUR CHANGE disclosed for the Emperor's ceremony):** the ambient `[SYSTEM CONTEXT: Shared Meta KV]` block is now tool-gated at the injection seam — see §What changed item 5. Remaining (b) items need a design decision: B1 sonic-leader `rule.md` × `workflow.md` dedupe (12 verbatim lines / 885 shared 5-grams ≈ 950 tok duplicated — REVIEW VERDICT VOCABULARY, RE-VERIFY GATE, MAINTENANCER INVOCATION CONTRACT; a prompt-artifact edit with phrase-pin re-baselines); B2 gate `## Knowledge Base` on the `knowledge` category (1,200 tok / 795 tok injected into every system prompt incl. the 19 agents whose `tools.allow` lacks the category); B3 ari `tools_note.md` compression pass (12,370 tok — 0 verbatim paragraph duplicates with schema descriptions, conceptual overlap only; keep cross-tool doctrine + gotchas, move per-tool how-to to `tool_help`/skills); B4 the ratified Phase 1/2 plan items — blueprint `file_refs` sub-scoping (~983 tok of the full block), audience tagging + threshold 0.30 → 0.55 (needs a migration), stable blueprint ids (P4a), prompt-cache prefix stabilization, historical ToolMessage compaction, token-count memoization.
- **(c) needs the Emperor's ruling:** C1 → MOVED to (b) B5 (implemented by front-door order, fix round); the remaining (c) items: C2 removal of safety-relevant doctrine (TrueAuto critical-override rules, credential rules, do-not-promote fences, protected-target rules) — NONE removed here: every slim doc keeps the authorization/refusal clauses (the two `view_link` gate/log-hygiene paragraphs are full-doc-only — see §What changed) and the pre-change text stays in `_full_doc_`; C3 the two-tier tool registry (Phase 2, ~80 % schema cut) — a routing-behaviour change requiring shadow telemetry.

**5. Ambient `[SYSTEM CONTEXT: Shared Meta KV]` — tool-gated at the injection seam (fix round, front-door order 2026-12-21 ~03:00Z — BEHAVIOUR CHANGE, category (b) structural, disclosed for the ceremony).** The block was gated only by `ENSEMBLE_KV_AMBIENT_SYSTEM_DEFAULT_ENABLED` + the freshness flags, never by `tools.allow`, and returned None only on an EMPTY partition — so a populated tree-root partition kept paying the whole store EVERY turn (measured on populated partitions: 45-key ~7.1 KB fixture = 2,305 cl100k / 2,396 o200k; 45-key ~10 KB live-shape fixture = 2,890 / 2,981; the front door reports ~10 KB on a live Ari root) even after the agent lost the tool (ari lost `shared_meta_kv` at `5b97a2966`, Emperor ruling), with no tool left to clear it. `daemon/services/context_messages.py` now resolves the agent's EFFECTIVE allow-list through the tool layer's OWN resolution (`expand_allow_for_innate_skills` → `resolve_tool_filter`, via the new `ambient_kv_tool_held(agent_meta)` — no second definition; `tools` None / empty-allow ⇒ holder, mirroring `_apply_tool_filter`), computes the gate ONCE per assembly (`_ambient_kv_gate`) and applies it at all three emission sites (turn-1 default-project, turn-1 non-default, per-turn refresh) — a non-holder gets no block AND the `_fetch_kv_metadata` read is skipped; holders are byte-identical; the empty-partition path is unchanged. Kill switch: `ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0` restores the pre-change unconditional injection (`kv_ambient_require_tool_enabled()`, `daemon/_env_flag.py`). Pins: `tests/unit/test_kv_ambient_tool_gate.py` (41) — truth table over the real meta.json files, holder/non-holder on all three paths, fetch skipped for non-holders, empty partition unchanged, kill switch both states, holder map == the real `create_instance_tools` surface for the 8 roles, and a three-plant mutation proof (gate → True, gate → False, switch → True each RED the matching leg). Measured effect (receipts regenerated on the fix-round tree, `kv_ambient_tool_held` per role — ari false, the other 7 sampled roles true): ari per-call 65,723 → **63,418** (−2,305 = the suppressed block); every holder role unchanged. Proposal: C1 moves from (c) to (b) B5-IMPLEMENTED with this attribution.

**4. Release:** `v0.32.115` (round 1 — CHANGELOG entry + the 5-file bump; ZERO migrations vs v0.32.114; pushed + staged, stage NOT re-cut) and `v0.32.116` (fix round — the KV seam gate + pins + measurement + doc corrections; CHANGELOG section + the 5-file bump; ZERO migrations vs v0.32.115; stage only).

## What is UNTESTED

- (module M1) The committed baseline/current receipts are not value-pinned by the unit tests (the 18 tests are structural: import guard, byte-exact reconciliation, row presence, receipt hygiene, two-run determinism); `post_cache_appends` measured on the brief's default stubs only (a SET language preference adds ~13 tok; child instances / platform sources unexercised); `context:auto_load_skills` intentionally unmeasured (DB-bound, `tokens: null`); the harness runs with `is_rag_enabled()=False`, so `explore`/`experience`/rag tools are ABSENT from every schema figure — production schema totals are higher by those tools (the before/after DELTA is unaffected); the per_call_total slightly over-counts `critical_notes` + `history` (standalone rows on top of the wrapper-inclusive `project_json` row) — stated in the receipts' `fixture_notes`.
- (module M3) `test/packs/pok_cap_read_budget_independence_test.sh` as a whole script NOT run (it hard-requires `.venv/bin/python` inside the worktree); its L5 (pok_upsert docstring AST leg) and L6 legs were run by hand with the shared venv and are green; L1–L4 untouched by the change.
- (module M4) `_slim_doc_target` inheritance was open at report time — CLOSED by M10 (`6574d4fc4`) in this same integration; the live workdir/read-scope wrap path is unexercised (no slimmed tool is wrapped today; latent-consistency fix only).
- (module M6) The wide run's base attribution is RESOLVED by the tester on base `6fd1a34fe` AND tip: `test_prompt_section_reference_integrity` (17), `test_version_tag_tool_resolution` (1) and `test_system_log_search_paging_pins` (1) are PRE-EXISTING reds (listed under Known risks); `test_blueprint_lease_release` PASSES on both (the earlier attribution was inaccurate). The merged gate did not include those files.
- (fix round M11) `tests/integration/test_shared_meta_kv_e2e.py` (live DB) not run; the empty-allow + non-empty-deny shape's answer depends on the registry scan state (no shipped meta.json has that shape; production warms the registry before context assembly); no booted-daemon run of the gate — verified through the assembler with stubs and through the harness on real meta.json.
- (module M7) `tests/unit/tools/test_module_level_inputs_a.py` stays RED (2 cases: `create_board_link_tools`, `create_view_write_tools`) — CONFIRMED pre-existing on the lane base `64a240975` by this integration (2 failed / 43 passed); the stale payload fixture now differs further because board_link/view_write payloads changed again — owner re-baseline needed.
- (module M9) `tests/test_api.py` full file: 11 failed / 36 passed — PROVEN pre-existing at base `5b1fa7e19` in a scratch worktree by the coder (stale `mock_spawn()` fixtures missing `dispatch_intent` + asyncio cross-loop pollution; each passes alone) — anomaly `8e521b6d`; only `-k test_health_check` is green and claimed.
- (module M10) `tests/unit/tools/test_instance_tools.py`: 2 failed / 207 passed — CONFIRMED pre-existing at `5b1fa7e19` by this integration (planner `meta.json` `subtree_*` opt-in pins).
- (integration seam) No booted-daemon run: the schema effect was verified through the real `create_instance_tools → openai_tool_payloads` path (the same builder graph assembly uses), not through a live graph; the live daemon applies the new descriptions only at its next restart/promote (the Emperor's ceremony).
- (integration seam) `tool_help` now returns the FULL doc for the 24 previously-undocumented slimmed tools — a visible surface change (intended), exercised only through the unit pins.
- (release) `stage.sh live` for v0.32.115 runs AFTER this HANDOFF is committed (the tag must exist before the stage); its receipt line is in the developer's report to sonic-leader, not in this file.
- The full pytest suite was NOT run — the 35-file gate above plus the module self-tests were.

## Known risks

EXISTING drivers changed (each named, with why): none — no test fixture, pack or pin outside the 7 NEW pin files was edited; the only existing-file edits are the 13 tool modules, `_schema_registry.py`, `loader.py`, `instance.py` and the 5 release files. No prompt artifact, no `meta.json`, no migration, no DB contact.

Pre-existing reds carried (NOT this release; the tester verified each on base `6fd1a34fe` AND tip `fc54e7102`; the fix round re-verified the ari pins):
- `tests/unit/tools/test_module_level_inputs_a.py` — 2 (stale payload fixtures; also proven at `64a240975`).
- `tests/test_api.py` — 11 (stale `mock_spawn()` fixtures + asyncio loop pollution; anomaly `8e521b6d`).
- `tests/unit/tools/test_instance_tools.py` — 2 (planner `subtree_*` meta pins; also proven at `5b1fa7e19`).
- `tests/unit/tools/test_system_log_search_paging_pins.py` — 1.
- `tests/unit/test_prompt_section_reference_integrity.py` — 17.
- `tests/unit/tools/test_version_tag_tool_resolution.py` — 1.
- `test/packs/shared_context_tool_filter_check.sh` — pre-existing `gaia` line (not an ari line; adjudicating gaia is not this commission's call).
`test_blueprint_lease_release` PASSES on both base and tip (an earlier attribution here was wrong).

Fix-round behaviour change (front-door order): a non-holder of `shared_meta_kv` no longer receives the ambient KV block (and no KV DB read is made for it) — intended; reversible with `ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0`. The suppression is only as correct as the tool layer's own resolution (it reuses `resolve_tool_filter`, pinned against the real surface for 8 roles).

Behavior / rollout risks:
- Model-facing tool descriptions are SHORTER for 35 tools; routing semantics are pinned per tool (KEEP phrases + parameter names + every refusal/safety clause), and the full text is one `tool_help` call away — but a model that never calls `tool_help` now reads less detail up front. Reversible per process with `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` (restart to flip; restores every slimmed description at once).
- Slim ratios landed above the ~30 % aim (pok 45 %, image-views 33–46 %, blueprint 36–55 %, misc 41–73 %) because the mandatory keep-list is the floor; no contract was dropped (full-doc EQUALITY pins for the 30 plain tools; the misc module pins one distinctive old sentence per tool + the KEEP phrases — `tests/unit/tools/test_slim_docstrings_misc.py:41/:51`; the five union exceptions are enumerated in §What changed).
- Prompt-cache effect: descriptions live in the tools array, so the first request after the promote invalidates every agent's tool-schema prefix once (expected; the per-call saving is larger than the one-time cache miss).
- `_full_doc_` grew for the 7 misc tools (the old `__doc__` appended as a union paragraph; `explain_image` likewise) — served on demand only, never in the default injected context.
- `generate_image._full_doc_` was SHORTER than its `__doc__` at base; M7 made it the union so nothing was lost (pinned).
- Operational: `uv sync` (run by the house bumper) created a ~202 MB `.venv` inside the release-bump module worktree (gitignored, uncommitted) — it disappears with the worktree at the Close Gate.

Integration / merge risks:
- Merge-order dependency honoured: M2 (marker contract) before M3–M7; M8 before M9 (the CHANGELOG cites the receipts); M10 after M4 (closes its disclosed marker-inheritance gap). Ten `--no-ff` merges, zero conflicts.
- `origin/latest` did not move during the three waves; if it moves before the push, FINALIZE merges it and re-runs the gate (never force-pushed).
- The CHANGELOG's schema BEFORE values were corrected to the receipt values in `55d1415b7` (the first draft carried six values from an ad-hoc pre-harness measurement; the receipts are authoritative).

Open questions for the front door / Emperor (nothing below was silently done):
1. C1 — the ambient Shared Meta KV block: suppress it for a root agent that no longer holds `shared_meta_kv`, and/or cap it per key/section? (Changes injected context; board record wi-871d05f7.)
2. B2 — may the `## Knowledge Base` block be gated on the `knowledge` category (dead `explore()`/`experience()` instructions for 19 agents)?
3. B1/B3 — are prompt-artifact compression passes (sonic-leader dedupe, ari `tools_note.md`) wanted next, with their pin re-baselines?

Deferred items: A4 (compact-JSON KV render), B1–B4, C1–C3 as above; `tests/unit/tools/test_module_level_inputs_a.py` fixture re-baseline (owner: the board_link/view_write fixture owner).

## How to verify

On the merged/released tree (`<tree>` = the tip carrying this HANDOFF, tagged `v0.32.115`):
```
cd <tree> && PYTHONDONTWRITEBYTECODE=1 ENSEMBLE_PYTEST_SCRATCH_ROOT=/tmp/ens-pytest-scratch /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_slim_docstrings_pok.py tests/unit/tools/test_slim_docstrings_image_views.py tests/unit/tools/test_slim_docstrings_ctx_kv_logs.py tests/unit/tools/test_slim_docstrings_blueprint.py tests/unit/tools/test_slim_docstrings_misc.py tests/unit/tools/test_slim_doc_swap_marker.py tests/unit/tools/test_slim_marker_inherit.py tests/unit/test_injected_context_harness.py -q -p no:cacheprovider
#   expected: 157 passed   (10 + 16 + 5 + 93 + 8 + 4 + 3 + 18 — test_slim_marker_inherit.py has 3 tests; measured 157 passed in 34 s on fc54e7102)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_kv_ambient_tool_gate.py -q -p no:cacheprovider
#   expected: 41 passed   (fix round: holder gets the block, non-holder never does + fetch skipped, empty partition unchanged, kill switch both states, holder map == real tool surface)
cd <tree> && bash test/packs/shared_context_tool_filter_check.sh 2>&1 | tail -3
#   expected: FAIL with EXACTLY one line `- gaia: 'shared_meta_kv' not in tools.allow` and NO ari line (pre-existing gaia red; ari is a deliberate non-holder — never reintroduce the category)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/tools/test_prompt_reload_pins.py tests/unit/tools/test_guidelines_registration.py tests/unit/tools/test_room_registration.py -q -p no:cacheprovider
#   expected: 84 passed   (the three ari exact-COUNT pins, len(allow) == 45)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest tests/test_api.py -q -p no:cacheprovider -k test_health_check
#   expected: 1 passed, 46 deselected   (the 0.32.115 /health version pin)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/measure_injected_context.py --agents ari --text /tmp/btcost-check.txt && diff <(sed -n '/--- agent: ari/,/--- agent: leader/p' .agents/shared/planning/token-cost-optimization/btcost_current_tokens.txt | grep -v measured) <(sed -n '/--- agent: ari/,/--- agent: leader/p' /tmp/btcost-check.txt | grep -v measured)
#   expected: identical tables (the committed AFTER receipt reproduces on the released tree; only the header date/label lines differ)
cd <tree> && PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/measure_injected_context.py --agents explorer --text /dev/stdout | grep -E "tool_schema_total|per_call_total"
#   expected: tool_schema_total 5352 and per_call_total cl100k=16754 for explorer (before: 8377 / 19812)
cd <tree> && python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree . && sha256sum -c agents/.prompt-artifacts.sha256 | grep -vc ': OK$'
#   expected: "PROMPT-BASELINE: OK — 217 ..." and 0
cd <tree> && git diff --stat v0.32.114 -- daemon/migrations/versions/ | wc -l     # 0  (ZERO migrations)
git ls-remote --tags origin refs/tags/v0.32.115 'refs/tags/v0.32.115^{}'          # the annotated object AND its peeled ref
```
Behavioural spot-check (read-only): with the worktree venv, build a role surface and confirm the swap — `ENSEMBLE_SLIM_TOOL_DOCSTRINGS` unset → `openai_tool_payloads(...)` carries the slim `view_link` description (≤ ~35 % of the old chars, still naming `designer-artifact`, `planning`, `tmp-images`, `Passcode`, `Public URL`); `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` → the full 5,276-char text; `function.parameters` byte-identical; `tool_help("pok_upsert")` returns the full admission prose (not the "No detailed documentation available." fallback).

## Bash-raises used

none — every bash command stayed under the 600 s default; the long legs (the 35-file pytest gate ~3 min, the frontend build, `stage.sh live`) ran as background `proc` jobs, not raises.

## Complexity self-assessment

**medium** (assessed at workflow §2.5 after the ONE explore + plan + module split, before any dispatch). Basis: the production delta is text-only and house-prescribed — the QW1 `_full_doc_` swap pattern (Phase 0) extended by an opt-in marker to 35 tools, one footer dedupe in the loader, one attribute added to an inheritance tuple; no schema change, no migration, no runtime-logic change, no delivery-semantics change, no prompt artifact touched, every change reversible behind the existing `ENSEMBLE_SLIM_TOOL_DOCSTRINGS` kill switch. The breadth is real (10 modules, 13 tool files, 7 new pin files) but each module was one-shot-coder sized with disjoint file sets and zero conflicts; the genuinely heavy part was the measurement design (per-section harness with cadence + fixture discipline) and the honest accounting of pre-existing reds (three files, each proven on the lane base). No handover was raised; no override applies. **Fix re-dispatch #1: medium** — one seam gate (reusing the tool layer's resolver) + 41 pins with a three-plant mutation proof + measurement rows + doc corrections; the ONLY production change is the KV seam (a behaviour change ordered by the front door and disclosed as (b) B5 for the Emperor's ceremony).
