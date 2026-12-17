# HANDOFF — sonic-embedded-stream (wi-0efa2a2e, project 83da04de)

HANDOFF_PATH = .agents/shared/planning/sonic-team/sonic-embedded-stream/HANDOFF.md
Task tree: /home/nea/ensemble-src-wt-sonic-embedded-stream (branch feature/sonic-embedded-stream; base f7149382f = origin/latest v0.32.82)
Release slot: v0.32.83 (staged, ceremony-ready; NOT promoted)

## Files touched across modules

els-core (slot 1; module/els-core @ 9f06234b8 — merged twice, 92a1a07df + 9f06234b8):
- daemon/services/embedded_llm_stream.py
- daemon/services/llm_stream_watchdog.py
- tests/unit/test_embedded_llm_stream.py (24 -> 48 nodes)
- tests/unit/test_llm_stream_watchdog.py (44 -> 56 nodes; newly a pack target)
- test/packs/sonic_embedded_llm_stream_unit_test.sh (count pin 28 -> 108)
- (test/packs/sonic_embedded_llm_stream_wire_unit_test.sh: NO change needed — its plant targets _build_request_config, untouched)

els-snapshot (slot 2; module/els-snapshot @ 6c519f65):
- daemon/services/snapshot_search_service.py
- daemon/services/snapshot_embedding_service.py
- tests/unit/test_snapshot_embedded_stream_migration.py (NEW, 7 nodes)

els-pokgate (slot 3; module/els-pokgate @ 710a50763):
- daemon/services/pok_gate.py
- tests/unit/services/test_pok_gate_unit.py (129 nodes)
- tests/unit/test_pok_gate_embedded_stream_migration.py (NEW, 17 nodes)

Integration / release:
- .agents/shared/planning/sonic-team/sonic-embedded-stream/HANDOFF.md (this file)
- bump commit (v0.32.83): CHANGELOG.md, daemon/__init__.py, pyproject.toml, tests/test_api.py, uv.lock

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

4) Tests (network-free):
- els-core: 48 + 56 + 4 = 108 (unit pack RESULT: PASS 108 passed, rc=0); wire pack RESULT: PASS (plant RED -> byte-identical restore sha -> GREEN; guard legs m1..m4 RED-then-GREEN); 6 out-of-suite source mutants RED->GREEN: never-logs (8 failed), never-cancels (4 failed), skip-shutdown (5 failed), grace-ignored (1 failed), validation-removed (5 failed), exit-flag-faked (1 failed).
- els-snapshot: NEW 7/7 (wire + param-contract + drop-the-header mutation RED/GREEN + negative pins + SSE-interleaved end-to-end); existing test_snapshot_search_service + test_snapshot_embedding_service 73/73 unchanged.
- els-pokgate: NEW 17 (wire + deadline-fence exact-kwarg pins + timeout/llm_error classifications + M1 shape pins + drop-the-header mutation RED/GREEN + negative pins); test_pok_gate_unit 129, test_pok_gate_tool_unit 74 (+1 base-red), prompt_mutations_scratch 5.
- Integration merged-tree run (by me): 413 passed / 1 failed — the failure is PRE-EXISTING base drift (test_pok_gate_answer_is_in_known_tool_names, 272-vs-281 tool-count pin; re-proven base-red in module/els-core tree which has zero pok/snapshot edits).

## What is UNTESTED

- Real-socket cancellation of a blocked recv THROUGH StreamCancelScope: the vehicle call is proven with a fake-sock chain (shutdown(SHUT_RDWR) called once) and a MockTransport stream (worker exits; never-cancels mutant RED) — not against a live socket. The watchdog's pre-existing real-socket test covers the vehicle at the sweep level only.
- The PRODUCTION singleton path (clean_llm_config injecting the watchdog singleton client) is not exercised inside the cancellation tests — they pass a watchdog-wrapped client explicitly; the injection itself is covered by pre-existing green TestCleanLlmConfigWatchdogInjection.
- Wire pack not re-run by me on the final merged tree (helper bytes unchanged by els-snapshot/els-pokgate; the unit-pack node set 108 was re-run green on the merged tree in the 413-node run).
- FULL repo suite not run (tester owns it).
- Coder-reported pre-existing base drift NOT re-verified by me: 4 x tests/unit/test_maintenancer_agent.py (missing agents/maintenancer/memory.md in base); 3 snapshot broader-importer failures (metrics lane-discipline meta-test comparing git diff to LANE_BASE; test_snapshot_agent_spaces scans agents/; test_snapshot_behavior_spot space mismatch) — none touch changed files.
- Empty-guard globally OFF path (ENSEMBLE_EMPTY_RESPONSE_GUARD=false, non-default): an empty aggregate classifies truncated/unparsable instead of llm_error (both fail-closed; reason differs).
- Live LLM behaviour of the migrated sites (no live call made); tests/integration/test_pok_gate_llm_integration.py deliberately not run (live model, expected-red by design).
- Non-SSE responses (operator streaming OFF) or a non-watchdog caller http_client register no cancel entry -> nothing to cancel -> pre-change abandon behaviour (documented limit).
- The cross-module seam "pok_gate consumes the helper's response_sink" is covered by each module's own tests, not by one end-to-end live call (none made).

## Known risks

- Snapshot sites: total_cap_s=45.0 is now a HARD cap (was between-attempts only) — an in-flight call that today could run 45-600 s and succeed is now cut at 45 s (search falls back to rerank order; trigger-query generation returns [] via its catch-all). Inherent to the helper's hard-cap semantics; no widening.
- Snapshot sites: SDK-level retries dropped (was openai SDK max_retries=2 on top of facade 3/2; now facade 3/2 + sdk_max_retries=0 — helper contract).
- Default cancel_grace_s=2.0 (unchanged) adds <= 2 s to a capped call's return for callers that do not opt out (snapshot sites and the pre-existing memoir/skill callers keep 2.0). pok_gate opts out (0.0).
- pok_gate: `response_id` in the shape/log is now LangChain's aggregated message id (lc_run--...) NOT the provider chatcmpl-... id — diagnostic-only field, key and log kept, commented in code.
- pok_gate: with cancel_grace_s=0.0 the worker may linger through the facade's transient backoff (~7 s) as a daemon thread after the caller returned (the call itself is cancelled; the facade wall == total_cap_s normally stops the retry ladder).
- snapshot_embedding_service::_do_chat_call gained keyword chat_base_url_backup (default None) — failover backup now rides stream_text's llm_config.
- Unit pack: node pin 28 -> 108; the watchdog suite is now a pack TARGET; the PACKS.md row text ("28 nodes") is stale until the tester re-measures. Wire pack unchanged.
- CONTENDING LOCAL-ONLY BRANCHES (not included, not touched, refs verified unchanged at c4e5a805f / a30df7d43 during the lane): feature/snapshot-repair-lane (12 commits; modifies snapshot_search_service.py +355, snapshot_embedding_service.py +57, tests/unit/test_snapshot_search_service.py +320) and feature/v3236-item2-pok-gate (1 commit a30df7d43: daemon/tools/pok.py + 5 lines in tests/unit/services/test_pok_gate_unit.py). Their future rebases WILL conflict in those files. The v3236 branch's `pok_gate_empty_delta_body` refusal is NOT in live — reported, not landed.
- Stage leg used the existing stage-v0.32.82 worktree venv read-only via UV_PROJECT_ENVIRONMENT + UV_NO_SYNC=1 + UV_FROZEN=1 (no uv sync, no .venv created, zero writes to that venv) and a copied frontend/node_modules (lockfile untouched). No write went to the live install beyond the new releases/v0.32.83 stage slot.

## How to verify

```
cd <merged tree>            # e.g. /home/nea/ensemble-src-wt-sonic-embedded-stream
PY=/home/nea/ensemble-src-wt-stage-v0.32.82/.venv/bin/python   # no-sync interpreter
PYTHONPATH=$PWD $PY -m pytest tests/unit/test_embedded_llm_stream.py tests/unit/test_llm_stream_watchdog.py tests/unit/test_skill_embedded_stream_migration.py -q        # 108 (unit pack node set)
PYTHONPATH=$PWD $PY -m pytest tests/unit/test_snapshot_embedded_stream_migration.py tests/unit/test_snapshot_search_service.py tests/unit/test_snapshot_embedding_service.py -q   # 7 + 73
PYTHONPATH=$PWD $PY -m pytest tests/unit/test_pok_gate_embedded_stream_migration.py tests/unit/services/test_pok_gate_unit.py tests/unit/tools/test_pok_gate_tool_unit.py tests/unit/test_pok_gate_prompt_mutations_scratch.py -q  # 17+129+74+5; 1 pre-existing base-red
SONIC_ELS_PACK_PYTHON=$PY bash test/packs/sonic_embedded_llm_stream_unit_test.sh     # RESULT: PASS (108 passed)
SONIC_ELS_PACK_PYTHON=$PY bash test/packs/sonic_embedded_llm_stream_wire_unit_test.sh # RESULT: PASS
grep -n "openai\.OpenAI" daemon/services/snapshot_search_service.py daemon/services/pok_gate.py   # empty
git diff f7149382f..HEAD --stat   # 11 files (+ bump files after the release commit)
```

## Bash-raises used

none

## Complexity self-assessment

medium — same verdict as the §2.5 assessment at plan-open; no override, no handover raised. Split: els-core (helper + watchdog) -> els-snapshot || els-pokgate (disjoint files). One planner-requested follow-up on els-core added `cancel_grace_s` before wave 2 (pok_gate's hard-deadline fence).
