# Architecture Recommendation: Token Cost Optimization & Reduction

**Date:** 2026-11-29  
**Status:** Proposed — Pending Review  
**Author:** Architect Agent  
**Worktree:** `<planning-worktree>`  
**Branch:** `planning/token-cost-optimization`  
**Base:** `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` (`origin/latest`)  
**Companion Documents:**
- `plan-overview.md` (roadmap, phased tasks, quick wins)
- `investigation.md` (empirical measurements, telemetry, code citations)
- `approach-comparison.md` (5-axis comparative evaluation)

---

## 1. Executive Architectural Summary

### 1.1 The Problem Space
The agents-ensemble daemon exhibits structural token inflation across four independent execution surfaces:
1. **Tool Schema Bloat:** Monolithic serialization of all available tools via `convert_to_openai_tool` into the LLM request. Tools such as `spawn_instance` (3,095 tokens) and `send_message` (2,524 tokens) alone consume 5,619 tokens (~22–30% of the entire tool budget across roles) because internal engineering notes, incident postmortems, ASCII state-machine diagrams, and examples are stored in function docstrings. Roles carry 19k–25k schema tokens across 65–108 tools (up to ~40k with MCP) on *every single turn*.
   - *QW1 Docstring Slimming Math:* Docstrings alone measure 16,090–18,423 characters (~4,021–4,606 tokens). The remainder up to 5,619 tokens is model-facing parameter `Field(description=)` text, which is preserved. Target = docstring-only slimming saving **$\ge 3,800$ tokens** via the `_full_doc_` repository swap pattern (`ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` cleanly swaps `__doc__` and `_full_doc_` at schema assembly time with zero source surgery).
2. **Context Injection Bloat:** Uncapped `Project Blueprint` injection (measured, Phase 1a amendment: **6,905 tok o200k_base / 6,864 tok cl100k_base**, persistent — re-paid every turn) injected verbatim into 51 receivers in blueprint-active projects (55 `meta.json` − 2 `_`-prefixed template dirs − 2 opt-outs) (only 2 agents opt out via `blueprint_inactive: true` — `kb-writer` and `blueprinter` — across the 57 defined roles; historically measured on a 24-role active deployment roster). This is compounded by an escape hatch in `context_messages.py:1286` (`or dropped == len(variable_keys)`) that allows all 11 allowlisted project metadata keys to completely bypass the 16,384-char section cap.
3. **Command Output Truncation Defect:** `daemon/tools/bash.py:1818` enforces a blunt `content[:150000]` front-slicing cap that discards the **tail** where test summaries, failure counts, and exit codes live, while `proc_logs` allows up to 5,000 lines (~100,000 tokens) with zero domain compaction. Similar front-slicing slices exist in `daemon/compaction.py` emergency truncation paths (:1755, :1798, :1810, :1958, :1976).
4. **Un-Instrumented Caching & History Residue:** Provider prompt caching (Anthropic `cache_control` / OpenAI prefix matching) is un-instrumented; dynamic microsecond timestamps and UUIDs in the system prompt invalidate prefix caching; `ToolMessage` outputs accumulate verbatim across turns (5k–50k tokens/session); and repeated tiktoken encoding of 75+ messages on every turn in `daemon/loader.py:1243` blocks CPU (recorded benchmarks: 637 ms / 150 msgs, 845 ms / 510 msgs; 122.9 ms / 75 msgs on an unverified local probe).

### 1.2 End-State Token Budget Ledger
The architecture delivers a **four-seam token-budget enforcement pipeline**, entirely in pure Python, behind granular kill switches with zero host-binary prerequisites:

| Surface | Baseline (Today) | Projected (End-State) | Reduction | Mechanism |
|---|---|---|---|---|
| **Persistent Context** (per agent) | ~19,696 tokens | ~9,260 tokens | **~53%** (~10,436 tok delta) | Progressive disclosure (P3: 6,240 $\to$ 900 — **6,240 is an ESTIMATE**, superseded by the measured 6,905 tok o200k_base / 6,864 tok cl100k_base full block; see phase1a-plan.md) + metadata absolute cap (P1: 4,096 $\to$ 1,500) + turn-1 skill dedup (2,500 $\to$ 0) |
| **Tool Schemas** (Leader, 105 tools) | 24,093 tokens | ~4,500 tokens | **81.3%** | Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry): 12 core tools bound + dynamic dispatcher |
| **Tool Schemas** (Wanderer + MCP) | ~40,000 tokens | ~4,500 tokens | **~89%** (~80% aggregate; 81.3% on leader, 82.4% on wanderer) | 73+ MCP tools routed via `execute_tool(name, args)` |
| **Command Output** (Heavy test/build) | ~37,500 tokens (150k chars) | ~5,600–13,100 tokens | **65–85% — PARTLY SUPPORTED (pytest) / REFUTED (git)** (measured, per family): pytest **~60–85 %** · pytest `--collect-only` **~100 % of the node-list payload** (≈39 % of corpus tokens) · git diff **~3 % ONLY** (the `del` payload is 88.5 % of the family and IS the change) · grep **~4 %** without a per-file cap · ls/find **NO MEASURED BASIS** · git status/log **UNMEASURED** (zero corpus files). **Every figure is CORPUS-RELATIVE (a test-runner corpus), NOT fleet-relative.** Restatement + receipts: **phase1b-plan.md §1.2 / §1.5 / §8** | Domain-keyed heuristic state machine + unconditional tail net (`head 15k + tail 12k`); the **domain compactor runs BEFORE the tail net** (phase1b-plan.md §5.1) |
| **proc_logs Output** (Worst-case) | ~100,000 tokens (5,000 lines) | ~7,500 tokens | **~92%** | Tail-preserving line cap + ANSI stripping + domain compactor |
| **Historical ToolMessages** | 5,000–50,000 tokens/session | Target: ~250 tokens (stubbed) | **~95%** | Read-time content stubbing ($N \ge 2$ turns), preserving `tool_call_id` pairing |
| **Token Counting CPU Latency** | 637 ms / 150 msgs (845 ms / 510 msgs; 122.9 ms / 75 msgs probe) | Target: < 10 ms | **> 12×** | Message-content blake2b memoization (`ENSEMBLE_TOKEN_COUNT_MEMOIZE`) |
| **Prompt Cache Hit-Rate** | 0% (un-instrumented) | Target: > 75% multi-turn | **Significant $** | 3 Anthropic `cache_control` breakpoints + Turn Runtime dynamic field isolation |

*Persistent Context Reconciliation:* Baseline = 6,240 (blueprint — **ESTIMATE**, superseded by the measured 6,905 tok o200k_base / 6,864 tok cl100k_base; see phase1a-plan.md) + 4,096 (metadata) + 2,500 (turn-1 duplicate) + 6,860 (base context: project, shared context, skills base) = 19,696 tokens. Projected = 900 (blueprint index) + 1,500 (capped metadata) + 0 (deduped skills) + 6,860 (base context) = 9,260 tokens. Net reduction: $(19,696 - 9,260) / 19,696 = 52.99\% \approx 53\%$ (a delta of ~10,436 tokens).

```
                              THE FOUR-SEAM TOKEN BUDGET PIPELINE
                              
  [ 1. Tool Registry Seam ]       [ 2. Context Injection Seam ]       [ 3. Command Output Seam ]       [ 4. History Compaction Seam ]
  daemon/tools/_tier_registry.py  daemon/services/context_messages    daemon/tools/_output_compactor   daemon/graph.py & loader.py
  ┌────────────────────────────┐  ┌────────────────────────────────┐  ┌────────────────────────────┐   ┌────────────────────────────┐
  │ Tier 1: Bound (10-15 tools)│  │ Stable Prefix:                 │  │ stdout/stderr Raw Capture  │   │ Read-Time Stubbing (N>=2): │
  │   - bash, filesystem,      │  │   - project / scope-guide      │  │            │               │   │   - [Tool output compacted:│
  │     read/write/edit_file   │  │   - shared_meta_kv             │  │            ▼               │   │     bash returned 37k chars│
  │   - execute_tool (router)  │  │   - POK                        │  │ ANSI Strip (CSI/OSC regex) │   │     Exit code: 0]          │
  │   - tool_help (extended)   │  │   - shared_context (RAG)       │  │            │               │   │   - tool_call_id PRESERVED │
  │ Tier 2: Routed (73+ tools) │  │   - auto_load_skills           │  │            ▼               │   ├────────────────────────────┤
  │   - MCP tools, specialized │  │   - blueprint index (once/inst)│  │ Domain State Machine:      │   │ Prompt Caching (3 BP):     │
  │   - On-demand dispatch     │  │ ─── BP3 CACHE BREAKPOINT ──────│  │   - pytest pass / fail     │   │   - BP1: Tools tail        │
  │ Telemetry Re-ranking:      │  │ Dynamic Context:               │  │   - git diff / status / log│   │   - BP2: Persona tail      │
  │   - Deterministic policy   │  │   - skills BM25 (deduped)      │  │   - ls / find / grep       │   │   - BP3: Stable context    │
  │   - Hysteresis 7d / 20%    │  │   - memoir & room messages     │  │            │               │   │   - Turn Runtime isolated  │
  │ Schema: 24k -> 4.5k (81.3%)│  │   - Turn Runtime (isolated)    │  │            ▼               │   ├────────────────────────────┤
  │                            │  │ Cap: 16,384 absolute (P1)      │  │ Tail Net: head 15k+tail 12k│   │ Token Memoization:         │
  │                            │  │ Context: 19.7k -> 9.3k (53%)   │  │ Output: 37.5k -> ~7k (80%) │   │   - 637ms/122.9ms -> <10ms │
  └────────────────────────────┘  └────────────────────────────────┘  └────────────────────────────┘   └────────────────────────────┘
```

---

## 2. Focus Area 1: Layer-2 Dynamic Tool Dispatcher (Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry))

### 2.1 Structural Architecture
The Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry) replaces monolithic per-role schema binding with a hybrid hierarchy:
- **Tier 1 (Directly Bound):** 10–15 core tools bound directly as full OpenAI tool schemas.
- **Tier 2 (Dynamically Routed):** 73+ extended tools (all MCP tools, specialized lifecycle tools, domain tools) un-bound from the initial LLM prompt and routed on-demand via a single universal dispatcher tool: `execute_tool(name, args)` complemented by discovery via the extended `tool_help(tool_name=None, category=None)` tool.

The tier assignment logic lives in a new pure-Python module: `daemon/tools/_tier_registry.py`.

```
                    ┌────────────────────────────────────────────────────────┐
                    │                      LLM Request                       │
                    │  Tools Array: Tier-1 Tools (12) + execute_tool + help  │
                    └──────────────────────────┬─────────────────────────────┘
                                               │
                       ┌───────────────────────┴───────────────────────┐
                       │                                               │
                       ▼ Direct Call                                   ▼ Routed Call
        ┌─────────────────────────────┐                 ┌─────────────────────────────┐
        │   Tier-1 Bound Tool Exec    │                 │    execute_tool(name, args) │
        │  (e.g., bash, read_file)    │                 │   (e.g., name="mcp_query")  │
        └──────────────┬──────────────┘                 └──────────────┬──────────────┘
                       │                                               │
                       │                                               ▼
                       │                                ┌─────────────────────────────┐
                       │                                │  _tier_registry Resolution: │
                       │                                │  1. Check tool_index        │
                       │                                │  2. Fail-closed auth gate   │
                       │                                │  3. Parse args (JSON string)│
                       │                                │  4. Invoke StructuredTool   │
                       │                                │  5. Record inner tool name  │
                       │                                └──────────────┬──────────────┘
                       │                                               │
                       ▼                                               ▼
        ┌─────────────────────────────────────────────────────────────────────────────┐
        │                         Tool Execution / Graph Flow                         │
        │           - Returns byte-identical result string                            │
        │           - Emits telemetry to tool-usage-metrics-p1 sink                   │
        │           - Catches all exceptions (never raises into LangGraph)            │
        └─────────────────────────────────────────────────────────────────────────────┘
```

#### Data Model (`daemon/tools/_tier_registry.py`)
```python
from dataclasses import dataclass
from typing import frozenset

@dataclass(frozen=True)
class TierAssignment:
    agent_id: str
    version_tag: str | None
    tier1: frozenset[str]          # Directly bound tool names
    tier2: frozenset[str]          # Dynamically routed tool names
    data_days: int                 # Telemetry history depth (0-7+)
    computed_at: str               # ISO timestamp
    shadow: bool                   # True if shadow-mode logging only
```

### 2.2 Seam Integrations
1. **`daemon/tools/instance.py::create_instance_tools`:**
   - *Current:* Resolves `allowed_tools` from `resolve_tool_filter` and instantiates/binds every allowed tool into the instance tool set.
   - *After:* Passes `allowed_tools` to `_tier_registry.get_assignment(agent_id, version_tag, allowed_tools)`. If `ENSEMBLE_TWO_TIER_REGISTRY=1`, returns instances for `tier1 ∪ {execute_tool, tool_help}`. If `shadow` or `0`, binds all tools but logs routed candidate invocations.
2. **`daemon/tools/_schema_registry.py`:**
   - *Current:* `openai_tool_payloads()` caches payloads per tool identity; serialized docstrings enter verbatim.
   - *After:* Payload memoization preserved. Tool list passed to `openai_tool_payloads()` is sorted alphabetically by name to enforce prompt-cache prefix determinism.
3. **`daemon/graph.py::wrap_tools_node` (Tool Usage Tap):**
   - *Current:* Taps direct tool calls via `wrapped_tools_node` and records to `tool-usage-metrics-p1`.
   - *After:* `execute_tool` explicitly invokes the same `tool_usage_observation` sink callback with the *inner* tool name and category `(inner_name, inner_category, agent_id, project_id, ok)`. This ensures routed tool invocations are counted in `tool_usage_daily` so telemetry re-ranking reflects true usage.

### 2.3 `execute_tool(name, args)` Contract & Fail-Closed Authorization
```python
async def execute_tool(
    name: str,
    args: str = "{}",
    *,
    _config: RunnableConfig | None = None,
) -> str:
    """Execute a dynamically routed Tier-2 tool by name with arguments.
    
    Args:
        name: Exact name of the tool to execute.
        args: JSON-encoded string containing arguments matching the tool's schema.
    """
```
- **Arguments Schema:** `args: str = "{}"` (JSON-encoded string). **Justification:** Avoids generic JSON-schema object bloat in the dispatcher's own schema (~60 tokens total), eliminates nested Pydantic polymorphism overhead, and mirrors raw payload representation in MCP gateways.
- **Fail-Closed Authorization Logic (Resolving `resolve_tool_filter` semantics):**
  `resolve_tool_filter` in `daemon/tools/instance.py:456-480` returns `set[str] | None`, where `None` indicates all non-privileged tools are permitted. The authorization check must handle `None` vs explicit deny safely without raising `TypeError`:
  ```python
  # 1. Unknown tool check
  if name not in tool_index:
      return _unknown_tool_error(name, tool_index)

  # 2. Authorization check
  if allowed_tools is None:
      # None means unrestricted non-privileged universe
      category = _tool_registry.get_tool_category(name)
      if category in PRIVILEGED_TOOL_CATEGORIES:
          return f"Error: permission denied. Tool '{name}' is in privileged category '{category}'."
  else:
      # Explicit set: check membership
      if name not in allowed_tools:
          return f"Error: permission denied. Agent '{agent_id}' is not authorized to call '{name}'."

  # 3. Internal tool gates (e.g., _check_team_membership in instance.py:968 / _auth.py:89 called at :3735)
  ```
  Any failure in authorization resolution fails closed immediately, returning a typed permission error string.
- **Recording Inner Tool Name for Reasoning Continuity:**
  To preserve LLM reasoning across turns, LangGraph's tool execution wrapper records the inner tool name in the resulting `ToolMessage`:
  `ToolMessage(content=result, name=name, tool_call_id=tc_id, additional_kwargs={"routed_via": "execute_tool", "inner_tool": name})`.
  Downstream prompts and history compactors observe the real tool identity rather than generic `execute_tool`.
- **Result Parity:** Invokes `await tool.ainvoke(parsed_args)`. The return string is returned unmodified. Parity with bound execution is 100% byte-identical.

### 2.4 Extended `tool_help(tool_name, category)` Discovery Contract
Rather than introducing a colliding `tool_help(category)` signature, the architecture **extends the existing registered tool** at `daemon/tools/help.py:166`:
```python
@tool
def tool_help(tool_name: str | None = None, category: str | None = None) -> str:
    """Get help for tools. Call without args to list all tools.
    
    Args:
        tool_name: Specific tool to get detailed help for.
        category: List tools in a category (e.g., "project", "instance", "bash").
    """
```
- **Extensions in Wave 2:**
  1. *Size Cap:* When listing tools (either by category or all), output is capped at **4,000 characters** with an explicit truncation indicator `[... N tools omitted. Narrow query with tool_help(category="name")]`.
  2. *Tier-2 Routing Hints:* When `tool_help` returns information for a Tier-2 routed tool, it explicitly appends execution guidance: `[Tier-2 tool: call via execute_tool(name="{tool_name}", args="...")].`
  3. *Concise Category Index:* One-line-per-tool format: `- **tool_name**(arg1: str, arg2?: int): Concise summary (<= 80 chars)`.

### 2.5 Validation & Error Propagation (Graph Crash Boundary)
- **Error Propagation Specification:**
  - *(a) Schema-invalid arguments:* `"Error: invalid arguments for '{name}': {validation_error_summary}. Expected schema: tool_help('{name}')"`
  - *(b) Missing required arguments:* `"Error: missing required argument '{arg_name}' for '{name}'."`
  - *(c) Unknown tool name:* `"Error: unknown tool '{name}'. Did you mean: {suggestions}?"`
  - *(d) Authorization failure:* `"Error: permission denied for tool '{name}'."`
  - *(e) Internal tool exception:* `"Error: tool '{name}' raised {type(e).__name__}: {str(e)[:200]}"`
- **Exception Boundary Contract:**
  The entire body of `execute_tool` is wrapped in `try ... except Exception as e:`. It logs the full traceback via `logger.exception` and returns the structured error string. `asyncio.CancelledError` is re-raised immediately to honor task cancellation and cascade pause invariants.

### 2.6 Category-to-Tool Expansion & Deterministic Tier-Ranking Policy
- **Category Expansion:** `meta.json` specifies `tools.allow` as categories (e.g., `["bash", "filesystem", "mcp"]`). Category expansion uses `daemon/tools/_tool_registry.py:1048` `list_tools_by_category()`, which takes no arguments and returns `dict[str, list[str]]`:
  ```python
  def expand_allowed_tools(categories: list[str]) -> set[str]:
      tool_cat_map = _tool_registry.list_tools_by_category()
      expanded = set()
      for cat in categories:
          expanded.update(tool_cat_map.get(cat, []))
      return expanded
  ```
- **Deterministic Frequency-First Tier Assignment Predicate:**
  The tier assignment predicate is formulated deterministically as follows:
  ```python
  # Deterministic Frequency-First Tier Assignment Predicate:
  # 1. Hot Tool Rule: Any tool with Σcalls_7d >= 3 (HOT_CALL_THRESHOLD) is assigned to Tier 1 regardless of schema weight (avoids routing hops on hot tools).
  # 2. Heavy Tool Rule: For remaining tools (Σcalls_7d < 3), tools with schema_weight > 250 tokens are routed to Tier 2 (captures 82% of schema weight).
  # 3. Light Tool Packing: Remaining tools (Σcalls_7d < 3 and schema_weight <= 250) are packed into Tier 1 ascending by schema_weight until Tier-1 budget (<=4,500 tokens) is reached; any overflow moves to Tier 2.
  ```
- **Feasibility Budget:** Tier 1 is constrained to $\le 15$ tools and $\le 4,500$ schema tokens. Pre-QW1, `spawn_instance` + `send_message` consumed 5,619 tokens, making a $\le 4,500$ ceiling infeasible on raw code. Post-QW1 docstring slimming removes ~4,000–4,600 tokens from this pair, leaving ~1,000–1,600 tokens — well within the 4,500-token Tier-1 ceiling for the 12 Tier-1 tools.
- **Hysteresis Controls:**
  - *Min-Dwell:* Once assigned, a tool's tier cannot flip for **7 days**.
  - *Min-Delta:* Re-ranking requires a **$\ge 20\%$ score differential** to move a tool across the Tier 1 / Tier 2 boundary, preventing prompt-cache churn.
- **Cold-Start Rule:** If an agent role has $< 7$ days of telemetry, it uses the curated **Static Seed Roster** (12 tools: `bash`, `read_file`, `write_file`, `edit_file`, `grep_files`, `glob_files`, `list_directory`, `tool_help`, `spawn_instance`, `send_message`, `execute_tool`, plus role primary).

### 2.7 Prompt-Cache Prefix Preservation
To guarantee 100% byte-stability of the bound tool schemas for provider prompt caching:
1. **Sorted Binding Order:** `create_instance_tools` sorts Tier-1 tools alphabetically by `tool.name` before serialization.
2. **Frozen Docstrings:** Docstring descriptions are strictly static; runtime interpolation of `instance_id`, timestamps, or project roots is forbidden.
3. **Deterministic Payload Serialization:** `_schema_registry.py` enforces sorted keys in all nested properties and parameter lists.

### 2.8 Shadow-Then-Flip Rollout & Parity Gate
1. **Stage 1 (Shadow Mode):** Set `ENSEMBLE_TWO_TIER_REGISTRY=shadow`. All tools remain bound to the LLM. Invocations of candidate Tier-2 tools emit audit log: `[TwoTier][shadow] tool='{name}' would route via execute_tool`.
2. **Stage 2 (Telemetry Validation):** Run shadow mode for $\ge 7$ days. Verify zero missing-tool or permission-mismatch anomalies in shadow logs, and confirm Tier-2 candidate volume represents $\ge 30\%$ of total tool calls.
3. **Stage 3 (Flip to Active):** Set `ENSEMBLE_TWO_TIER_REGISTRY=1`.
4. **Post-Flip Parity Gate:** Execute the golden prompt-set test suite in CI. Assert 100% task completion parity and zero tool-selection regressions.
5. **Rollback:** Set `ENSEMBLE_TWO_TIER_REGISTRY=0` and restart daemon. Immediate, zero-migration revert.

---

## 3. Focus Area 2: Pure-Python Output Compactor Middleware (`_output_compactor.py`)

### 3.1 Architecture & Placement
The compactor is a pure-Python post-processing middleware module: `daemon/tools/_output_compactor.py`. It operates strictly on captured in-memory strings (`stdout`, `stderr`) after process termination. It requires no shell wrappers and no host binaries.

```
  Process Execution (bash / proc) 
               │
               ▼
  Tempfile / Ring Buffer Read 
  (bash.py:1787-1799 / proc_tools.py:2761)
               │
               ▼
  ┌─────────────────────────────────────────────────────────────┐
  │         daemon/tools/_output_compactor.py :: compact()      │
  │                                                             │
  │  1. ANSI Stripping (CSI & OSC sequences)                    │
  │  2. Command Detection (shlex.split argv[0] + subcommands)   │
  │  3. Domain Heuristic State Machine:                         │
  │     - pytest (pass collapse / fail diagnostic extract)       │
  │     - git diff (hunk budget + stat header)                  │
  │     - git status (porcelain filter + rebase/conflict retain)│
  │     - git log (commit limit + 3-line body)                  │
  │     - ls/find/grep (noise directory prune + group by file)  │
  │  4. Unconditional Tail Net (head 15k + tail 12k)            │
  │  5. never_worse Post-Condition Verification                 │
  │  6. In-Memory LRU Cache Raw Output (reversibility)          │
  └──────────────────────────────┬──────────────────────────────┘
                                 │
                                 ▼
                    CompactionResult.compact_text
                                 │
                                 ▼
                     ToolMessage Construction
```

**ORDER (binding — leader ruling R4, 2026-11-30): the DOMAIN compactor runs BEFORE `_tail_truncate`.** The tail net is a **blind positional cut** (head 15k + tail 12k of a 150k-char output ⇒ ~82 % dropped positionally) and the pytest `=== FAILURES ===` block sits **mid-output** ⇒ the net would swallow it, violating `plan-overview.md:175` (failure visibility). The order costs **no extra memory** — the full output string is already resident at `bash.py:1799` / `proc_tools.py:2761`. `_tail_truncate` remains the **unconditional final safety net** (Phase 0's anti-front-slice rule). Full receipt: **phase1b-plan.md §5.1**.

#### Precise Insertion Seams
1. **`daemon/tools/bash.py`:**
   - *Lines 1787–1799:* capture and assembly — stdout bytes read at `:1787`; `EXIT CODE: {proc.returncode}` appended to `output_parts` at `:1798`; `content = "\n\n".join(output_parts)` at `:1799` (**the full output string is resident here**). The **domain** compactor is inserted BETWEEN `:1799` and the existing `compact_bash_output(content)` at `:1825`. If `timed_out`, compaction runs on the captured text before the timeout banner is appended.
   - *Lines 1818–1826:* **STALE REF — the legacy front-slicing condition is GONE** (Phase 0 replaced it): this range now carries the QW2 comment plus `content = compact_bash_output(content)` at `:1825`. The 150,000-char front-slice and its `content[:150000]` slice are **permanently eliminated**.
2. **`daemon/tools/proc_tools.py`:**
   - *Line 2761:* In `proc_logs`, immediately after `body = await manager._get_recent_lines(info, n)` — **the full body is resident here**. The **domain** compactor is inserted BETWEEN `:2761` and the existing `body = tail_truncate(body, max_lines=None)` at `:2772` (the per-call line cap `n = min(n, proc_logs_line_cap())` is at `:2748`).
3. **`daemon/compaction.py` (Emergency Truncation Paths):**
   - Front-slice slices at lines 1755, 1798, 1810, 1958, 1976 are converted in Wave 1 to head+tail truncation via `daemon/tools/_tail_truncate.py`, ensuring tail preservation across the entire engine.

### 3.2 Compactor Interface & Dataclass
```python
@dataclass(frozen=True)
class CompactionResult:
    compact_text: str
    original_chars: int
    compacted_chars: int
    strategy: str            # "ansi_only" | "pytest_pass" | "pytest_fail" | "git_diff" | 
                             # "git_status" | "git_log" | "ls_find_grep" | "tail_preserve" | "raw"
    truncated: bool
    preserves_tail: bool
    header: str             # Machine-readable provenance header
```

### 3.3 Command Detection & Domain State Machines
Command strings are parsed via `shlex.split(cmd)`. Detection inspects `os.path.basename(argv[0])` and positional subcommands:

| Domain | Detector Predicate | State Machine & Reduction Actions |
|---|---|---|
| **pytest (pass)** | `argv0 in ("pytest", "py.test")` or `(argv0 in ("python", "python3") and argv[1:3] == ["-m", "pytest"])` or `argv0.startswith("pytest-")`<br>*and* output matches `(\d+) passed` without failures. | **Collapse to single line:**<br>`Pytest: {N} passed in {X.XXs} ({K} warnings)`<br>Drops: progress dots, captured stdout/stderr, warnings summary. **99% reduction.** |
| **pytest (fail)** | Same detector, but exit code `rc != 0` or output contains `FAILED`. | **Extract diagnostic signals:**<br>- Preserves: failure headers `FAILED tests/...::test_x`, traceback line `file.py:line`, exact assertion lines starting with `E `.<br>- Preserves: final summary `N failed, M passed in Xs` and `EXIT CODE: {rc}`.<br>- Hides: captured stdout/stderr sections and warnings summary. **65–85% reduction — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git); per-family restatement: phase1b-plan.md §1.2/§1.5/§8.** |
| **git diff** | `argv0 == "git" and argv[1] == "diff"` | **Hunk context budgeting:**<br>- Preserves: `diff --git`, `---/+++`, `@@` hunk headers, changed lines (`+`/`-`).<br>- Caps: maximum 2–3 unchanged context lines per hunk; maximum 100 lines per hunk; maximum 400 lines total.<br>- Appends recovery hint: `[diff truncated: N hunks omitted — rerun with git diff -U1 or target specific file]` |
| **git status** | `argv0 == "git" and argv[1] == "status"` | **Porcelain-style filtering:**<br>- Strips: all `hint:` advice lines and verbose clean-working-tree text.<br>- Preserves: branch headers (`## main...origin/main`), detached HEAD, rebase/merge conflict headers (`UU`, `AA`). |
| **git log** | `argv0 == "git" and argv[1] == "log"` | **Commit bounding:**<br>- Enforces max 10 commits if unbounded.<br>- Single-line format compaction (`%h %s (%ar)`).<br>- Caps commit message body to 3 lines max per commit. |
| **ls / find / grep** | `argv0 in ("ls", "find", "grep", "rg", "fd")` | **Noise directory collapse:**<br>- Filters out lines containing `.git/`, `node_modules/`, `__pycache__/`, `.venv/`, `dist/`, `.mypy_cache/`.<br>- Grep: groups matches by file, capping to 20 matches per file. |

### 3.4 Tail-Preserving Truncation (The Safety Net)
Applied as the final pass if domain-compacted text still exceeds `max_chars` (default 30,000):
- **Algorithm:** Takes the first 15,000 characters (`head`) and the last 12,000 characters (`tail`).
- **Boundary Snapping:** `head` snaps to the last newline within its final 300 characters; `tail` snaps to the first newline within its initial 300 characters.
- **Marker Insertion:**
  `\n[... {omitted_chars} characters ({omitted_lines} lines) omitted for token budget ...]\n`
- **UTF-8 Safety:** Operates on Python `str` code points, preventing mid-multibyte truncation.

### 3.5 The `never_worse` Fallback & Kill-Switch Reconciled Contract
1. **Unconditional Tail Preservation:**
   Head+tail truncation is a permanent, unconditional bugfix. Setting `ENSEMBLE_OUTPUT_COMPACTOR=0` does **not** revert to the legacy front-slicing defect; instead, it disables **the domain compaction ONLY** while **always retaining head+tail preservation**. **ANSI stripping is NOT gated by this switch** — it is `_tail_truncate`'s Phase 0 (QW2) behaviour behind `ENSEMBLE_BASH_COMPACT` (`daemon/tools/_tail_truncate.py:25`: "`ENSEMBLE_BASH_COMPACT=0` disables ONLY ANSI stripping and the line cap").
2. **Phase 0 Baseline Kill Switch (`ENSEMBLE_BASH_COMPACT=0`):**
   `ENSEMBLE_BASH_COMPACT=0` disables ONLY ANSI stripping and line caps (cosmetics); head+tail truncation is ALWAYS retained — there is no switch that reverts to legacy front-slicing because the front-slice is the bug.
3. **Signal Retention Post-Condition:**
   If raw output contained an exit code indicator (`EXIT CODE: \d+`) or test summary (`\d+ failed`), the compacted output is asserted to retain that pattern. If missing, the compactor aborts domain compaction and returns the tail-preserving raw text.
4. **Granular Kill Switches:**
   - `ENSEMBLE_OUTPUT_COMPACTOR=0` falls back to tail-preserving raw text.
   - `ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES=git_diff,pytest` disables specific named heuristics (comma-separated family names; parsed by the dedicated list parser `disabled_families()`, exact-match with warn-once `_WARNED_UNKNOWN_FAMILIES`; the global switch uses the SHARED `env_flag_enabled`).

### 3.6 ANSI Stripping
Stripping executes *first*, before any heuristic evaluation:
- CSI Sequences: `re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')`
- OSC Sequences: `re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)')`
- 2-byte Escapes: `re.compile(r'\x1b[@-Z\\-_]')`
Removes 5–15% token noise without altering textual diagnostics.

### 3.7 Reversibility & Provenance Header
- **Provenance Header (First Line):**
  `[compacted:{strategy} orig={orig_chars} new={compacted_chars}]`
  *Placed on line 1* so downstream history compactors can perform an $O(1)$ string check (`startswith(COMPACTION_PREFIXES)`) to avoid redundant compaction.
- **Recovery Footer & LRU Buffer:**
  Compact output is stored in an in-memory thread-safe LRU cache:
  `_RAW_OUTPUT_LRU: OrderedDict[str, str]` (capacity 50 entries, 10MB memory ceiling, 15-minute TTL).
  - Cache key: `f"{instance_id}:{receipt_id}"`, where `receipt_id = sha256(command + str(time.monotonic()))[:12]`.
  - The footer includes: `[call_receipt: {receipt_id} — call bash(..., raw=True) or bash_raw_output('{receipt_id}') for uncompacted output]`.
  - Adding `raw: bool = False` to `bash()` allows immediate uncompacted retrieval.

---

## 4. Focus Area 3: Context Injection Scoping & Blueprint Identity Hardening

### 4.1 Progressive Disclosure Contract (Proposal P3)
Replaces the monolithic ~25,000-char Blueprint dump with a compact, queryable index:
- **Title & Kind:** Retains title `Project Blueprint` and `context_kind="blueprint"` (preserving `persistence.py:1162` checkpoint detection).
- **Index Template:**
  ```markdown
  Matched Project Blueprints ({count}):
  ✓ {name} [{kind}] (score: {score:.2f}) — id: {blueprint_id}
    {summary_200}
    Full text: blueprint_get(blueprint_id="{blueprint_id}")
  ```
- **Summary Derivation:** Deterministically derived as `" ".join(bp.content.split())[:200] + "..."`. Zero LLM calls; zero database schema requirements.
- **Token Budget:** design ESTIMATE ≤ 450 tokens — **superseded by measurement** (Phase 1a amendment, real 5-blueprint set): **512 tok o200k_base / 519 tok cl100k_base**, within the 900-token ceiling.
- **Tool Pointer:** Points to the existing `blueprint_get(blueprint_id="...")` tool for full on-demand retrieval.
- **Precondition (Phase 1a amendment):** the pointer is emitted ONLY when the recipient's `tools.allow` grants the `blueprint` category — gate `daemon/services/context_messages.py:2299-2318`, decision branch `:2333`; this gate is **retroactively authorised** by leader decision D3 (it shipped in Phase 0 ahead of this text). Roles WITHOUT `blueprint_get` receive no pointer; they are governed by phase1a-plan.md (task-scoped blueprint paragraphs + a titles-only omitted index). See phase1a-plan.md — the authoritative copy for that contract.

### 4.2 Blueprint Message ID Architecture (Proposal P4a)
Current blueprints are injected with `id=None`, causing LangGraph's `add_messages` to assign random UUIDs on each injection, creating stale, duplicate blueprint rows in checkpoint history.

#### Stable ID Derivation (`daemon/services/context_block.py:92`)
P4a **extends the canonical `_stable_id_for` helper** in `daemon/services/context_block.py:92`:
```python
def _stable_id_for(
    kind: str,
    *,
    instance_id: str | None = None,
    context_key: str | None = None,
    agent_id: str | None = None,
    project_id: str | None = None,
    blueprint_id: str | None = None,
) -> str:
    # Appended row in canonical format table:
    # kind="blueprint" -> id="blueprint:{project_id}:{blueprint_id}"
    if kind == "blueprint":
        if not project_id or not blueprint_id:
            raise ValueError("_stable_id_for('blueprint') requires project_id and blueprint_id")
        return f"blueprint:{project_id}:{blueprint_id}"
```
*Note:* Format follows the append-only table without any artificial `ctx:` prefix (e.g. `pok:{project_id}`). Keyed by `blueprint_id`, not version, enabling in-place superseding.

#### Prefix-Cache Reconciled Injection Lifecycle
- **Injection Cadence:** Blueprint injection remains **once-per-instance** inside the byte-frozen prefix before BP3. It does **not** re-emit on every turn, avoiding query-keyed cache invalidation.
- **Supersede-on-Invalidation:** In-place superseding triggers *only* when the underlying blueprint row actually changes (mirroring the `auto_load_invalidated` pattern), updating the message with the identical stable ID.
- **LangGraph Observed-ID Guard (`ARCH-17`):** LangGraph 1.0.9 (`langgraph/graph/message.py:227-229`) explicitly raises `ValueError` if a `RemoveMessage` specifies an ID not present in the checkpoint. Therefore, stale ID removals are strictly guarded:
  ```python
  observed_bp_ids = {
      m.id for m in current_messages 
      if getattr(m, "additional_kwargs", {}).get("context_kind") == "blueprint"
  }
  stale_ids = (observed_bp_ids - current_matched_ids)
  for s_id in sorted(stale_ids):
      messages.append(RemoveMessage(id=s_id))
  ```

### 4.3 Section Cap Enforcement & Hole Closure (Proposal P1)
Closes the bug at `daemon/services/context_messages.py:1286` where `or dropped == len(variable_keys)` allowed allowlisted keys to bypass the 16,384-char cap.
- **Replacement Predicate & POK §4.8 AC6/AC15 Supersession:**
  Closing the escape hatch `or dropped == len(variable_keys)` formally **supersedes the historical POK §4.8 AC6/AC15 rule** ("allowlisted keys are never dropped"). Under the new contract, the 16,384-character cap is absolute. When allowlisted keys alone exceed 16,384 characters, keys are dropped by priority rather than bypassing the cap.
- **Priority-Ordered Key Ranking:**
  When allowlisted metadata exceeds 16,384 chars, keys are preserved in order of operational criticality:
  1. `blueprint_active` (core orchestration)
  2. `upgrade_policy` (deployment invariants)
  3. `plane_workspace_discipline` (workspace scoping)
  4. `ari_plane_tracking_policy` (tracking conventions)
  5. `deferred_key_rotation` / `deferred_key_rotation_f7_addition` (security)
  6. `self_provisioning_directive` / `dependency_self_install_philosophy`
  7. `opendesign_decisions`
  8. `staged_release_v0290_ceremony_notes`
  9. `plugin_*` (lowest priority)
- **Role-Gated Allowlist Map:**
  Implemented as a constant lookup map `_AGENT_METADATA_KEY_ALLOWLIST: dict[str, frozenset[str]]` in `context_messages.py`. Non-relevant keys are excluded before cap evaluation.
- **Visible Audit Footer:**
  `[metadata: K keys dropped by 16k cap: {', '.join(dropped_keys)}]`

### 4.4 Turn-1 Skill Deduplication Ordering (Quick Win 4)
- **Current Signature (`daemon/services/skill_search_service.py:578`):**
  `async def search(self, user_message: str, project_id: str | None = None, max_results: int = 2, agent_id: str | None = None, instance_id: str | None = None)`
- **Architectural Fix:** Add `exclude_ids: set[str] | None = None` to `SkillSearchService.search`. The actual integration edit lands in `daemon/services/skill_identity_dedupe.py:296` (`inject_skills_deduped`), which is the single entry point used by both `instance_messaging` and `context_messages`:
  ```python
  auto_load_ids = {s.id for s in auto_load_skills}
  # Over-fetch to refill slots displaced by exclusions:
  matched_skills = await skill_search_service.search(
      user_message=task, 
      max_results=limit + len(auto_load_ids),
      exclude_ids=auto_load_ids
  )
  ```
  Eliminates ~2,500 duplicated tokens on turn 1 of every session.

### 4.5 Blueprint Audience Tagging & Threshold (Proposal P2, Phase 1 Locked)
- **Additive Database Migration (Phase 1):**
  File: `daemon/migrations/versions/20261130_000001_add_blueprint_audience.sql`
  ```sql
  -- Valid SQLite DDL (no IF NOT EXISTS on ADD COLUMN)
  ALTER TABLE project_blueprints ADD COLUMN audience TEXT NOT NULL DEFAULT 'both';
  ```
- **SQLModel Update (`daemon/repositories/blueprint/models.py:19-25`):**
  ```python
  audience: str = Field(
      default="both", 
      sa_column=Column(Text, nullable=False, server_default="both")
  )
  ```
- **PostgreSQL Mirror:** Add column handling in `daemon/manager.py::_ensure_postgres_columns`.
- **Matching Rule:** Core blueprints inject unconditionally. Area blueprints inject only if `audience IN (agent_id, 'both', 'all')`.
- **Threshold Elevation:** Match threshold raised from `0.30` to `0.55` in the injection hook only (via kill switch), preventing noisy marginal matches while leaving query tooling thresholds intact.

### 4.6 Canonical Context Block Order
To maximize prompt caching efficiency, context messages in `assemble_context_messages` follow a strict canonical sequence:
```
  [STATIC PREFIX - Byte-Frozen Across Turns]
  1. Project & Scope Guide (HumanMessage)
  2. Shared Meta KV (HumanMessage)
  3. Project Operating Knowledge (POK) (HumanMessage)
  4. Shared Context / RAG (HumanMessage)
  5. Auto-Load Skills (HumanMessage)
  6. Blueprint Index (HumanMessage, stable ID)
  ══════════════════════════════════════════════════════ ◄── [BP3: CACHE BREAKPOINT]
  [DYNAMIC PER-TURN CONTEXT]
  7. Skills BM25 Injected Block (HumanMessage)
  8. Memoir & Memoir Refresh (HumanMessage)
  9. Chatroom Joined-Room Context (HumanMessage)
  10. Task Context (HumanMessage)
  11. Turn Runtime Metadata Block (HumanMessage, stable ID)
  ══════════════════════════════════════════════════════
  [TURN PAYLOAD]
  12. Latest Human Message / Tool Outputs
```

---

## 5. Focus Area 4: Prompt Caching & Historical History Compaction

### 5.1 Provider Prompt-Cache Ordering & Breakpoint Architecture
Provider prompt caching (Anthropic `cache_control: {"type": "ephemeral"}` and OpenAI 1024-token prefix matching) is instrumented at `ThinkingChatOpenAI._get_request_payload` (`daemon/graph.py:3779`).

```
                    ThinkingChatOpenAI._get_request_payload()
                                       │
                                       ▼
                       super()._get_request_payload()
                                       │
                                       ▼
                     ┌───────────────────────────────────┐
                     │  _should_apply_prompt_cache()?    │
                     │  (Check model against denylist)   │
                     └─────────────────┬─────────────────┘
                                       │ YES
                                       ▼
                     ┌───────────────────────────────────┐
                     │ Attach Anthropic cache_control    │
                     │ Breakpoints (Max 3):              │
                     │   BP1: Last element of tools[]    │
                     │   BP2: Last block of SystemPrompt │
                     │   BP3: Stable Context Prefix Tail │
                     │        (after Blueprint Index)    │
                     └─────────────────┬─────────────────┘
                                       │
                                       ▼
                            Outbound Request Payload
```

#### Breakpoint Layout
Anthropic permits up to 4 breakpoints. Exactly 3 are assigned:
- **BP1 (Tools Array Tail):** Placed on `payload["tools"][-1]`. Caches the tool schema block.
- **BP2 (System Prompt Persona Tail):** Placed on the final content block of the static `SystemMessage`. Caches agent persona, instructions, and rules.
- **BP3 (Stable Context Prefix Tail):** Placed on the Blueprint Index `HumanMessage` (item 6 in the canonical order). Caches all stable project knowledge.
- *BP4 is intentionally reserved* for future turn-level caching.

#### Provider Cache Hit-Rate Metrics & Proxy Verification
- **Usage Metrics Extraction:** Monitored via provider-native fields:
  - Anthropic: `response.usage.cache_read_input_tokens` and `response.usage.cache_creation_input_tokens`.
  - OpenAI: `response.usage.prompt_tokens_details.cached_tokens`.
- **Supervisor Proxy Gate:** A mandatory pre-Phase-2 smoke gate verifies that `llm-supervisor-proxy` faithfully passes through the `cache_control` block without stripping or returning 400 Bad Request.
- **Model Denylist & Circuit Breaker:**
  - Config: `LLMConfig.prompt_cache_disabled_models: list[str]` (env `OPENAI_PROMPT_CACHE_DISABLED_MODELS`).
  - Circuit Breaker: If an API returns `HTTP 400` with errors indicating unrecognized `cache_control`, the client strips breakpoints, retries once, and appends the model to an in-memory denylist for process lifetime.

### 5.2 Static Prefix Stabilization & Turn Runtime Block
Turn-varying fields currently appended to `SystemMessage` via `instance_lifecycle.py:1314-1337` (`append_context_key`, `append_current_time`, `append_allowed_models`, `append_user_language`, `append_platform_context`) invalidate prompt caches on every turn.
- **The Turn Runtime Block:**
  The 5 dynamic appenders are removed from `SystemMessage` and consolidated into a dedicated context message placed *after* BP3, immediately before the active turn's human message:
  ```markdown
  [SYSTEM CONTEXT: Turn Runtime]
  - Context Key: {context_key}
  - Server Time: {iso_time}
  - User Local Time: {user_time} ({timezone})
  - Language Preference: {language}
  - Platform: {platform_context}
  - Allowed Models: {allowed_models}
  ```
  Given stable ID `turn_runtime:{instance_id}` via `_stable_id_for('turn_runtime', instance_id=instance_id)` in `daemon/services/context_block.py:92`.
- **SystemMessage Byte-Freezing:**
  Only `append_context_injection_defense` remains appended to the SystemMessage (as it is constant), guaranteeing that the SystemMessage is **100% byte-frozen across turns and across instances of the same agent role**.
- **Behavior-Equivalence Gate:** Assert Turn Runtime block contains semantically identical content blocks to legacy `_apply_post_cache_appends` output (`ENSEMBLE_TURN_RUNTIME_BLOCK=1` vs `0`).
- **Kill Switch:** `ENSEMBLE_TURN_RUNTIME_BLOCK=0` reverts to inline appending in `SystemMessage`.

### 5.3 Historical ToolMessage Compaction (Read-Time)
Replaces bulky historical tool outputs with lightweight structured stubs during model prompt assembly, targeting 5,000–50,000 tokens saved per session.

```
       Turn T-3                     Turn T-2                     Turn T-1                     Turn T (Current)
  ┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐
  │ AIMessage       │          │ AIMessage       │          │ AIMessage       │          │ AIMessage       │
  │ tool_calls=[id1]│          │ tool_calls=[id2]│          │ tool_calls=[id3]│          │ tool_calls=[id4]│
  └────────┬────────┘          └────────┬────────┘          └────────┬────────┘          └────────┬────────┘
           │                            │                            │                            │
           ▼                            ▼                            ▼                            ▼
  ┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐          ┌─────────────────┐
  │ ToolMessage     │          │ ToolMessage     │          │ ToolMessage     │          │ ToolMessage     │
  │ id=id1 (STUBBED)│          │ id=id2 (STUBBED)│          │ id=id3 (VERBATIM│          │ id=id4 (VERBATIM│
  │ "[Tool output   │          │ "[Tool output   │          │  FULL CONTENT)  │          │  FULL CONTENT)  │
  │  compacted: ... │          │  compacted: ... │          │                 │          │                 │
  │  Exit code: 0]" │          │  Exit code: 1]" │          │                 │          │                 │
  └─────────────────┘          └─────────────────┘          └─────────────────┘          └─────────────────┘
     ◄── COMPACTED (N >= 2 turns back) ─────────►            ◄── PRESERVED (Most recent completed turn) ──►
```

#### Binding Invariants
1. **`tool_call_id` Pairing (REJECT-grade):** The `ToolMessage` object is never removed or orphaned. Its `tool_call_id`, `id`, `name`, `status`, and `additional_kwargs` remain intact. Only `content` is modified.
2. **Read-Time Transformation:** Compaction occurs *purely in memory* during model input formatting (`graph.py:9842`). Checkpoints in PostgreSQL/SQLite retain the original, full output. Reversible via kill switch without data migrations.
3. **Freshness Window ($N \ge 2$):** A "turn" is defined as an `AIMessage` with `tool_calls` followed by its matching `ToolMessage`s. Only turns prior to the most recently completed turn ($T-1$) are eligible. Turn $T-1$ always retains full verbatim output.
4. **Idempotence & Diagnostics Protection:**
   - Messages with `status="error"` are never stubbed.
   - Messages $\le 500$ characters are never stubbed.
   - Idempotence: If content already begins with any prefix in `COMPACTION_PREFIXES = ("compacted:", "Tool output compacted:")`, it is skipped.
- **Target Stub Format:**
  `[Tool output compacted: {name} returned {orig_chars} chars. Exit code: {rc}. Receipt: {receipt_id}]` (target: ~250 tokens per stubbed message).

### 5.4 Tiktoken Message-Level Memoization
Eliminates the blocking CPU loop in `daemon/loader.py` (recorded benchmarks: 637 ms / 150 msgs, 845 ms / 510 msgs; 122.9 ms / 75 msgs on an unverified local probe):
- **Root Cause & Fix:** `tiktoken.get_encoding()` is already cached internally by tiktoken; the real CPU drain is re-encoding 75+ messages on every turn. The fix is **message-content memoization** (`ENSEMBLE_TOKEN_COUNT_MEMOIZE`).
- **Implementation:**
  Maintains an in-memory LRU cache `_MESSAGE_TOKEN_CACHE` (maxsize=4096).
  - Cache Key: `(msg.id or "noid", blake2b(content + str(tool_calls), digest_size=8).hexdigest(), model_name)`
  - Immutable messages resolve in $\approx 0.002$ ms. Token counting for 75–150 messages drops from 637 ms (122.9 ms on 75-msg probe) to a target latency of **$< 10$ ms**.

---

## 6. Focus Area 5: Trade-Off Analysis & System Invariants

### 6.1 Architectural Trade-Off Matrices
Scoring reflects quality level: **High = Most Desirable (Lowest Risk, Highest Cost Savings, Simplest/Highest Simplicity).**

#### Decision 1: Tool Registry Architecture
| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: Monolithic Schema (Status Quo) | High | Low (19k–40k tok) | Med (Docstring bloat) | High (Zero change) | Low (Costly) | Reject |
| B: Fixed Static Split | High | Med (Inflexible) | Med-High | Med (Mis-tiering) | Med-High | Bootstrap Only |
| C: Pure Telemetry Dynamic Split | Low | High (Adaptive) | Low (Cold-start risk) | Low (Flapping) | Med | Reject |
| **D: Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry) (W1)** | Med | **High** | Med | Med-High (Safe gates) | **High (81.3% cut)** | **ADOPT (Winner)** |

#### Decision 2: Command Output Compaction
| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: 150k Front-Slice (Status Quo) | High | Low (37.5k tok) | Med | Low (Hides failures) | Low (Costly) | Reject (Defective) |
| B: Native rtk Rust Binary | Low | Med | Low (BUSL license) | Low (Host dep) | Med | Reject (Rule #8) |
| C: Shell-Wrapper rtk | Med | Low (Broken) | Low (Dash bypass) | Low (Broken) | Med | Reject (Broken) |
| D: Generic Head+Tail Net Only | High | Med | High | High (Safe net) | Med | Phase 0 Baseline |
| **E: Pure-Python Heuristics + Net (W2)**| Med | **High (85% cut)** | Med | Med-High | **High** | **ADOPT (Winner)** |

#### Decision 3: Blueprint Disclosure & Identity Hardening
| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: Monolithic Verbatim (Status Quo) | High | Low (6.2k tok/inst) | Med | Med (Checkpoint bloat)| Low | Reject |
| B: Audience Tagging Only | Med | Med | Med | Med (Hides context) | Med | Partial Step |
| C: Ephemeral Slot Rebuild | Low | Med | Low | Low (Cache churn) | Med | Reject |
| **D: Progressive + Stable ID Guard (W3)**| Med | **High** | Med-High | Med-High | **High** | **ADOPT (Winner)** |

#### Decision 4: Historical ToolMessage Compaction
| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: Uncompressed History (Status Quo) | High | Low (50k tok/sess) | High | High (Safe) | Low | Reject |
| B: Write-Time Checkpoint Mutation | Low (Complex) | Med | Low (Destructive) | Low (Corrupts state) | Med | Reject (Violates #7)|
| C: LLM Turn Summarization | Low (Slow) | Med | Med | Low (Hallucinations) | Low (LLM $) | Reject |
| **D: Read-Time Content Stubbing (W4)** | Med | **High** | **High** | **High (Safe pairing)**| **High** | **ADOPT (Winner)** |

#### Decision 5: Prompt Caching & Prefix Stabilization
| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| A: Un-Instrumented (Status Quo) | High | Low (0% cache hits)| Med | High (Safe) | Low | Reject |
| B: Blind cache_control (No Denylist) | Med | Med | Low | Low (400 Bad Request)| Med | Reject |
| **C: 3 Breakpoints + Turn Runtime + Denylist (W4)**| Med | **High** | Med | Med-High | **High** | **ADOPT (Winner)** |

---

### 6.2 Architectural Invariants (Binding & REJECT-Grade)

| # | Invariant | Description & Scope | Enforcement Mechanism | Severity |
|---|---|---|---|---|
| **1** | **Tail Preservation** | Output compaction must NEVER front-slice. The tail containing test summaries, assertion details, and exit status must always be preserved. Applies to bash.py, proc_tools.py, and compaction.py (:1755, :1798, :1810, :1958, :1976). | Unit tests asserting exit code & failure header presence on truncated fixtures. | **REJECT-GRADE** |
| **2** | **`tool_call_id` Pairing** | Historical `ToolMessage` compaction must modify `content` ONLY. The `tool_call_id`, `id`, `name`, and `status` fields must be preserved verbatim. | Structural assertion test comparing pre- and post-compaction message streams. | **REJECT-GRADE** |
| **3** | **Model Contract Preservation** | Docstring slimming must remove engineering commentary only; parameter semantics and return specifications must remain intact. | Golden prompt-set tool selection regression gate. | **REJECT-GRADE** |
| **4** | **Prompt-Cache Prefix Stability** | Prompt-cache prefix stability. Stable context blocks (project, shared-context, auto-load skills) stay at the top in identical order across runs; the base SystemMessage retains only static persona and append_context_injection_defense (100% byte-frozen prefix); runtime-dependent sections (microsecond timestamp, context-key UUID, user language, platform context, and allowed-models) are isolated into [SYSTEM CONTEXT: Turn Runtime] after BP3; BM25-injected dynamic skills are evaluated per turn. Identical across restarts EXCEPT after an explicit Tier re-rank. | Automated prefix hash assertion test across sequential turns and daemon restarts. | **REJECT-GRADE** |
| **5** | **Single-Ownership Plan Convention** | Every codebase file **edit** must be claimed by exactly ONE phase task. Sequential modifications across phases are permitted when explicitly documented with a supersedes/extends note. | Pre-commit plan coherence scanner. | **REJECT-GRADE** |
| **6** | **Symbol Creation Ordering** | All symbols referenced in a phase's exit criteria must be created in or before that phase. No forward references. | CI static symbol analysis across phased commits. | **REJECT-GRADE** |
| **7** | **FC9 Tool Schema Budget** | Schema growth must satisfy: $\text{growth\_tokens} \le \max(10000, 0.25 \times \text{baseline})$ and $\text{growth\_pct} \le 0.25$ using `sort_keys=True, separators=(",", ":")`. | CI schema token measurement gate script. | **REJECT-GRADE** |
| **8** | **Self-Install / Pure-Python** | Zero host binaries, zero Docker, zero external process dependencies (rtk native binary is strictly forbidden). | `pip-audit` / `pipdeptree` check and stdlib-only import assertion in unit tests. | **REJECT-GRADE** |
| **9** | **Kill Switch & Rollback** | Every change is behind a kill switch where feasible; flipping a kill switch restores prior behavior with no data migration. (Bash head+tail bugfix is unconditional; `ENSEMBLE_BASH_COMPACT=0` disables only cosmetics). | Kill switch regression test matrix verifying zero-migration fallback. | **REJECT-GRADE** |
| **10**| **Read/Write Separation & Observed Guard**| Historical message compaction operates strictly at READ-TIME (checkpoint DB rows immutable). `RemoveMessage` emitted only for IDs observed in active checkpoint (preventing LangGraph `ValueError` at :227-229). | Checkpoint byte-compare test and state reducer unit test with unobserved ID mutation proofs. | **REJECT-GRADE** |

---

### 6.3 Kill-Switch & Rollback Contracts

Every architectural capability is governed by an environment kill switch. **All kill switches guarantee zero-migration rollback: setting the variable to `0` immediately reverts to legacy behavior without database mutations.**

| Environment Variable | Default | Active Value | Revert Semantics (Value = `0`) | Data Migration | Fallback Performance Impact |
|---|---|---|---|---|---|
| `ENSEMBLE_SLIM_TOOL_DOCSTRINGS` | `1` | `1` | Docstrings revert to full legacy descriptions via `_full_doc_` swap | None | +5,619 schema tokens/turn |
| `ENSEMBLE_BASH_COMPACT` | `1` | `1` | Disables ANSI strip and line cap; head+tail truncation ALWAYS retained | None | Loss of ANSI stripping; un-capped line count |
| `ENSEMBLE_OUTPUT_COMPACTOR` | `1` | `1` | Disables the DOMAIN compaction only (ANSI stripping is Phase 0's `ENSEMBLE_BASH_COMPACT`, untouched); OFF ⇒ tail-preserving raw text via Phase 0's net | None | Command outputs cost 65–85% more tokens (HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git) — see phase1b-plan.md §1.2/§1.5/§8); tail preserved |
| `ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES` | `""` | e.g. `"git_diff,pytest"` (comma-separated family names) | Disables named domain heuristic state machines via the dedicated list parser `disabled_families()` (exact-match, warn-once) | None | Selected domains revert to tail net |
| `ENSEMBLE_BLUEPRINT_PROGRESSIVE` | `1` | `1` | Injects full verbatim ~25k-char Blueprint block | None | +5,340 context tokens/instance |
| `ENSEMBLE_SKILL_DEDUP_TURN1` | `1` | `1` | BM25 search does not exclude auto-load skills | None | +2,500 duplicate tokens on turn 1 |
| `ENSEMBLE_METADATA_ABSOLUTE_CAP` | `1` | `1` | Re-opens `dropped == len(variable_keys)` escape hatch | None | +2,600 tokens; metadata cap bypassed |
| `ENSEMBLE_PROC_LOGS_BOUND` | `1` | `1` | proc_logs allows up to legacy 5,000 lines | None | Worst-case ~100k tokens per read |
| `ENSEMBLE_TOKEN_COUNT_MEMOIZE` | `1` | `1` | Disables message-content memoization | None | Blocking CPU loop returns (637 ms / 150 msgs; 122.9 ms probe) |
| `ENSEMBLE_HISTORICAL_TOOL_COMPACT` | `1` | `1` | ToolMessages passed verbatim regardless of turn age | None | +5,000–50,000 tokens per session |
| `ENSEMBLE_BLUEPRINT_STABLE_ID` | `1` | `1` | Blueprint messages assign random UUIDs | None | Checkpoint bloat returns |
| `ENSEMBLE_BLUEPRINT_AUDIENCE` | `1` | `1` | Bypasses audience matching; threshold reverts to 0.30 | None | More blueprints inject; column remains inert |
| `ENSEMBLE_TWO_TIER_REGISTRY` | `0` | `"shadow"`/`"1"`| Binds all tools directly (monolithic schema) | None | +19,593 schema tokens/turn |
| `ENSEMBLE_TURN_RUNTIME_BLOCK` | `1` | `1` | Reverts to appending dynamic fields to SystemMessage | None | SystemMessage byte-stability lost; cache misses |
| `ENSEMBLE_PROMPT_CACHE` | `1` | `1` | Strips `cache_control` breakpoints from all payloads | None | Provider prompt cache hits drop to 0% |

---

### 6.4 Coherence & Compound Risk Analysis

1. **Compactor Provenance vs. History Compactor Idempotence:**
   - *Resolution:* A shared constants file `daemon/tools/_compactor_constants.py` defines `COMPACTION_PREFIXES = ("compacted:", "Tool output compacted:")`. The historical compactor checks for both prefixes before executing, preventing double-compaction.
2. **Two-Tier Registry vs. Prompt-Cache BP1:**
   - *Resolution:* Tool tier assignments are frozen at process startup for each `(agent_id, version_tag)` pair. Telemetry re-ranking occurs strictly on daemon restart with minimum 7-day dwell times.
3. **Blueprint Single-Ownership Across Phases:**
   - *Resolution:* Sequential phase ownership:
     - Phase 0 implements P3 (progressive disclosure text) in `context_messages.py`.
     - Phase 1 implements P4a (stable IDs & observed guard) in `context_block.py` and `context_messages.py`, plus P2 (audience column migration and threshold 0.55).
4. **Metadata Cap vs. Agent Instructions & POK §4.8 AC6/AC15:**
   - *Resolution:* Priority-ordered shedding ensures operational keys (`blueprint_active`, `upgrade_policy`, `plane_workspace_discipline`) are preserved first. Dropped keys are surfaced in a visible audit footer: `[metadata: K keys dropped: ...]`. This supersedes POK §4.8 AC6/AC15 by making the section cap absolute.
5. **Turn Runtime Relocation vs. Prefix Stability:**
   - *Resolution:* The `[SYSTEM CONTEXT: Turn Runtime]` block is placed strictly *after* BP3, immediately before the active turn's human message. The entire prefix preceding BP3 is byte-identical across turns.
6. **Turn Runtime × `_apply_post_cache_appends` Legacy Duplicate Hazard:**
   - *Hazard:* `_apply_post_cache_appends` legacy duplicate injection.
   - *Risk:* Dynamic fields (time, language, allowed_models, context_key, platform_context) injected twice if old appenders remain active alongside Turn Runtime.
   - *Mitigation:* Wave 2 trims `daemon/services/instance_lifecycle.py:1314-1337` to retain only `append_context_injection_defense`; the remaining 5 appenders are retired in favor of the `[SYSTEM CONTEXT: Turn Runtime]` block.

---

## 7. Phased Implementation Seams & Verification Plan

### 7.1 Seam-to-Phase Ownership Matrix
To guarantee the **Single-Ownership invariant (REJECT-grade)**, every codebase file **edit** is claimed by exactly ONE phase task. Sequential modifications across phases are permitted when explicitly documented with a supersedes/extends note:

```
  Wave 0 (Phase 0: Quick Wins)
  ├── daemon/tools/instance.py (docstring slimming for spawn/send; sole docstring owner)
  ├── daemon/tools/_tail_truncate.py (new module: creates head+tail truncation logic; consumed by QW6, wrapped by Wave 1 _output_compactor.py)
  ├── daemon/tools/bash.py (initial edit: adopts _tail_truncate.py + ANSI strip; eliminates front-slice)
  ├── daemon/tools/proc_tools.py (initial edit: consumes _tail_truncate.py + line cap)
  ├── daemon/services/context_messages.py (P3 progressive disclosure text & P1 metadata cap closure)
  ├── daemon/services/skill_identity_dedupe.py (QW4 turn-1 skill dedup pre-exclusion)
  └── daemon/services/skill_search_service.py (adds exclude_ids to search signature)

  Wave 0.5 (Phase 1a: Blueprint scope-trim for tool-less roles)
  ├── daemon/services/context_messages.py (sequential edit: Phase 1a scope-trim branch wiring — owner Phase 1a; sequential over Phase 0 QW3/QW5)
  ├── daemon/_env_flag.py (new — owner Phase 1a)
  ├── daemon/_token_encoder.py (new — owner Phase 1a; neutral leaf, owns the only in-process cl100k_base encoder)
  ├── daemon/loader.py:1249-1251 (publish_encoder at boot — owner Phase 1a; sequential over loader)
  ├── daemon/services/_blueprint_scope.py (new — owner Phase 1a)
  ├── daemon/tools/_schema_registry.py (one-line env-flag swap only — owner Phase 1a; sequential over Phase 0 QW1)
  ├── daemon/tools/_tail_truncate.py (one-line env-flag swap only — owner Phase 1a; sequential over Phase 0 QW2)
  ├── daemon/tools/proc_tools.py (one-line env-flag swap only — owner Phase 1a; sequential over Phase 0 QW6)
  └── daemon/services/skill_identity_dedupe.py (one-line env-flag swap only — owner Phase 1a; sequential over Phase 0 QW4)

  Wave 1 (Phase 1: Compactor, History & Identity)
  ├── daemon/tools/_compactor_constants.py (new module: shared marker constants)
  ├── daemon/tools/_output_compactor.py (new module: domain heuristic state machines)
  ├── daemon/tools/bash.py (sequential edit: wires the domain compactor between line 1799 and line 1825)
  ├── daemon/tools/proc_tools.py (sequential edit: wires the domain compactor between line 2761 and line 2772)
  ├── daemon/compaction.py (adopts _tail_truncate.py on front-slice paths 1755, 1798, 1810, 1958, 1976)
  ├── daemon/loader.py (message-content memoization _MESSAGE_TOKEN_CACHE)
  ├── daemon/graph.py (sequential edit 1: read-time historical ToolMessage stubbing & precall gate)
  ├── daemon/services/context_block.py (sequential edit 1: extends _stable_id_for with kind "blueprint")
  ├── daemon/services/context_messages.py (sequential edit: P4a stable ID hook & blueprint supersede)
  ├── daemon/repositories/blueprint/models.py (adds audience: str = "both")
  ├── daemon/manager.py (adds PG column mirror in _ensure_postgres_columns)
  └── daemon/migrations/versions/20261130_000001_add_blueprint_audience.sql (P2 SQLite migration)

  Wave 2 (Phase 2: Two-Tier Registry & Prompt Caching)
  ├── daemon/tools/_tier_registry.py (new module: tier assignment & deterministic frequency-first ranking)
  ├── daemon/tools/instance.py (sequential edit 2: create_instance_tools two-tier filter & execute_tool factory)
  ├── daemon/tools/help.py (extends existing tool_help with size cap & Tier-2 routing hints)
  ├── daemon/services/instance_lifecycle.py (_apply_post_cache_appends extracts dynamic appenders)
  ├── daemon/services/context_block.py (sequential edit 2: extends _stable_id_for with kind "turn_runtime")
  └── daemon/graph.py (sequential edit 2: _get_request_payload prompt cache breakpoints & denylist)
```

### 7.2 Non-Vacuity Verification & Testing Strategy
Every phase requires automated test proofs adhering to project conventions:
- **Compactor Golden Output Tests:** Pytest pass/fail fixtures, git diff/status/log fixtures, and grep fixtures. Non-vacuity proof: Mutating a regex in the heuristic state machine must cause the corresponding test to fail RED.
- **Fail-Closed Authorization Test:** Verifies that `execute_tool` strictly rejects unpermitted tools, unknown tools, and handles `allowed_tools=None` vs explicit sets without raising `TypeError`.
- **Pairing Invariant Test:** Verifies that after read-time history compaction, 100% of `ToolMessage`s match their originating `AIMessage.tool_calls` IDs with zero orphaned or un-paired calls.
- **Turn Runtime Behavior-Equivalence Gate:** Asserts that the `[SYSTEM CONTEXT: Turn Runtime]` block contains semantically identical content blocks to legacy `_apply_post_cache_appends` output when toggled between `ENSEMBLE_TURN_RUNTIME_BLOCK=1` and `0`.
- **Cache-Stability Assertion Test:** Executes 5 sequential mock turns; asserts that `sha256(prefix_up_to_BP3)` is identical across all turns.
- **FC9 Schema Budget Test:** Asserts that Tier-1 schema tokens for all 5 core roles satisfy `tokens <= 4,500` and `growth_pct <= 0.25` under canonical `sort_keys=True` serialization.
- **CPU Latency Benchmark:** Asserts that `estimate_messages_tokens` on a 75-message fixture completes in $< 10\text{ ms}$ (verifying elimination of the blocking loop; recorded benchmarks: 637 ms / 150 msgs, 845 ms / 510 msgs, 122.9 ms probe).
