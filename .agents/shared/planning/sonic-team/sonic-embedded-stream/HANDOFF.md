# HANDOFF — sonic-embedded-stream (wi-0efa2a2e, project 83da04de)

HANDOFF_PATH = .agents/shared/planning/sonic-team/sonic-embedded-stream/HANDOFF.md
Task tree (round 1): /home/nea/ensemble-src-wt-sonic-embedded-stream (branch feature/sonic-embedded-stream; base f7149382f = origin/latest v0.32.82)
Task tree (FIX-1): /home/nea/ensemble-src-wt-sonic-els-fix1 (branch fix/sonic-embedded-stream-m1; base 92abbcae1 = origin/latest after round 1 + the ram-guard lane)
Release slots: **v0.32.83 = SUPERSEDED-DEFECTIVE (do-not-promote)** — REVIEW NEEDS-REVISION at a18cd6a4f (facade Check 1 raised on finish_reason=length; M1 broken on the production judge path). **v0.32.84 = the FIX-1 slot (staged, ceremony-ready; NOT promoted).**

## Files touched across modules

els-core (round 1, slot 1; module/els-core @ 9f06234b8 — merged twice, 92a1a07df + 9f06234b8):
- daemon/services/embedded_llm_stream.py
- daemon/services/llm_stream_watchdog.py
- tests/unit/test_embedded_llm_stream.py (24 -> 48 nodes)
- tests/unit/test_llm_stream_watchdog.py (44 -> 56 nodes; newly a pack target)
- test/packs/sonic_embedded_llm_stream_unit_test.sh (count pin 28 -> 108)
- (test/packs/sonic_embedded_llm_stream_wire_unit_test.sh: NO change needed — its plant targets _build_request_config, untouched)

els-snapshot (round 1, slot 2; module/els-snapshot @ 6c519f65):
- daemon/services/snapshot_search_service.py
- daemon/services/snapshot_embedding_service.py
- tests/unit/test_snapshot_embedded_stream_migration.py (NEW, 7 nodes)

els-pokgate (round 1, slot 3; module/els-pokgate @ 710a50763):
- daemon/services/pok_gate.py
- tests/unit/services/test_pok_gate_unit.py (129 nodes)
- tests/unit/test_pok_gate_embedded_stream_migration.py (NEW, 17 nodes)

FIX-1 els-core-fix1 (module/els-core-fix1 @ 9035b35c1; base 92abbcae1):
- daemon/response_validation.py
- daemon/llm_error_classifier.py
- daemon/services/llm_failover.py
- daemon/services/embedded_llm_stream.py
- tests/unit/test_embedded_llm_stream.py (48 -> 53 nodes)
- tests/unit/test_response_validation.py
- tests/unit/test_llm_error_classifier.py
- tests/unit/test_llm_failover_v2.py
- test/packs/sonic_embedded_llm_stream_unit_test.sh (count pin 108 -> 113)
- .agents/tester/PACKS.md (ONLY the `sonic_embedded_llm_stream_unit_test` row: pin + scope text refreshed)

FIX-1 els-snapshot-fix1 (module/els-snapshot-fix1 @ e68b4af1c; base 6586e5c57):
- daemon/services/snapshot_search_service.py (`check_truncation=False` + stale docstring rewritten)
- daemon/services/snapshot_embedding_service.py (`check_truncation=False`)
- tests/unit/test_snapshot_embedded_stream_migration.py (7 -> 13 nodes)

FIX-1 els-pokgate-fix1 (module/els-pokgate-fix1 @ e39605ca7; base 6586e5c57; 2 commits b2e5feb2c + e39605ca7):
- daemon/services/pok_gate.py (`check_truncation=False`; shape_sink made content-free again; docstring)
- tests/unit/test_pok_gate_embedded_stream_migration.py (17 -> 20 nodes: 12 fix legs + 8 restored round-1 pins)

Integration / release:
- .agents/shared/planning/sonic-team/sonic-embedded-stream/HANDOFF.md (this file; round 1 at 5dbf6ad3a)
- bump commits: v0.32.83 (a18cd6a4f, 5 files) and v0.32.84 (CHANGELOG.md, daemon/__init__.py, pyproject.toml, tests/test_api.py, uv.lock)

## What changed

1) embedded LLM seam (daemon/services/embedded_llm_stream.py::stream_text), additive:
- OBSERVABILITY: ONE content-free INFO line per call on EVERY exit path: `[EmbeddedLLMStream] site=<site> model=<model> duration_s=<%.3f> outcome=<ok|timeout|total-cap|http-error|empty>`. New `site: str = "embedded"` label kwarg. No prompts/completions/keys/content ever logged. No metrics counter (central registry is family-governed via register_family_metric + roster family — not cheap; skipped and declared).
- CAP-CANCELLATION: the total cap now CANCELS the in-flight response instead of abandoning it. New thread-local `StreamCancelScope` in daemon/services/llm_stream_watchdog.py; `WatchdogHTTPTransport.handle_request` attaches each SSE entry registered on the current thread to that thread's scope and FAILS FAST (httpx.ConnectError, before the inner request) on a cancelled scope. On cap expiry: `scope.force_close(reason)` -> registry.claim (W2 race guard) -> `_find_network_sock` -> `sock.shutdown(SHUT_RDWR)` (response.close() fallback) -> `worker.join(cancel_grace_s)`; the cap WARNING now reports `worker_exited=True|False|unknown`. NEVER closes the singleton watchdog client or a caller-supplied http_client.
- `cancel_grace_s: float = 2.0` (validated finite >= 0; invalid => ValueError before any request). 0.0 = cancellation still issued, no exit wait (worker_exited=unknown).
- `response_sink: dict | None = None`: filled after a SUCCESSFUL invoke with {content, reasoning_content, finish_reason, response_model, response_id, usage, content_len, reasoning_len} (= pok_gate shape_sink set minus `model`, which the caller sets). reasoning_content path proven wire-level: AIMessage.additional_kwargs["reasoning_content"].
- Caller error contract UNCHANGED: EmbeddedLLMTimeout (a TimeoutError) on cap; worker remains a daemon thread.

2) snapshot sites (item 1):
- snapshot_search_service::_chat_call production branch -> stream_text(llm_config=failover_config, messages=[system,user], model=chosen_model, temperature=0.0, per_attempt_timeout_s=600.0 [today's openai SDK DEFAULT_TIMEOUT read=600], total_cap_s=45.0 [today's invoke_raw_with_failover default wall_clock_cap_s], transient_max=3, timeout_max=2, sdk_max_retries=0, site="snapshot_search._llm_select"). EmptyLLMResponseError -> "" so _llm_select keeps its LOCAL `parsed is None` fallback to reranked[:limit]; the `parsed == []` decline case NOT widened. Test `client=` bypass seam preserved. `import openai` removed.
- snapshot_embedding_service::_do_chat_call (the query-expansion / trigger-query call behind generate_trigger_queries) -> stream_text(same knobs, temperature=0.7, site="snapshot_embedding.trigger_queries", http_client passthrough). New keyword `chat_base_url_backup=None` plumbed from self.llm_config.get("base_url_backup") for failover. `_do_embed_call` stays raw (embeddings are never streamed; `import openai` kept for it).

3) pok_gate judge (item 1):
- _house_llm_call now makes ONE stream_text call: remaining = request_deadline - now; remaining <= 0 -> POKGateUnavailable("timeout") (pre-check kept); per_attempt_timeout_s = min(timeout_s, remaining) (today's min() survives); total_cap_s = remaining STRICT (the caller's max(remaining,1.0) facade floor deliberately NOT carried into the cap); cancel_grace_s=0.0; transient_max=3, timeout_max=2, sdk_max_retries=0; temperature=0.0; max_tokens (M1 escalation override kept); llm_config={base_url, base_url_backup, api_key}; site="pok_gate.judge"; response_sink + "model" -> JudgeAnswer. EmptyLLMResponseError -> ValueError("pok_gate_response_empty: no choices") with the empty shape. `import openai` + raw client removed. `_call_judge_with_retry` byte-identical (9726 chars), _house_llm_call signature unchanged, retry-once (T7.2/T7.10) and M1 classification untouched. LangChain facade performs the primary->backup swap (llm_failover.py:617-700 cited).

4) Tests (round 1, network-free):
- els-core: 48 + 56 + 4 = 108 (unit pack RESULT: PASS 108 passed, rc=0); wire pack RESULT: PASS (plant RED -> byte-identical restore sha -> GREEN; guard legs m1..m4 RED-then-GREEN); 6 out-of-suite source mutants RED->GREEN: never-logs (8 failed), never-cancels (4 failed), skip-shutdown (5 failed), grace-ignored (1 failed), validation-removed (5 failed), exit-flag-faked (1 failed).
- els-snapshot: NEW 7/7 (wire + param-contract + drop-the-header mutation RED/GREEN + negative pins + SSE-interleaved end-to-end); existing test_snapshot_search_service + test_snapshot_embedding_service 73/73 unchanged.
- els-pokgate: NEW 17 (wire + deadline-fence exact-kwarg pins + timeout/llm_error classifications + M1 shape pins + drop-the-header mutation RED/GREEN + negative pins); test_pok_gate_unit 129, test_pok_gate_tool_unit 74 (+1 base-red), prompt_mutations_scratch 5.
- Integration merged-tree run (by me): 413 passed / 1 failed — the failure is PRE-EXISTING base drift (test_pok_gate_answer_is_in_known_tool_names, 272-vs-281 tool-count pin; re-proven base-red in module/els-core tree which has zero pok/snapshot edits).

5) FIX-1 (REVIEW: NEEDS-REVISION at a18cd6a4f — the commission's one fix attempt):
- DEFECT (reviewer-verified; I re-verified the chain): stream_text -> wrap_langchain_failover -> ChatFailoverBinding._classified = classify_llm_errors(client) -> validate_llm_response(result, input_messages=messages); Check 1 raised LLMResponseValidationError whenever response_metadata["finish_reason"] == "length"; that exception is in TRANSIENT_EXCEPTIONS, so the facade burned its transient budget and re-raised. pok_gate had no handler -> `_call_judge_with_retry` classified `llm_error` (M1 broken: a COMPLETE parseable verdict with finish_reason=length refused — the 128-live-refusals defect; a parse failure with finish_reason=length classified llm_error instead of `truncated`, so the escalated retry never fired). Both snapshot sites lost truncated-but-parseable content (search fell back to rerank order; trigger queries returned []). Round-1 M1 pins used a scripted seam and never reached validate_llm_response — the reason they stayed green.
- FIX — SOURCE SUPPRESSION (per the leader's design note: do not catch after the facade spent the budget): `check_truncation: bool = True` threaded validate_llm_response (gates Check 1 ONLY — `if check_truncation and _is_truncated_response(response)`; Check 2 malformed tool calls and Check 3 empty/EmptyLLMResponseError UNCHANGED) -> classify_llm_errors -> ChatFailoverBinding / wrap_langchain_failover -> stream_text. DEFAULT ON: graph, compaction, title-gen, memoir, skill callers byte-for-byte unchanged. The three sites pass `check_truncation=False` (raw-SDK parity: a truncated body surfaces to the parser / the judge's own M1 classification).
- snapshot: `check_truncation=False` at both stream_text calls; stale `_chat_call` docstring ("fresh openai.OpenAI client") rewritten to the truth.
- pok_gate: `check_truncation=False` on the judge seam; `shape_sink` made CONTENT-FREE again (content/reasoning_content popped into the JudgeAnswer; keys = model / finish_reason / content_len / reasoning_len / response_model / response_id / usage); docstring corrected. `_call_judge_with_retry` still byte-identical (its M1 classification was always right — the defect was the engine raising first).
- FIX-1 tests (REAL-WIRE through the actual facade — MockTransport SSE with a final chunk carrying finish_reason="length"; no scripted seam, no mocks of validate_llm_response / classify_llm_errors / the facade): helper 53 nodes incl. opt-out => 1 request vs default => 2 requests (the retry burn), Check 2/3 still raise through the wire; pok judge 20 nodes — length+parseable verdict ACCEPTED on attempt 1 (1 request), length+unparsable -> `truncated` -> the ONE retry is the escalated attempt (JSON-only clause + max_tokens 16384 vs 8192) -> POKGateUnavailable("truncated"), length+both-empty -> `truncated`, empty -> `llm_error`, wire-identity leg, chunked payload, deadline-fence pins (spent deadline aborts with 0 requests, no-deadline wall window, no-config guard), hanging stream -> `timeout`, http error -> `llm_error`, reasoning-only fallback, exact-kwargs pin (check_truncation is False), drop-the-header leg, negative pins, mutants M-1 (remove check_truncation=False -> the length legs RED) and M-2 (classify length as unparsable -> the escalation pin RED); snapshot 13 nodes — `_llm_select` returns the LLM-picked order from a truncated-but-parseable body (1 request, not the rerank fallback), `generate_trigger_queries` returns the parsed queries (not [], 1 request), truncated+unparseable keeps the pre-migration local paths, mutant (remove check_truncation=False at both sites) -> 3 failed -> byte-identical restore -> GREEN 13/13.
- FIX-1 coverage guard: the first pok-gate rewrite dropped 9 round-1 behavior pins (17 -> 12 defs; pack total 428 -> 423); bounced back and restored as a SUPERSET on the real-wire seam (20 defs; pack 431 passed / same 5 pre-existing reds). Only round-1's scripted M1 pins stay replaced — their behaviors are covered by the real-wire length legs.
- FIX-1 merged-tip gate run (by me): 731 passed / 1 failed (the same pre-existing tool-count base-red). Unit pack on the merged tip: RESULT: PASS (113 passed, rc=0) [53 + 4 + 56].

## What is UNTESTED

- Real-socket cancellation of a blocked recv THROUGH StreamCancelScope: the vehicle call is proven with a fake-sock chain (shutdown(SHUT_RDWR) called once) and a MockTransport stream (worker exits; never-cancels mutant RED) — not against a live socket. The watchdog's pre-existing real-socket test covers the vehicle at the sweep level only.
- The PRODUCTION singleton path (clean_llm_config injecting the watchdog singleton client) is not exercised inside the cancellation tests — they pass a watchdog-wrapped client explicitly; the injection itself is covered by pre-existing green TestCleanLlmConfigWatchdogInjection.
- FULL repo suite not run (tester owns it).
- Pre-existing base drift reported by coders (all reproduced on a pristine base export by the reporting coder; NOT re-verified by me except the tool-count pin, which the round-1 tester independently re-proved at base 49d92c366): test_pok_gate_answer_is_in_known_tool_names (272-vs-281 tool-count pin); 4 x tests/unit/test_maintenancer_agent.py (missing agents/maintenancer/memory.md); snapshot broader-importer reds (metrics lane-discipline meta-test comparing git diff to LANE_BASE; test_snapshot_agent_spaces scans agents/; test_snapshot_behavior_spot space mismatch); 5 neighbouring seam-suite reds on the FIX-1 core base (reported with pristine-base evidence).
- Empty-guard globally OFF path (ENSEMBLE_EMPTY_RESPONSE_GUARD=false, non-default) is exercised for the length+both-empty judge leg; other guard-OFF combinations are not.
- Live LLM behaviour of the migrated sites (no live call made); tests/integration/test_pok_gate_llm_integration.py deliberately not run (live model, expected-red by design).
- Non-SSE responses (operator streaming OFF) or a non-watchdog caller http_client register no cancel entry -> nothing to cancel -> pre-change abandon behaviour (documented limit).
- The cross-module seam "pok_gate consumes the helper's response_sink" is covered by each module's own real-wire tests, not by one end-to-end live call (none made).
- FIX-1 mutant runs are slower than the committed green suite (snapshot mutant 68 s because the un-opted-out path burns retries; that run needed a raised per-test timeout) — the committed green state runs in seconds.

## Known risks

- FIX-1: opting out MOVES TRUNCATION RESPONSIBILITY TO THE CALLER. With `check_truncation=False` a genuinely incomplete response reaches the caller instead of raising: the POK judge classifies it via its own M1 (parseable accepted / unparsable -> truncated -> escalated retry) and the snapshot sites get raw-SDK parity (a short body reaches the parser; `_llm_select` falls back to rerank order only when the parser finds no selection object). Sites that do NOT opt out keep the engine's Check 1.
- Snapshot sites: total_cap_s=45.0 is now a HARD cap (was between-attempts only) — an in-flight call that today could run 45-600 s and succeed is now cut at 45 s (search falls back to rerank order; trigger-query generation returns [] via its catch-all). Inherent to the helper's hard-cap semantics; no widening.
- Snapshot sites: SDK-level retries dropped (was openai SDK max_retries=2 on top of facade 3/2; now facade 3/2 + sdk_max_retries=0 — helper contract).
- Default cancel_grace_s=2.0 (unchanged) adds <= 2 s to a capped call's return for callers that do not opt out (snapshot sites and the pre-existing memoir/skill callers keep 2.0). pok_gate opts out (0.0).
- pok_gate: `response_id` in the shape/log is now LangChain's aggregated message id (lc_run--...) NOT the provider chatcmpl-... id — diagnostic-only field, key and log kept, commented in code.
- pok_gate: with cancel_grace_s=0.0 the worker may linger through the facade's transient backoff (~7 s) as a daemon thread after the caller returned (the call itself is cancelled; the facade wall == total_cap_s normally stops the retry ladder).
- snapshot_embedding_service::_do_chat_call gained keyword chat_base_url_backup (default None) — failover backup now rides stream_text's llm_config.
- Unit pack: node pin 28 -> 108 -> 113; the watchdog suite is now a pack TARGET; the PACKS.md `sonic_embedded_llm_stream_unit_test` row was refreshed to the 113 pin in FIX-1 (one line; historical evidence cells left as observed). Wire pack unchanged.
- CONTENDING LOCAL-ONLY BRANCHES (not included, not touched, refs re-verified unchanged at c4e5a805f / a30df7d43 before every FIX-1 write): feature/snapshot-repair-lane (12 commits; modifies snapshot_search_service.py +355, snapshot_embedding_service.py +57, tests/unit/test_snapshot_search_service.py +320) and feature/v3236-item2-pok-gate (1 commit a30df7d43: daemon/tools/pok.py + 5 lines in tests/unit/services/test_pok_gate_unit.py). Their future rebases WILL conflict in those files. The v3236 branch's `pok_gate_empty_delta_body` refusal is NOT in live — reported, not landed.
- **v0.32.83 (tag bc5cabb69f -> a18cd6a4f, staged at /home/nea/agents-ensemble/releases/v0.32.83) is SUPERSEDED-DEFECTIVE — DO NOT PROMOTE.** It carries the M1 defect. Its stage tree is protected-class and was left in place (wt-refuse guard=G3).
- Stage leg used the existing stage-v0.32.82 worktree venv read-only via UV_PROJECT_ENVIRONMENT + UV_NO_SYNC=1 + UV_FROZEN=1 (no uv sync, no .venv created, zero writes to that venv), a symlinked tree-local `.venv` path so stage.sh's helper runs that venv with PYTHONPATH=<stage tree>, and a copied frontend/node_modules (lockfile untouched). No write went to the live install beyond the new releases/<ver> stage slot.

## How to verify

```
cd <fix tip>               # e.g. a checkout of the v0.32.84 tag
PY=/home/nea/ensemble-src-wt-stage-v0.32.82/.venv/bin/python   # no-sync interpreter
# merged-tip gate set (round-1 + FIX-1 suites): expect 731 passed / 1 known base-red
PYTHONPATH=$PWD $PY -m pytest tests/unit/test_pok_gate_embedded_stream_migration.py tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/test_pok_gate_prompt_mutations_scratch.py tests/unit/test_snapshot_embedded_stream_migration.py tests/unit/test_snapshot_search_service.py tests/unit/test_snapshot_embedding_service.py tests/unit/test_embedded_llm_stream.py tests/unit/test_llm_stream_watchdog.py tests/unit/test_skill_embedded_stream_migration.py tests/unit/test_response_validation.py tests/unit/test_llm_error_classifier.py tests/unit/test_llm_failover_v2.py tests/unit/test_empty_response_guard.py tests/unit/test_malformed_llm_response_guard.py -q
SONIC_ELS_PACK_PYTHON=$PY bash test/packs/sonic_embedded_llm_stream_unit_test.sh     # RESULT: PASS (113 passed, rc=0)
SONIC_ELS_PACK_PYTHON=$PY bash test/packs/sonic_embedded_llm_stream_wire_unit_test.sh # RESULT: PASS
# no raw-SDK chat CONSTRUCTION survives at the migrated sites (docstring prose mentioning openai.OpenAI is expected and is not a call site):
grep -nE "openai\.OpenAI\(|chat\.completions\.create" daemon/services/pok_gate.py daemon/services/snapshot_search_service.py daemon/services/snapshot_embedding_service.py   # only snapshot_embedding_service::_do_embed_call (embeddings, intentionally raw) + the snapshot_search test-bypass branch
grep -n "check_truncation" daemon/services/pok_gate.py daemon/services/snapshot_search_service.py daemon/services/snapshot_embedding_service.py   # all three pass False
```

## Bash-raises used

none

## Complexity self-assessment

medium — same verdict as the §2.5 assessment at plan-open; no override, no handover raised. Split: els-core (helper + watchdog) -> els-snapshot || els-pokgate (disjoint files); FIX-1 round: els-core-fix1 (validation seams) -> els-snapshot-fix1 || els-pokgate-fix1. One planner-requested follow-up added `cancel_grace_s` before wave 2 (pok_gate's hard-deadline fence); one coverage bounce on els-pokgate-fix1 restored 8 dropped round-1 pins.
