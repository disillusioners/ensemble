# langchain-semantics research — tool-pairing-empty-id lane

READ-ONLY research deliverable for the planning lane. Facts only; no decision made.
Lane: worktree `/home/nea/ensemble-src-wt-tool-pairing-empty-id`, branch
`feature/tool-pairing-empty-id`. Library source read from the main checkout's venv
(`.venv`), no installs performed.

## 0. Environment

| Item | Value | Method / ref |
|---|---|---|
| HEAD | `f7149382f813725f63fcd339fa36940b70b636d9` | Derived from `.git` metadata (no git binary in this lane): worktree `.git` file → gitdir `ensemble-src/.git/worktrees/ensemble-src-wt-tool-pairing-empty-id`; its `HEAD` = `ref: refs/heads/feature/tool-pairing-empty-id`; branch ref file carries the sha. Matches `wt.claim.tool-pairing-empty-id.base_sha`. |
| venv used (read-only) | `/home/nea/ensemble-src/.venv` (python3.13/site-packages) | `ls`-equivalent listing; no pip activity |
| langchain-core | **1.2.16** | venv source `langchain_core/version.py:3` (`VERSION = "1.2.16"`) + worktree `uv.lock:973-974` (same pin) |
| langchain-openai | **1.1.10** | worktree `uv.lock:1006-1007` (venv `__init__.py` has no version literal; dist-info dirs not enumerable with the bounded read surface) |
| langgraph | **1.0.9** | worktree `uv.lock:1020-1021` (venv `langgraph/version.py` resolves via importlib.metadata — no literal) |
| openai | **2.24.0** | venv source `openai/_version.py:4` (`__version__ = "2.24.0"`) |
| Worktree pyproject | `version = "0.32.82"` | `pyproject.toml:3`; dep floors: `langgraph>=0.3.0`, `langchain-core>=0.3.14`, `langchain-openai>=0.2.14` (:9-12) |

Main checkout `/home/nea/ensemble-src` is at a different commit (read-surface anchor
`bf4bfde6e720`); all daemon/test line refs below are WORKTREE reads.

## 1. Tool-call parsing — tool_calls vs invalid_tool_calls

### 1a. Entry point (langchain_openai 1.1.10) — CONFIRMED

`_convert_dict_to_message` (`langchain_openai/chat_models/base.py:172-236`). Per raw
tool_call, a try/except splits the two lists — each raw call lands in EXACTLY ONE list:

```python
# base.py:193-202
tool_calls = []
invalid_tool_calls = []
if raw_tool_calls := _dict.get("tool_calls"):
    for raw_tool_call in raw_tool_calls:
        try:
            tool_calls.append(parse_tool_call(raw_tool_call, return_id=True))
        except Exception as e:
            invalid_tool_calls.append(
                make_invalid_tool_call(raw_tool_call, str(e))
            )
```
and both lists flow into `AIMessage(...)` at `base.py:205-212`.

### 1b. `parse_tool_call` (langchain-core 1.2.16) — CONFIRMED

`langchain_core/output_parsers/openai_tools.py:27-78`:

```python
# openai_tools.py:71-78
parsed = {
    "name": raw_tool_call["function"]["name"] or "",
    "args": function_args or {},
}
if return_id:
    parsed["id"] = raw_tool_call.get("id")
    parsed = create_tool_call(**parsed)  # ToolCall TypedDict
return parsed
```

- **id is passed through VERBATIM** (`raw_tool_call.get("id")`, :76): missing → `None`,
  `""` → `""`. **The parser NEVER generates a uuid for a missing/empty id.**
- Name: `function["name"] or ""` (:72) — a present-but-None/empty name is coerced to
  `""` and the entry STAYS a valid `tool_calls` member.
- Args: empty/None arguments tolerated → `{}` (:58-60); unparsable JSON raises
  `OutputParserException` (:62-70) → routed to `invalid_tool_calls`.

### 1c. Exact invalid conditions — CONFIRMED (code-read)

An entry becomes `invalid_tool_calls` ONLY when `parse_tool_call` raises:
- **unparsable arguments JSON** (`OutputParserException`, openai_tools.py:64-70);
- **missing `"function"` subkeys** — `raw_tool_call["function"]["arguments"]` (:51) /
  `["name"]` (:72) raise `KeyError`. Edge: `make_invalid_tool_call` re-accesses
  `raw["function"]["name"]` (:95), so a missing `name` key raises KeyError INSIDE the
  except-handler and propagates out of `_convert_dict_to_message` (uncaught).
- An entry with NO `"function"` key: `parse_tool_call` returns `None` (:48-49) and
  `base.py:198` appends that None into `tool_calls` — a latent quirk (pydantic would
  reject `None` as a `ToolCall`); not the phantom shape, flagged for awareness.

**NOT invalid (CONFIRMED): empty-string id, missing id (→ None), empty/None name.**
There is no id validation anywhere in the parse path.

### 1d. `make_invalid_tool_call` + the `error` field — CONFIRMED

`langchain_core/output_parsers/openai_tools.py:81-99`:

```python
return invalid_tool_call(
    name=raw_tool_call["function"]["name"],
    args=raw_tool_call["function"]["arguments"],   # RAW string, not parsed
    id=raw_tool_call.get("id"),                    # verbatim
    error=error_msg,
)
```
`error` carries `str(e)` of the parse exception (`base.py:201`) — for the args case it
is the full "Function {name} arguments: … are not valid JSON. Received JSONDecodeError
…" message. `InvalidToolCall` TypedDict (langchain_core/messages/content.py:336-369):
`id: str|None`, `name: str|None`, `args: str|None`, `error: str|None`,
`type: Literal["invalid_tool_call"]`.
(The generic `default_tool_parser` at langchain_core/messages/tool.py:349-383 builds
invalids with `error=None` (:374-382) and SKIPS function-less entries entirely;
langchain_openai does NOT use it — it imports `parse_tool_call`, base.py:98.)

### 1e. Streaming — CONFIRMED (delta path)

`_convert_delta_to_message_chunk` (base.py:415-428) keeps `rtc.get("id")` verbatim into
`tool_call_chunks`; `AIMessageChunk.tool_call_chunks` field at
langchain_core/messages/ai.py:422, backwards-compat validator `ai.py:304`. No id
generation on the delta path either.

## 2. ToolNode (langgraph 1.0.9) + ensemble wiring

### 2a. invalid_tool_calls are invisible to ToolNode — CONFIRMED

`grep invalid_tool_calls` across the installed `langgraph` package → **0 matches**.
ToolNode reads ONLY the latest AI message's `tool_calls`:

```python
# langgraph/prebuilt/tool_node.py:1241-1250
try:
    latest_ai_message = next(
        m for m in reversed(messages) if isinstance(m, AIMessage)
    )
except StopIteration:
    ...
tool_calls = list(latest_ai_message.tool_calls)
return tool_calls, input_type
```
Invalid tool_calls are silently ignored (never executed, no ToolMessage minted by
ToolNode); **no flag controls this — none exists.**

### 2b. ToolMessage ids are minted verbatim — CONFIRMED

Every ToolNode error/execution path uses `tool_call_id=call["id"]` verbatim —
handled-exception ToolMessage (:974-979), unknown-name `_validate_tool_call`
(:1252-1263, template `INVALID_TOOL_NAME_ERROR_TEMPLATE` :104), cache hit (:268).
An empty-string id would produce `ToolMessage(tool_call_id="")` with zero validation.

### 2c. Ensemble graph — CONFIRMED

- `should_continue` (worktree `daemon/graph.py:5020-5034`) routes on tool_calls ONLY:

```python
# daemon/graph.py:5029-5034
messages = state["messages"]
last_message = messages[-1]
# Normal case: LLM made tool calls
if getattr(last_message, 'tool_calls', None):
    return "tools"
```
  `invalid_tool_calls` never influence routing. An AIMessage carrying tool_calls (even
  with an `""` id inside) routes to `"tools"`.
- The tools node is `wrapped_tools_node` (`daemon/services/long_tool_nudge.py:752-776`):
  instantiates the **bare `ToolNode(tools, handle_tool_errors=True)`** (:774-776) and
  delegates; it reads `last_ai.tool_calls` only (:790-798; "should_continue routers make
  this unreachable" :796-797). Registered at `daemon/graph.py:15686`
  (`wrapped_tools_node(tools, registry=LONG_TOOL_REGISTRY)`).

## 3. Serialization to the OpenAI wire

### 3a. AIMessage → wire tool_calls — CONFIRMED (invalid calls ARE emitted)

`_convert_message_to_dict` (base.py:320-399): when EITHER list is non-empty, the wire
`tool_calls` array = valid calls FIRST, then invalid calls appended:

```python
# base.py:338-344
if message.tool_calls or message.invalid_tool_calls:
    message_dict["tool_calls"] = [
        _lc_tool_call_to_openai_tool_call(tc) for tc in message.tool_calls
    ] + [
        _lc_invalid_tool_call_to_openai_tool_call(tc)
        for tc in message.invalid_tool_calls
    ]
```

Converters (base.py:3578-3599) — **id verbatim, NO filtering of empty/None ids**:

```python
# base.py:3578-3586
def _lc_tool_call_to_openai_tool_call(tool_call: ToolCall) -> dict:
    return {
        "type": "function",
        "id": tool_call["id"],
        "function": {
            "name": tool_call["name"],
            "arguments": json.dumps(tool_call["args"], ensure_ascii=False),
        },
    }
```
invalid variant (:3589-3599): same shape, `arguments` = the RAW args string.
Legacy `additional_kwargs["tool_calls"]` path only fires when BOTH parsed lists are
empty (:345-351, filtered to `{id,type,function}`). With tool_calls present, content
`""` is nulled (:358-360).

### 3b. ToolMessage → wire — CONFIRMED

```python
# base.py:388-395
elif isinstance(message, ToolMessage):
    message_dict["role"] = "tool"
    message_dict["tool_call_id"] = message.tool_call_id
    ...
    supported_props = {"content", "role", "tool_call_id"}
    message_dict = {k: v for k, v in message_dict.items() if k in supported_props}
```
`tool_call_id` verbatim; note `name` is NOT sent (filtered out). Message-level
`BaseMessage.id` is never serialized to the wire (also documented in-repo:
worktree `daemon/graph.py:10152-10156`).

### 3c. Client-side id validation — NOT FOUND (i.e., none exists)

`grep duplicate` across installed langchain_openai → 0 matches. No empty/duplicate-id
validation in the conversion path (read in full above) or in the SDK param types:
- `ChatCompletionMessageFunctionToolCallParam` (openai 2.24.0,
  `openai/types/chat/chat_completion_message_function_tool_call_param.py:25-34`):
  `id: Required[str]` — required to be PRESENT; `""` is a valid `str`; no min-length /
  pattern constraint. `function.name` / `function.arguments`: `Required[str]`.
- `ChatCompletionToolMessageParam`
  (`openai/types/chat/chat_completion_tool_message_param.py:13-21`):
  `tool_call_id: Required[str]` — same: present-and-str, `""` accepted client-side.
- These are Stainless-generated TypedDicts; nothing client-side inspects id semantics.
  The SDK/httpx layer WILL transmit `""` ids; any rejection is server-side (gateway).

## 4. Sanitization seams in the library API

- **`AIMessage` is mutable** (plain pydantic v2 fields, ai.py:170-174). Assignment works
  — proven in-repo: `daemon/tool_pairing_history.py:981`
  `new_ai_message.tool_calls = new_tool_calls` (try/except-guarded), and compaction
  mutates `msg.content` in place (`daemon/compaction.py:1950-1958`).
- **No `remove_tool_calls`/strip helper exists** in installed langchain_core (grep
  `def remove_` → only callbacks/runnable-graph helpers). NOT FOUND.
- **`add_messages`** (langgraph/graph/message.py:60-244):
  - coerces via `convert_to_messages` + `message_chunk_to_message` (:194-201);
  - mints message-level ids when None: `m.id = str(uuid.uuid4())` (:203-208) — message
    id, NOT tool_call ids;
  - upsert-by-id: same id → REPLACE (:219-225); `RemoveMessage(id)` → removes
    (:221-222); `RemoveMessage(REMOVE_ALL_MESSAGES)` → wipes, keeping right-side tail
    (:209-213); removing a nonexistent id → `ValueError` (:227-230).
- **`ToolMessage.tool_call_id` is REQUIRED** (`langchain_core/messages/tool.py:67-68`):
  `tool_call_id: str` with a `coerce_args` validator that stringifies UUID/int/float
  (:130-133); `""` stays `""`; missing → pydantic ValidationError at construction
  (no default).
- **Rewrite-history = copy-with-modified-tool_calls is a supported, in-repo pattern**:
  dict spread `{**tc, "id": new_id}` (tool_pairing_history.py:964) or
  `tc.model_copy(update={"id": new_id})` (:967). Fields that MUST survive a rewrite:
  message `.id` (the add_messages upsert key — losing it turns replace into append),
  `tool_calls[].id` (the pairing key; renamed ids must propagate to the future
  ToolMessage — documented at tool_pairing_history.py:913-918), `additional_kwargs`
  (reasoning_content echo — ensemble's `_create_chat_result` override,
  graph.py:4311-4323), `response_metadata`/`usage_metadata` (carried, not wire-sent).

## 5. Facts for option (a) — "answer the empty-id call"

- The only client-side shape that pairs with a declared `"id": ""` tool_call is
  `ToolMessage(tool_call_id="")`; on the wire that becomes
  `{"role":"tool","tool_call_id":""}` (verbatim, base.py:390) against
  `{"tool_calls":[{"type":"function","id":"","function":{…}}]}` (verbatim, base.py:3581).
- **The openai SDK 2.24.0 accepts `""`**: `Required[str]` has no emptiness constraint
  (§3c) — the request is SENT; the library/SDK/httpx layer will not refuse it. Any
  400 (e.g. MiniMax 2013-family) would be a SERVER decision, unverifiable from
  site-packages.
- Ensemble-side today, every minting path REFUSES falsy ids, so nothing answers `""`:
  - tail guard: `daemon/graph.py:552-554` —
    ```python
    tc_id = tc.get("id") if isinstance(tc, dict) else None
    if not tc_id:
        continue
    ```
  - probe/id-extraction: `_tc_id_from_entry` (`daemon/tool_pairing_history.py:223-227`)
    `return tc_id if tc_id else None`, consumed with `if tc_id:` by
    `_extract_tool_call_ids` (:267-284, unions tool_calls + invalid_tool_calls) — an
    `""` id contributes NOTHING to probe/heal/ownership tracking;
  - W4 dedupe: `tool_pairing_history.py:949-954` keeps falsy-id entries UNRENAMED.
  Net effect (matches the observed wire): heal mints ONE stub for the only non-empty
  id; the `""` call is invisible → 2 declared tool_calls, 1 result → 400 2013.

## 6. Facts for option (b) — ensemble ingestion seams (all worktree-verified)

- **agent_node closure**: `daemon/graph.py:9605` (`async def agent_node`);
  `full_messages` built at :9607; user-injection drain :9942-9980 (pairing
  accumulators `pairing_synthesized_msgs` :9973, `pairing_remove_sentinels` :9980);
  95% precall compaction :10762-10778; **W1 full-history heal :10789-10800**;
  **LLM invoke :10805-10808** (`current_llm.invoke(full_messages)` via executor);
  **W2 reactive catch :10809-10844** (heal + ONE re-invoke; second failure reraises);
  post-compaction heal :11243/:11290; revive/silent-resume pre-heal :3919.
- **The AIMessage enters state/history via the C2 return**: W4 commit-boundary dedupe
  (:11736-11739 `dedupe_incoming_tool_call_ids(response, messages)`), then assembly
  :11767-11796:

```python
# daemon/graph.py:11767-11783 (one of three arms)
outgoing = [
    *pairing_remove_sentinels,
    *_repair_channel,
    *_kept_pairing,
    *injected_msgs,
    *injected_report_msgs,
    response,            # the model's AIMessage rides LAST
]
...
# :11819-11822
return_value: dict[str, Any] = {
    **watchover_state_reset,
    'messages': outgoing,
}
```
- **How the existing heal rewrites persisted messages** (`daemon/tool_pairing_history.py`):
  - probe `has_pairing_violations` (:747+) is O(n), non-mutating; full
    `validate_and_heal_messages` MUTATES the list in place (:729-731
    `messages.clear(); messages.extend(final_list)`) and returns
    `ToolPairingHealReport` (:162-206: `synthesized`, `removed_orphan_indices`,
    `removed_duplicate_indices`, `removed_message_ids`, `scanned_count`).
  - persistence rides the C2 return: synthesized `ToolMessage`s are APPENDED to the
    `'messages'` channel with DETERMINISTIC ids — `pairing-synth-{tc_id}`
    (graph.py:558-572) / `partner-synth-{tc_id}` (tool_pairing_history.py:135-159) — so
    `add_messages` upserts (replaces) instead of duplicating on re-heal;
  - removals = **`RemoveMessage(id=...)` sentinels** threaded into the C2 return
    (graph.py:10797-10800, :10841-10844; report contract :192-197);
  - id-LESS orphans are removed payload-only with NO sentinel (known perpetual
    re-heal cost, documented :700-727).
- **Compaction seam** (the other post-AIMessage, pre-checkpoint rewriter):
  `_build_last_effort_replacement` (`daemon/compaction.py:2161-2281`) — replacement
  channel value = `RemoveMessage(id=<drop_id>)` per dropped message + notice
  HumanMessage + retained tail re-id'd `last-effort-<uuid>`;
  `make_remove_all_sentinel` (:304-320, `RemoveMessage(id=REMOVE_ALL_MESSAGES)`);
  the orphaned-ToolMessage-tail 2013 shape is pinned at :2636-2661 (kept>=0 amendment).

## 7. MiniMax-2013-family literal strings + classifier style (worktree-verified)

### 7a. Classifier signatures — `daemon/llm_error_classifier.py:473-478` (source of truth)

```python
# llm_error_classifier.py:473-478
SIGNATURES: tuple[str, ...] = (
    "tool call result does not follow tool call",
    "messages with role 'tool' must be a response to a preceeding message with 'tool_calls'",
    "messages with role \"tool\" must be a response to a preceeding message with \"tool_calls\"",
    "invalid parameter: messages with role 'tool'",
)
```
(Note the verbatim misspelling "preceeding" — must be preserved.)

### 7b. Matching style — CONFIRMED: lowercased SUBSTRING containment, NOT regex

```python
# llm_error_classifier.py:495-501  (_matches_pairing_invalid)
for sig in ToolPairingInvalidError.SIGNATURES:
    if sig.lower() in lowered:
        return sig
return None
```
`lowered = msg.lower()` (:497); tuple order = precedence (first match wins); returns
the SIGNATURE string. `ToolPairingInvalidError` (:435-486) wraps the original
`BadRequestError` (`.original`), is NOT in TRANSIENT_EXCEPTIONS — W2 owns the one-shot
retry (graph.py:10809-10844). Docstring rule (:454-458): new patterns MUST ship with an
end-to-end test.

### 7c. Recorded literal strings (exact, with refs)

| Literal | Ref(s) |
|---|---|
| `openai: invalid params, tool call result does not follow tool call (2013)` | tests/unit/tool_pairing_history/test_w2_wiring.py:75; tests/unit/tool_pairing_history/test_full_history_heal.py:1101-1105; tests/unit/test_llm_error_classifier.py:1208, :1650; tests/integration/test_tool_pairing_original_symptom.py:87; daemon/config.py:2269 |
| `tool call result does not follow tool call` (bare canonical sig) | llm_error_classifier.py:474; test_full_history_heal.py:1105 asserts the match |
| `messages with role 'tool' must be a response to a preceeding message with 'tool_calls'` | llm_error_classifier.py:475, :461-462; test_full_history_heal.py:1110-1112; tests/integration/test_tool_pairing_original_symptom.py:247 (+ _v2.py:299) |
| `invalid parameter: messages with role 'tool'` | llm_error_classifier.py:477, :466-467 |
| `2013 - Invalid request: an AIMessage with tool_calls must be followed by tool messages for every tool_call id before any other message kind` | TEST-AUTHORED gateway MIMIC (not a provider literal): tests/unit/services/test_d1_seam_langgraph_2013_mimic.py:47-51 |
| config disjoint guard corpus | daemon/config.py:2257-2283 — `_validate_usage_limit_disjoint_from_bad_params` pins `bad_params_shape = "invalid params, tool call result does not follow tool call (2013)"` and REFUSES any `usage_limit_patterns` entry that substring-matches it (lowercased containment both ways) |
| comment-only mentions | daemon/compaction.py:2108-2109 ("textbook 2013 failure: the next invoke reads ``tool call result does not follow tool call``"); daemon/graph.py:400; tests/unit/graph/test_injection_tool_pairing.py:8 |

### 7d. NOT FOUND in the worktree (grep daemon + tests → zero hits)

- `duplicate tool_call id` (as an error literal) — only historical PROSE
  ("the originally-cited \"duplicate tool_call_id…\"", graph.py:11695 and
  tool_pairing_history.py docstrings).
- `tool id() not found` / `tool result's tool id` — none.
- `tool call id is invalid` — none.
- MiniMax appears ONLY as model/wallet names (daemon/config.py:8502-8503
  "MiniMax-M3.1-Flash"/"MiniMax", :8571 "vision-minimax") and thinking-format notes
  (daemon/plugin_subsystem/opendesign/generate.py:29, :771) — NO MiniMax error-string
  corpus exists in the repo. New sibling signatures (duplicate-id / unknown-id family)
  would be the FIRST of their kind; they must follow the lowercase-substring style,
  ship with end-to-end tests (classifier docstring rule), and stay disjoint from the
  usage-limit pattern set (config.py:2261-2267).

## Could NOT verify

- `git rev-parse HEAD` via the git binary — derived from `.git` files instead (sha
  matches the worktree claim KV).
- dist-info directory names for langchain-openai/langgraph in the venv (glob cannot
  match directories and site-packages walks hit the read-surface caps/timeouts);
  langchain-openai 1.1.10 and langgraph 1.0.9 are therefore uv.lock pins (worktree),
  while langchain-core 1.2.16 and openai 2.24.0 are venv-source-CONFIRMED.
- AIMessageChunk aggregation internals (how merged `tool_call_chunks` populate the
  final `tool_calls`, ai.py:304/:422 region) — the delta-side id pass-through IS
  verified (base.py:415-428); the chunk→call derivation was not line-read.
- Runtime effect of the `base.py:198` None-append quirk (function-less raw tool_call)
  — code-read inference only; nothing was executed in this lane.
- MiniMax/gateway server-side acceptance of `""` ids — server behavior is outside
  library scope; no gateway code exists in this repo (only the test mimic above).
- `has_pairing_violations` empty-id handling verified only indirectly via
  `_tc_id_from_entry` / `_extract_tool_call_ids` (both falsy-guarded); the adjacency
  loop body (:816+) was not fully read.
