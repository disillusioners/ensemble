# Blueprint token-cost — Phase-1 forensics + Phase-2 ranked proposal (commission blueprint-token-cost, 2026-12-21)

Before: origin/latest 6fd1a34fe. After: this tree (receipts stamp the exact git head). Handoff: .agents/shared/planning/sonic-team/blueprint-token-cost/HANDOFF.md.
Receipts: btcost_baseline_tokens.{json,txt} (before) and btcost_current_tokens.{json,txt} (after) in this directory. Harness: tests/benchmarks/measure_injected_context.py (deterministic fixtures, no DB, no network). Basis: tiktoken cl100k_base + o200k_base; like-leg to like-leg.

## 1. Injection seams (file:line evidence, cadence)

| Seam | Where | Cadence | Paid |
|---|---|---|---|
| System prompt (soul / rule / innate skills / tools_note / workflow / shared_knowledge / project_experience) | daemon/loader.py compose_system_prompt (:990), load_and_cache_prompt (:1764) | per spawn (PromptCache) | every LLM call |
| Post-cache appends (context key, time, allowed models, language, platform, injection defense) | daemon/services/instance_lifecycle.py _apply_post_cache_appends (:1253) | per spawn | every LLM call |
| Dynamic tools doc (per-category headers + tool names + tool_help footer) | daemon/loader.py load_tools_doc_for_agent (:663) | per spawn | every LLM call |
| Tool schemas (descriptions + parameters) | daemon/tools/_schema_registry.py openai_tool_payloads (:446) | per assembly | every LLM call |
| Related Project JSON + critical notes + recent history | daemon/services/context_messages.py build_project_context_message (:1467) | once per instance (turn 1), checkpointed | every LLM call via history |
| Shared Meta KV ambient block | context_messages.py build_shared_meta_kv_message (:1637), _fetch_kv_metadata (:2251), refresh branch (:2786-2796) | EVERY turn when the tree-root partition has rows (stable id kv:{context_key}, in-place supersede) — since v0.32.116 injected ONLY when the agent's effective allow-list holds shared_meta_kv (daemon/services/context_messages.py::ambient_kv_tool_held / _ambient_kv_gate; kill switch ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0 restores unconditional injection) | every LLM call |
| POK block | daemon/services/pok_context.py build_pok_context_message (:71) via _maybe_pok_context_message | once + refresh gate; cap 2,900 chars | every LLM call via history |
| Blueprint block | context_messages.py _build_blueprint_block_text (:2540); gate :3120-3180 | once per instance | every LLM call via history |
| Auto-load skills / BM25 skills | context_messages.py (:2025) / (:2138) | turn 1 (+ REPLACE rebuild) / per assembly | every LLM call via history |
| Memoir briefing / wake refresh | context_messages.py (:560-740) | once / scheduler wake (budgets 2,000 + 4,000 + 3,000 tok) | every LLM call via history |
| Joined-room block | daemon/services/joined_room_context.py (:1763) | every turn when a member (cap 4,000 chars) | every LLM call |
| Project scope guide | context_messages.py build_project_scope_guide_message (:1614) | default-project instances | every LLM call |
| Snapshot digest | context_messages.py (:453) | turn 1 when stamped (ceiling 25,000 tok) | every LLM call |
| Task context (send_message context) | daemon/tools/instance.py _TASK_CONTEXT_MAX_CHARS (4,000 chars) | per dispatch | history |

## 2. Per-section token tables

Full per-section tables: btcost_baseline_tokens.txt (before) and btcost_current_tokens.txt (after) — per agent (ari, leader, sonic-leader, developer, worker, tester, explorer, sonic-coder), per section, chars + cl100k_base + o200k_base + cadence.

Headline per-call totals (cl100k_base; components = system prompt + tool schema + blueprint(scope_on) + project_json + critical_notes + history + shared_meta_kv + pok):

| agent | before | after | delta |
|---|---|---|---|
| ari | 71397 | 63418 | -7979 (-11.2%) |
| leader | 51304 | 46060 | -5244 (-10.2%) |
| sonic-leader | 32361 | 29363 | -2998 (-9.3%) |
| developer | 41481 | 36983 | -4498 (-10.8%) |
| worker | 39663 | 34726 | -4937 (-12.4%) |
| tester | 52184 | 47149 | -5035 (-9.6%) |
| explorer | 19812 | 16754 | -3058 (-15.4%) |
| sonic-coder | 21013 | 18048 | -2965 (-14.1%) |

Tool-schema totals (cl100k_base): ari 33013 -> 27440 (-16.9%), leader 22287 -> 17109 (-23.2%), sonic-leader 12873 -> 9963 (-22.6%), developer 18079 -> 13658 (-24.5%), worker 20190 -> 15363 (-23.9%), tester 21479 -> 16543 (-23.0%), explorer 8377 -> 5352 (-36.1%), sonic-coder 10137 -> 7227 (-28.7%). Description share, ari: 14974 -> 9975 (-33.4%).

## 3. Bloat classes found (evidence)

1. Tool-schema description prose — descriptions were 45-60% of schema tokens; the QW1 slimming covered only spawn_instance/send_message; 35 further high-payload tools carried 1.2k-5.3k-char docstrings (view_link 5,276; pok_upsert 3,470; image_save 3,197; skill_feedback 2,666; pok_* x5; blueprint_* x10; ...) with long "Returns:" dumps and internal architecture notes. IMPLEMENTED (a).
2. Repeated tool_help footer per category (7-11 copies per agent, 77-121 tok). IMPLEMENTED (a).
3. Cross-section duplication in agent prompts (measured, NOT implemented): sonic-leader rule.md x workflow.md share 12 verbatim lines / 885 shared 5-grams (~950 tok duplicated: REVIEW VERDICT VOCABULARY, RE-VERIFY GATE, MAINTENANCER INVOCATION CONTRACT); ari tools_note.md is the single largest prompt block (12,370 tok) and restates tool how-to that also lives in schema descriptions (0 verbatim paragraph duplicates — conceptual overlap). Candidate (b)/(c): prompt-artifact edits with seal/pin re-baselines.
4. Always-injected shared knowledge block (1,200 tok / 795 tok no_force_explore) in every system prompt, including the 19 agents whose tools.allow lacks the `knowledge` category (dead explore()/experience() instructions). Candidate (b).
5. Uncapped ambient Shared Meta KV block: the whole tree-root store renders EVERY turn (32 KB escaped ceiling; offline 45-key ~7.1 KB fixture = 2,305 tok cl100k / 2,396 o200k per call; populated ~10 KB fixture = 2,890 tok cl100k / 2,981 o200k per call; the front door reports ~10 KB on a live Ari root — ~45 fd.* keys ~ 10 KB). IMPLEMENTED (b) as B5 (front-door order 2026-12-21): ambient block tool-gated at the injection seam — injected ONLY when the agent's effective allow-list holds shared_meta_kv (daemon/services/context_messages.py::ambient_kv_tool_held / _ambient_kv_gate); kill switch ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0 restores unconditional injection. ari (non-holder) drops 2,305 tok/call (65,723 -> 63,418); holders byte-identical. Remaining: per-key/section cap (lossy) — still candidate (c).
6. Blueprint: Phase 0 + 1a already on the base (compact index for the 3 tool-bearing roles ~417-519 tok; scoped render for tool-less roles, mean ~3,314 o200k vs the 6,905 full block). Remaining levers are structural: file_refs sub-scoping (~983 tok of the full block), audience tagging + threshold 0.30 -> 0.55 (needs a migration), stable blueprint ids (P4a). Candidate (b).

## 4. Ranked proposal

(a) behavior-preserving — IMPLEMENTED in this commission:
- A1 extend the QW1 `_full_doc_` swap to 35 high-payload tools via the `_slim_doc_target` opt-in marker (kill switch ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0 restores every slimmed description; tool_help serves the full text; parameter schemas byte-identical) — schema -16.9% (ari) ... -36.1% (explorer).
- A2 dedupe the tools-doc tool_help footer (-68 ... -264 tok per agent).
- A3 `_slim_doc_target` added to `_TOOL_INHERITED_ATTRS` (the marker survives any future workdir/read-scope rebuild of a tool).
(a) candidates NOT implemented (safe, small): A4 compact-JSON rendering of the Shared Meta KV block (indent=None) — same data, fewer whitespace tokens; needs a byte-stability check against the stable-id supersede tests. A5 head+tail capping of static prompt blocks is NOT recommended (front-slice class).

(b) structural — needs a design decision:
- B1 sonic-leader rule/workflow dedupe (~950 tok; prompt-artifact edit + pin re-baseline).
- B2 gate the `## Knowledge Base` block on the `knowledge` category (-795 ... -1,200 tok for 19 agents).
- B3 ari tools_note compression pass (12,370 tok; keep cross-tool doctrine + gotchas, move per-tool how-to to tool_help/skills).
- B4 the ratified Phase 1/2 plan: blueprint file_refs sub-scoping, audience tagging + threshold 0.55, stable blueprint ids (P4a), prompt-cache prefix stabilization, historical ToolMessage compaction, token-count memoization.
- B5 IMPLEMENTED by front-door order (steer 2026-12-21 ~03:00Z, seat relay; behaviour change disclosed for the Emperor's ceremony): ambient Shared Meta KV block tool-gated at the injection seam — injected ONLY when the agent's effective allow-list holds shared_meta_kv (daemon/services/context_messages.py::ambient_kv_tool_held / _ambient_kv_gate); kill switch ENSEMBLE_KV_AMBIENT_REQUIRE_TOOL=0 restores unconditional injection. ari (non-holder) drops 2,305 tok/call (65,723 -> 63,418); holders byte-identical. Remaining per-key/section cap (lossy) stays candidate (c).

(c) needs the Emperor's ruling:
- C2 any removal of safety-relevant doctrine (TrueAuto critical-override rules, credential rules, do-not-promote fences, protected-target rules) — NONE removed in this commission; every slim doc keeps authorization/refusal clauses verbatim.
- C3 the two-tier tool registry (Phase 2) — ~80% schema cut but a routing-behaviour change requiring shadow telemetry.

Note: the after-receipts (btcost_current_tokens.*) now reflect the gate — ari per_call cl100k 65,723 -> 63,418 (-2,305); every other sampled role unchanged (leader 46,060, sonic-leader 29,363, developer 36,983, worker 34,726, tester 47,149, explorer 16,754, sonic-coder 18,048). Held map: only ari is a non-holder (45 allow entries, no shared_meta_kv); all other seven sampled roles hold the category.
