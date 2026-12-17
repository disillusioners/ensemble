# Tool-Pairing / Empty tool_call id — SEAMS AT HEAD (f7149382f)

Lane: `feature/tool-pairing-empty-id` @ worktree `/home/nea/ensemble-src-wt-tool-pairing-empty-id`
HEAD: `f7149382f813725f63fcd339fa36940b70b636d9` (= `origin/latest`), branch `feature/tool-pairing-empty-id`
(created at f7149382f, then `reset: moving to HEAD` — no lane commits yet).
All line numbers below are **worktree HEAD** unless stated otherwise.
Main checkout `/home/nea/ensemble-src` is at `bf4bfde6e720` (STALE — `daemon/graph.py` there is 13,584 lines vs 16,138 at HEAD; **do not** use its line numbers).

## 0. Prior-diagnosis claim ledger

| Claim | Verdict at HEAD |
|---|---|
| Both entries landed in `invalid_tool_calls` | **CONFIRMED as a mechanism** — langchain splits by *JSON-args parse failure*, not by id; an entry with `id:""` and malformed args lands in `invalid_tool_calls`. |
| `should_continue` routes on `tool_calls` only → ToolNode never ran | **CONFIRMED** — graph.py:5033. |
| The heal minted exactly ONE stub for the only non-empty id | **CONFIRMED only for the realistic shape** (`tool_calls=[]`, `invalid_tool_calls=[2]`). For the brief's literal shape (`tool_calls=[{id:""},{id:"call_abc"}]` **and** `invalid_tool_calls=[both]`) the heal mints **TWO** stubs, both `tool_call_id="call_abc"` and both `id="partner-synth-call_abc"` (identical message id → `add_messages` keeps one). |
| wire = 2 declared tool_calls + 1 tool result → MiniMax 400 2013 | **CONFIRMED** — `langchain_openai` emits `invalid_tool_calls` as wire `tool_calls` entries (base.py:338-344). |
| "duplicate tool_call id: " (EMPTY id) 2013 is terminal on arrival | **CONFIRMED** — no such signature exists in `ToolPairingInvalidError.SIGNATURES` → generic `BadRequestError` path, no W2 heal. |
| Line numbers in the brief | **HEAVILY DRIFTED** — see the table in §1. |

---

## 1. Claimed vs actual line numbers (HEAD)

| Item | Claimed | Actual @ HEAD | Verdict |
|---|---|---|---|
| `tool_pairing_history._tc_id_from_entry` | :223-227 | def @ **209**, body **223-227** | CONFIRMED (def line drifted 209) |
| `tool_pairing_history._extract_tool_call_ids` | ~:230 | **230-285** | CONFIRMED |
| `tool_pairing_history._is_partner_synth` | ~:348 | **348-361** | CONFIRMED |
| `tool_pairing_history.validate_and_heal_messages` | ~:385 | **385-744** | CONFIRMED |
| `tool_pairing_history.has_pairing_violations` | ~:747 | **747-862** | CONFIRMED |
| `graph._ensure_tool_result_pairing` (tail guard) | ~:318 | def @ **465** | **DRIFTED** |
| `graph._ensure_full_history_pairing` | ~:468 | def @ **591** | **DRIFTED** |
| `graph` full-heal wiring | ~:3151 / :9102 / :9559 | **3919** / **10789** / **11243** | **DRIFTED** |
| `graph` W2 reactive catch | ~:9122 / :9148 | **10809** / **10835** (+ **11278** / **11290** post-compaction) | **DRIFTED** |
| `graph.should_continue` | :4274-4275 | def @ **5020**, routing **5033-5034** | **DRIFTED** |
| `graph` model-invocation seam | ~:3789-3801 | **10807** (primary), **10865** (W2), **11276** (post-compact), **11305** (post-compact W2), **3930** (pre-terminal repair) | **DRIFTED** |
| `llm_error_classifier.ToolPairingInvalidError` | ~:432 | class @ **435** | DRIFTED (+3) |
| pairing SIGNATURES | ~:470-475 | **473-478** | DRIFTED (+3) |
| `langchain_openai` tool_call_id verbatim | :387-392 | **390** (`message_dict["tool_call_id"] = message.tool_call_id`) | CONFIRMED |

---

## 2. Q1 — `_tc_id_from_entry` and every consumer of tool-call ids

### 2.1 The id extractor collapses falsy ids to `None` — CONFIRMED

`daemon/tool_pairing_history.py:209-227`
```python
209: def _tc_id_from_entry(entry) -> str | None:
...
223:     if isinstance(entry, dict):
224:         tc_id = entry.get("id")
225:         return tc_id if tc_id else None
226:     tc_id = getattr(entry, "id", None)
227:     return tc_id if tc_id else None
```
`id == ""` → `None`. `id == None` → `None`. **Every** downstream consumer inherits this blindness.

### 2.2 Consumer map (id extraction + truthiness guards)

| # | Consumer | File:line (HEAD) | Id source | Truthiness guard | Empty-id entry visible? |
|---|---|---|---|---|---|
| C1 | `_extract_tool_call_ids` (union of `tool_calls` + `invalid_tool_calls`) | `tool_pairing_history.py:230-285` | AIMessage: `tool_calls` loop **270-273**, `invalid_tool_calls` loop **277-280**; ToolMessage: **283-284** | `if tc_id:` @ **272**, **279**; `return [tc_id] if tc_id else []` @ **284** | **INVISIBLE** (dropped at 272/279) |
| C2 | `_extract_invalid_only_ids` | `tool_pairing_history.py:288-312` | `invalid_tool_calls` only, **308-311** | `if tc_id:` @ **310** | **INVISIBLE** |
| C3 | PROBE — `has_pairing_violations` | `tool_pairing_history.py:747-862` | `_extract_tool_call_ids` @ **821**; block TMs @ **828-830** | `if tc_id:` @ **829**; `if not tc_id: continue` @ **847**; `if tc_id` @ **841** | **INVISIBLE** |
| C4 | HEAL — `validate_and_heal_messages` Phase 1 | `tool_pairing_history.py:479-579` | `ai_tc_ids` @ **480**; block TMs @ **490-492**; name map @ **506-515** (`tc.get("id","")` → key `""`); invalid names @ **523-541** | `if tc_id:` @ **491**, **526** | **INVISIBLE** — no stub is ever minted for it |
| C5 | HEAL — Phase 2 block-ownership | `tool_pairing_history.py:620-665` | `last_non_tool_tc_ids` @ **653-656** | `if tc_id and tc_id not in last_non_tool_tc_ids` @ **639** | **INVISIBLE** — an empty-id `ToolMessage` is *kept* (falls to `final_list.append(m)` @ **649**) |
| C6 | HEAL — missing-id computation | `tool_pairing_history.py:542-545` | `missing = [tc_id for tc_id in ai_tc_ids if tc_id not in block_tc_ids]` | — | **INVISIBLE** |
| C7 | STUB factory `_make_synth_tool_message` | `tool_pairing_history.py:315-345` | `ToolMessage(tool_call_id=tc_id, id=f"partner-synth-{tc_id}")` | — | n/a (only ever called with a non-empty id) |
| C8 | TAIL GUARD `_ensure_tool_result_pairing` | `graph.py:465-584` | tail check **508-510** (`getattr(tail,"tool_calls",None)` — `invalid_tool_calls` never read); walk **517-523**; tc ids **548-556** | `if not tc_id: continue` @ **553**; `if tc_id in existing_tool_call_ids` @ **555** | **INVISIBLE** (two ways: empty `tool_calls` list → early return @ 510; empty id → skip @ 553) |
| C9 | DEDUPE `dedupe_incoming_tool_call_ids` (commit boundary, called `graph.py:11737`) | `tool_pairing_history.py:885-995`; guard @ **949-954** | `tc.get("id")` @ **949** | `if not tc_id: new_tool_calls.append(tc); continue` @ **952-954** | **INVISIBLE** — the empty-id call is passed through UNCHANGED |
| C10 | `collect_existing_tool_call_ids` | `tool_pairing_history.py:865-882` | TMs only @ **878-881** | `if tc_id:` @ **880** | **INVISIBLE** |
| C11 | ENQUEUE-SEAM guard `_heal_poisoned_checkpoint_tail` | `services/instance_messaging.py:412-575` | `ai_msg.tool_calls` only @ **539**; ids @ **541-543** | `if not tc_id or tc_id in existing_tool_call_ids: continue` @ **542** | **INVISIBLE** |
| C12 | COMPACTION W3 snap | `compaction.py:1897-1904` → `validate_and_heal_messages` | same as C4/C5 | same | **INVISIBLE** |

**Net: an entry whose id is `""` is INVISIBLE to all 12 consumers.**

### 2.3 Exact trace of the defect history

Two shapes must be separated, because they give different heal outputs.

**Shape A — realistic (matches the prior diagnosis):**
`AIMessage(tool_calls=[], invalid_tool_calls=[{id:"", name, args}, {id:"call_abc", name, args}])` + later messages.

1. **Probe** (`has_pairing_violations`): `_extract_tool_call_ids` → tool_calls loop empty; invalid loop: `""`→None (skipped, **279**), `"call_abc"`→appended ⇒ `ai_tc_ids = ["call_abc"]`.
   - If the adjacent TM block contains `tool_call_id="call_abc"` ⇒ probe returns **False (CLEAN)** — the empty-id call is invisible.
   - If not ⇒ probe returns **True** (violation on `call_abc` only) ⇒ the full heal runs, but the heal can only ever see `call_abc`.
2. **Heal** (`validate_and_heal_messages`): `ai_tc_ids = ["call_abc"]` ⇒ `missing = ["call_abc"]` ⇒ **ONE** stub: `ToolMessage(tool_call_id="call_abc", id="partner-synth-call_abc", text=PARTNER_SYNTH_INVALID_TEXT)` (invalid-only id ⇒ invalid wording, **563-567**). **ZERO stubs for the `""` id.**
3. **Wire**: `langchain_openai/chat_models/base.py:338-344` emits `message.tool_calls` **plus** `message.invalid_tool_calls` as `message_dict["tool_calls"]`. ⇒ **2 declared tool_calls** (one with `id:""`) + **1 tool result** (`call_abc`). The `id:""` call has **no** answer ⇒ gateway 400 / code **2013** “tool call result does not follow tool call”. ✔ matches the prior diagnosis.

**Shape B — the brief's literal bracket** `tool_calls=[{id:""},{id:"call_abc"}]` **and** `invalid_tool_calls=[both]`:
1. Probe: `ai_tc_ids = ["call_abc","call_abc"]` (the id appears in BOTH fields ⇒ **duplicated** in the list — the union does not dedupe).
2. Heal: `missing = ["call_abc","call_abc"]` ⇒ **TWO** stubs, both `tool_call_id="call_abc"` and both `id="partner-synth-call_abc"` ⇒ **identical message ids** (`add_messages` dedups by id ⇒ effectively one survives in the checkpoint; in the LLM-bound list both ride along → duplicate answers for one id).
3. Wire: `tool_calls` (2) + `invalid_tool_calls` (2) = **4** declared tool_calls (ids: `""`, `call_abc`, `""`, `call_abc`) + 1-2 tool results ⇒ 2013 again, and now with duplicate ids too.
   ⇒ The prior diagnosis' “exactly ONE stub” is **DRIFTED** for Shape B.

**Extra defect visible only in Shape B:** `_extract_tool_call_ids` returns a **non-deduplicated** union. `missing` (542-545) is a list, so a repeated id ⇒ repeated stub with a repeated message id.

---

## 3. Q2 — where the `tool_calls` / `invalid_tool_calls` split originates

**Origin = LangChain, not ensemble.**
- `langchain_core/messages/tool.py:349-383` `default_tool_parser(raw_tool_calls)`:
  - `if "function" not in raw_tool_call: continue` (**363-364**) ⇒ a raw call with no `function` key is dropped entirely.
  - `json.loads(function["arguments"])` succeeds ⇒ **valid** `tool_calls` entry, `id=raw_tool_call.get("id")` (**366-373**) — **an empty-string id is accepted here**.
  - `json.JSONDecodeError` ⇒ **invalid** entry, `id=raw_tool_call.get("id")` (**374-382**) — **an empty-string id is accepted here too**; a *missing* id becomes `None`.
  ⇒ **The split is by JSON-args parse failure, NOT by id emptiness.** An `id:""` entry lands in `invalid_tool_calls` only if its args were also unparseable.
- Non-streaming: `langchain_core/messages/ai.py:302-346` `_backwards_compat_tool_calls` (before-validator) calls `default_tool_parser` at **318** and assigns `values["tool_calls"]` / `values["invalid_tool_calls"]` at **321-322**; then normalizes each entry via `create_tool_call` (**327-333**) / `create_invalid_tool_call` (**334-338**).
- Streaming: `ai.py:528-557` re-splits merged `tool_call_chunks`: `parse_partial_json` result that is not a dict ⇒ `invalid_tool_calls` (**552-555**).
- Ensemble never reads `invalid_tool_calls` for ROUTING: the only `invalid_tool_calls` references in `daemon/` are in `tool_pairing_history.py` (pairing only) — `grep` over `daemon/` returns hits in `tool_pairing_history.py` only (**277, 308, 524** + docstrings **141, 211, 219, 234, 257, 261, 290, 335, 500, 501, 516, 550**). `graph.py` contains **zero** `invalid_tool_calls` references.

---

## 4. Q3 — `should_continue` routing

`daemon/graph.py:5020-5171`
```python
5020: def should_continue(state: MessagesState) -> str:
...
5032:     # Normal case: LLM made tool calls
5033:     if getattr(last_message, 'tool_calls', None):
5034:         return "tools"
```
- **CONFIRMED**: routing is on `tool_calls` **only**. `invalid_tool_calls` is never consulted.
- An AIMessage whose calls are all in `invalid_tool_calls` ⇒ `tool_calls == []` ⇒ **falsy** ⇒ **ToolNode does NOT run**.
- Fall-through rows (all keyed on `tool_calls`/`content`, never `invalid_tool_calls`): fresh-compact continuation → `"agent"` (**5037-5038**); thinking-only → `"agent"` (**5091-5098**); `<think>`-only → `"agent"` (**5113-5120**); ghost promise → `"agent"` / `"agent_repair_ghost"` (**5143-5163**); empty-after-tool → `"nudge"` (**5167-5169**); else **`END`** (**5171**).
  ⇒ With Shape A the turn typically ends (`END`) or re-invokes `"agent"` — **either way the AIMessage with the unanswered `id:""` call stays in history and is re-shipped on the next dispatch**, so the 2013 recurs/persists.
- Wrappers preserve this: `create_should_continue` (**5636**, calls `should_continue(state)` @ **5651**), `create_attestation_should_continue` (**6530**, `base_should_continue(state)` @ **6561**), `create_room_completion_should_continue` (**8744**).
- **No ToolNode path answers `invalid_tool_calls`**: LangGraph's `ToolNode` reads only `latest_ai_message.tool_calls` (`langgraph/prebuilt/tool_node.py:1249`); `invalid_tool_calls` is never executed ⇒ no `ToolMessage` is ever produced for an invalid call.
- **ToolNode is NOT wired in this graph as the executor of the AI message's calls** — `from langgraph.prebuilt import ToolNode` is import-only (`graph.py:20`, "kept importable: existing tests patch daemon.graph.ToolNode"); the graph's own tool node is the custom watchover-wrapped node (`graph.py:14320-14380`, `15669-15690`). Either way, only `message.tool_calls` is executed.

---

## 5. Q4 — the model-invocation seam and every invocation site

### 5.1 All ensemble-level model invocation sites (grep `current_llm` in `daemon/graph.py`)

| # | Site | Pre-invoke heal | W2 catch? |
|---|---|---|---|
| I1 | `graph.py:10807` `lambda: current_llm.invoke(full_messages)` — **primary dispatch** (inside `create_agent_node`, def @ **9472**) | W1 full heal @ **10789** | **yes** @ **10809** (heal **10835**, re-invoke **10865**, second failure re-raise **10929**) |
| I2 | `graph.py:10865` — primary W2 heal-once retry | heal @ **10835** | second failure @ **10867** → re-raise @ **10929** |
| I3 | `graph.py:11276` `lambda: current_llm.invoke(compact_messages)` — **post-compaction (CLE) handler** | heal @ **11243** | **yes** @ **11278** (heal **11290**, retry **11305**, re-raise **11369**) |
| I4 | `graph.py:11305` — post-compaction W2 retry | heal @ **11290** | second failure @ **11307** |
| I5 | `graph.py:3930` `lambda: current_llm.invoke(new_full_messages)` — **pre-terminal / symptom-repair re-invoke** (inside `_maybe_pre_terminal_repair`, def @ **3659**, `current_llm` param @ **3672**, payload built @ **3892**) | heal @ **3919** | **NO** — generic `except Exception` @ **3932** swallows `ToolPairingInvalidError` (no heal-once) |

The true HTTP call happens one layer down: `daemon/llm_error_classifier.py:981` `llm_with_tools.invoke(messages, **kwargs)` inside the `classify_llm_errors` wrapper (def @ **962**), which `current_llm` is.

### 5.2 Where the history is finalized before the model is invoked (primary path)

Payload construction in `create_agent_node`:
`full_messages = [SystemMessage(system_prompt)] + list(messages)` @ **9607** → `full_messages.extend(injected_msgs)` @ **10060** → `full_messages.append(report_msg)` @ **10358** → durable-loop rewrite @ **10499** → `await _maybe_repair_loop(...)` @ **10519** → `full_messages = full_messages + injected_report_msgs` @ **10563** → `_reassemble_with_context(...)` @ **10590** → precall-compaction rebuild `full_messages = _precall_outcome.rebuilt_payload` @ **10777-10778** → **W1 HEAL @ 10789** → **INVOKE @ 10807**.

⇒ Between the heal (**10789**) and the invoke (**10807**) **nothing mutates the message list** — only `asyncio.get_running_loop()` + `run_in_executor` (**10804-10808**). No LangChain middleware layer exists in this codebase for the agent model (no `middleware=` on the model; `classify_llm_errors` is a plain `RunnableLambda`).

### 5.3 Candidate single insertion point for a pre-send invariant

**`_ensure_full_history_pairing` (`daemon/graph.py:591-691`)** is the *single* choke point — **all five** invocation sites call it immediately before their invoke (3919, 10789, 10835, 11243, 11290). Its body:
```python
689:     if not messages or not has_pairing_violations(messages):
690:         return ToolPairingHealReport(scanned_count=len(messages) if messages else 0)
...
677:     return validate_and_heal_messages(messages, instance_short=instance_short)
```
(heal call at **677**; def **591**; the probe short-circuit is the only gate). An id-emptiness/duplication check added **inside `has_pairing_violations` (`tool_pairing_history.py:747`) or inside `validate_and_heal_messages` (385)** would therefore run on **every** model invocation path — including the pre-terminal repair path that has no W2 catch.

Secondary insertion points (each is per-site, not global): right after **10789** (primary), **3919** (repair), **11243** (post-compaction).

---

## 6. Q5 — `llm_error_classifier.py` pairing signatures and routing

`daemon/llm_error_classifier.py:435-501`
```python
435: class ToolPairingInvalidError(Exception):
...
473:     SIGNATURES: tuple[str, ...] = (
474:         "tool call result does not follow tool call",
475:         "messages with role 'tool' must be a response to a preceeding message with 'tool_calls'",
476:         "messages with role \"tool\" must be a response to a preceeding message with \"tool_calls\"",
477:         "invalid parameter: messages with role 'tool'",
478:     )
...
489: def _matches_pairing_invalid(msg: str) -> str | None:
497:     lowered = msg.lower()
498:     for sig in ToolPairingInvalidError.SIGNATURES:
499:         if sig.lower() in lowered:
500:             return sig
501:     return None
```
- **4 signatures, verbatim** (as above). Case-insensitive substring match on the **error message string only**.
- **"2013" itself is NOT a signature** — matching is purely on message text; the numeric code `2013` is irrelevant to the classifier (it appears only in docstrings/comments: **437, 996**).
- **"duplicate tool_call id" is NOT a signature ⇒ CONFIRMED terminal-on-arrival**: a gateway body saying `duplicate tool_call id: ` (empty id) never matches ⇒ it falls through to `raise` (**1012**, "Other BadRequestErrors (genuine bugs) — pass through") ⇒ generic non-retryable `BadRequestError` path ⇒ **no W2 heal, no heal-once retry**.
- Routing: `_matches_pairing_invalid(str(e))` @ **1003**; on match → `raise ToolPairingInvalidError(e, _pairing_sig) from e` @ **1010**; the W2 catch is in `graph.py` @ **10809** (primary) and **11278** (post-compaction). I5 (pre-terminal repair) has **no** dedicated catch.
- Semantics: `ToolPairingInvalidError` is **deliberately NOT** in `TRANSIENT_EXCEPTIONS` (docstring **441-445**; enforced by test `tests/integration/test_tool_pairing_original_symptom.py:574-577`) ⇒ tenacity never auto-retries it; the agent-node W2 site owns the single bounded retry. Second failure re-raises → the loud ERROR path (**12305-12328**).

---

## 7. Q6 — pre-send invariants that exist at HEAD

Existing pairing machinery (all of it **id-blind** for empty ids):

| Mechanism | Location | Scope |
|---|---|---|
| Full-history probe + heal (W1) | `graph.py:591-691` → `tool_pairing_history.py:747` / `385` | all 5 invoke sites |
| Tail-only guard | `graph.py:465-584` | 5 call sites: **9273**, **10057**, **10327**, **10561**, **11168** |
| Commit-boundary dup-id re-id (W4) | `graph.py:11737` → `tool_pairing_history.py:885` | new AIMessage only |
| Enqueue-seam tail heal (D1/T6) | `services/instance_messaging.py:412-575` | before `graph.astream` |
| Compaction W3 adjacency snap | `compaction.py:1897-1904` | after `emergency_truncate` pop-loop |
| Compaction group snap | `compaction.py:2096` `_snap_orphan_tool_messages_at_cut` | per-group cut |

**What does NOT exist anywhere in `daemon/`:**
- no check that every emitted `tool_call` id is **non-empty**;
- no check that the **count** of declared tool_calls equals the number of answering `ToolMessage`s in the adjacent block (only *id-set* coverage for non-empty ids);
- no check for **duplicate** ids within one AIMessage (W1(c) explicitly declares count-duplicates "not a violation");
- no pre-send **assertion** (everything is best-effort heal/log, never a refusal).

⇒ **Nothing is enforced pre-send on every invoke** for id non-emptiness, id uniqueness, or call↔result arity.

---

## 8. Q7 — wire serialization (venv, read-only)

venv: `/home/nea/ensemble-src/.venv/lib/python3.13/site-packages/` (python3.13).

**`langchain_openai/chat_models/base.py:388-395` — ToolMessage:**
```python
388:     elif isinstance(message, ToolMessage):
389:         message_dict["role"] = "tool"
390:         message_dict["tool_call_id"] = message.tool_call_id
```
⇒ `tool_call_id` is serialized **verbatim**; no emptiness check, no coercion. **CONFIRMED.**

**`langchain_openai/chat_models/base.py:336-344` — AIMessage (both fields land on the wire):**
```python
338:         if message.tool_calls or message.invalid_tool_calls:
339:             message_dict["tool_calls"] = [
340:                 _lc_tool_call_to_openai_tool_call(tc) for tc in message.tool_calls
341:             ] + [
342:                 _lc_invalid_tool_call_to_openai_tool_call(tc)
343:                 for tc in message.invalid_tool_calls
344:             ]
```
- `_lc_tool_call_to_openai_tool_call` (**3578-3586**): `"id": tool_call["id"]` — verbatim.
- `_lc_invalid_tool_call_to_openai_tool_call` (**3589-3599**): `"id": invalid_tool_call["id"]` — verbatim (may be `""` or `None`).

**Client-side validation:** none. The OpenAI SDK request params are `TypedDict`s (no runtime validation); `langchain_openai` performs no id sanity check; `langchain_core` accepts `id=""` in both `create_tool_call` and `create_invalid_tool_call` (content.py:1318+).
⇒ An `id:""` (or `id:None`) tool_call reaches the gateway **verbatim**, and an unanswered `id:""` call is exactly what produces MiniMax's 400 / code 2013.

**`langchain_core/messages/tool.py:67` — `ToolMessage.tool_call_id: str` is REQUIRED** (validator reads `values["tool_call_id"]` @ **130** ⇒ `KeyError` when missing). ⇒ A stub `ToolMessage` **cannot** be minted for an empty id without giving the stub an empty `tool_call_id` (which the gateway would also reject) — a fix must **remove/re-id the malformed tool_call entry**, not stub it.

---

## 9. Q8 — test inventory

| Path | Content |
|---|---|
| `tests/unit/tool_pairing_history/test_full_history_heal.py` | ~1,630 lines, ~60 tests. Classes: `TestUnansweredToolCallMidHistory` (177), `TestAdjacencyTrap` (292), `TestOrderInvertedToolMessageBeforeIssuer` (390), `TestBlockOwnershipMisplacement` (508), `TestBlockOwnershipProbePin` (697), `TestMultiCallAIMessageBothTcMissing` (737), `TestAdjacentAIMessageTcBackToBack` (777), `TestDuplicateToolCallIdEachHasOwnTM` (820, incl. `test_defensive_dedupe_incoming_collisions_at_commit_boundary` @ 855), `TestHasPairingViolations` (899), `TestBuildNextNonToolAfter` (973), `TestEmergencyTruncateAdjacencySnap` (1029), `TestToolPairingInvalidSignature` (1090 — signature-match pins incl. `test_non_pairing_invalid_params_does_not_match` @ 1116), `TestInvalidToolCallsFirstClassCitizens` (1162 — the round-2 union pins: `test_extract_tool_call_ids_unions_invalid_field_for_aimessage` @ 1186, `..._skips_malformed_invalid_entry` @ 1217, `test_probe_flags_unanswered_invalid_only_aimessage` @ 1275, `test_heal_synthesizes_partner_for_unanswered_invalid_call` @ 1305, `test_mixed_valid_and_invalid_*` @ 1476/1513/1556, `test_invalid_call_with_truly_malformed_args_still_pairs` @ 1598, `test_partner_synth_for_invalid_call_recognized_by_exemption` @ 1620). |
| `tests/unit/tool_pairing_history/test_w2_wiring.py` | W2 wiring pins (mock state class `_MockStateValues` @ 131; `TestW2PrimarySiteWiring` @ 148; harness helpers shared with the integration test). |
| `tests/integration/test_tool_pairing_original_symptom.py` | End-to-end agent-node harness: patches `daemon.graph.has_pairing_violations` (the graph-resolved global, @ 373) to force the W2 path; asserts EXACTLY 1 invoke, `__cause__` chaining, terminal surfacing of `ToolPairingInvalidError`, and `ToolPairingInvalidError not in TRANSIENT_EXCEPTIONS` (@ 574-577). |
| `tests/integration/test_tool_pairing_original_symptom_v2.py` | Same shape, v2: asserts probe-clean/poisoned states around the uuid TM, `has_pairing_violations` outcomes (@ 392/417/458/518/553/623/667). |
| `tests/unit/graph/test_injection_tool_pairing.py` | Tail-guard unit tests (`_TOOL_PAIRING_MAX_TRAVERSAL` @ 86, `_TOOL_PAIRING_PLACEHOLDER_TEXT` @ 87, bounded-walk pin @ 464-482). |
| `tests/unit/test_compaction.py:5523` | compaction ↔ `validate_and_heal_messages` contract pin. |
| `tests/test_language_check.py:774-830` | `create_should_continue` identity/wrapper pins. |
| `tests/integration/test_attestation_c2_both_branches.py:306` | both `create_should_continue` branches exercised. |

**Conventions observed:** tests build histories as literal `AIMessage`/`ToolMessage` lists (no fixture files); they call the helpers **directly** (`has_pairing_violations`, `validate_and_heal_messages`) and via the **graph-resolved globals** (`monkeypatch.setattr("daemon.graph.has_pairing_violations", ...)`); signature pins live in `TestToolPairingInvalidSignature`; the "must not be transient" pin is asserted explicitly. The graph-level integration harness pattern is documented in `tests/integration/test_tool_pairing_original_symptom.py:11-16`.

**Gap:** **no test anywhere** covers an empty / missing `tool_call_id` (or a `tool_calls` ∪ `invalid_tool_calls` id collision). `test_extract_tool_call_ids_skips_malformed_invalid_entry` (@ 1217) pins the *skip* behaviour for a malformed entry — i.e. the current behaviour is **pinned as intended**, which means fixing it requires updating that pin deliberately.

---

## 10. Q9 — `compaction.py` and `services/instance_messaging.py`

**`daemon/compaction.py`**
- **1896-1904** — W3 post-pop adjacency snap inside `emergency_truncate`: `from .tool_pairing_history import validate_and_heal_messages as _validate_and_heal` (**1897**) → `_validate_and_heal(truncated, instance_short="emergency_truncate")` (**1898**) → WARNING log (**1900-1904**). Same blindness: an `id:""` call is never stubbed.
- **1906-1914** — NOTE distinguishing the W3 snap from the 50%-tail floor (@ 1824).
- **2068** `_is_tool_message`, **2096** `_snap_orphan_tool_messages_at_cut` — group-level orphan-TM snap at the cut (referenced from `graph.py:11239` and `11266`).
- **2796-2952 / 3016-3079 / 3200** — the count-based half-tail + A4 pairing snap machinery and its "PAIRING SAFETY" invariant blocks (2013-prevention rationale).

**`daemon/services/instance_messaging.py`**
- **390-410** — D1/T6 header block: the in-graph tail guard "runs at the agent_node drain sites AFTER astream is invoked — too late for the LLM call that the gateway is about to reject"; the seam guard runs **before** `graph.astream` and **prepends** placeholders to `graph_input['messages']`.
- **412-463** `_heal_poisoned_checkpoint_tail` (docstring; `graph_input is None` → early return @ **464-485**, which is the **silent-resume** branch — it explicitly relies on the W1 in-graph guard, see **471-484**).
- **489-509** — checkpoint read + O(1) tail check on `tool_calls` only.
- **511-535** — bounded backward walk (8) + dedupe against existing `tool_call_id`s.
- **536-559** — stub minting: `tc_id = tc.get("id")` (**541**) and **`if not tc_id or tc_id in existing_tool_call_ids: continue` (**542**) ⇒ **empty ids skipped**; stub id `pairing-synth-{tc_id}` (**556**).
- **564-570** — prepend at the HEAD of `graph_input['messages']`.
- **475** — comment pointing at "right before `current_llm.invoke(full_messages)`".

---

## 11. Synthesized defect summary (the actionable shape)

1. **Single root cause of blindness:** `_tc_id_from_entry` (**tool_pairing_history.py:223-227**) maps `""`/`None` → `None`, and all 12 consumers guard on truthiness ⇒ an empty-id tool_call is invisible to probe, heal, tail guard, dedupe, seam guard and compaction snap.
2. **No stub is possible for an empty id** (`ToolMessage.tool_call_id` required, `langchain_core/messages/tool.py:67` + validator @ 130) ⇒ the repair must **drop or re-id the malformed tool_call entry on the AIMessage** before the wire (or the AIMessage's `tool_calls`/`invalid_tool_calls` entry must be stripped).
3. **Router blindness:** `should_continue` (**graph.py:5033**) ignores `invalid_tool_calls`, so an invalid-only AIMessage never reaches ToolNode, and LangGraph's ToolNode (**langgraph/prebuilt/tool_node.py:1249**) would never answer an invalid call anyway.
4. **Classifier gap:** "duplicate tool_call id" is not in `ToolPairingInvalidError.SIGNATURES` (**llm_error_classifier.py:473-478**) ⇒ that 2013 family is terminal on arrival (no W2 heal).
5. **Choke point for a fix:** `_ensure_full_history_pairing` (**graph.py:591-691**) → `has_pairing_violations` (**tool_pairing_history.py:747**) / `validate_and_heal_messages` (**385**) — invoked before **all five** model invocation sites (3930, 10807, 10865, 11276, 11305).
6. **Bonus defect (Shape B):** `_extract_tool_call_ids` returns a **non-deduplicated** union ⇒ duplicate stubs with duplicate message ids (**tool_pairing_history.py:270-281, 542-575**).

## Could NOT verify

- `git status --short` for the worktree — **no bash/exec tool is exposed to this agent**; HEAD was read directly from `.git/worktrees/ensemble-src-wt-tool-pairing-empty-id/HEAD` + `logs/HEAD` (+ `ORIG_HEAD` = `f7149382f`). The reflog shows only "created at f7149382f" and "reset: moving to HEAD" ⇒ no lane commits; a dirty working tree cannot be ruled out from the reflog alone.
- `pyproject.toml` version at HEAD (0.32.82 asserted by the brief) — not read in this pass.
- Whether the **live incident** history really had Shape A (both entries in `invalid_tool_calls`) vs Shape B (id present in both fields): the brief and the diagnosis disagree; the code supports both. The upstream proxy's raw payload was not available.
- The exact MiniMax error body text for the 2013 family (the classifier matches on message text, not the code) — not available offline; only the "duplicate tool_call id: " shape was asserted in the brief.
- Whether a **streaming** deployment path was in play (the chunk-merge split in `ai.py:528-557` differs from the non-streaming split) — the daemon's live streaming config was not checked.
- Whether `create_invalid_tool_call` (langchain_core/messages/content.py) rejects `id=None` at construction — only the `ToolMessage.tool_call_id` requirement was confirmed.
- Runtime behavior was NOT executed (no test runs, no imports) — every statement above is read from source at HEAD.
