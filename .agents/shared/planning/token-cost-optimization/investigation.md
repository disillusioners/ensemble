# Token Cost Optimization & Reduction — Investigation

**Metadata**

| Field | Value |
|-------|-------|
| Date | 2026-11-29 |
| Worktree | /home/nea/ensemble-src-wt-token-cost-optimization |
| Branch | planning/token-cost-optimization |
| Status | investigation complete (read-only investigation; no code changes) |
| Scope | Read-only investigation + planning deliverable. Markdown only. |
| Author | technical-analysis worker (technical-analysis skill v1.2.0) |
| Sibling artifact | plan-overview.md (written concurrently by planner; not touched by this worker) |
| Question | Where do tokens go today across the agents-ensemble daemon, and which levers yield the largest reduction for the least risk? |
| Analysis depth | deep-dive |

---

## 1. Executive Summary — the token-cost picture in numbers

The agents-ensemble daemon spends tokens across four independent surfaces: command output returned by the Bash/proc tools, the per-turn context injection (blueprint + related-project metadata + skills), the tool schema serialized into every LLM request, and the conversation history carried across turns. The four topics (A–D) below are the four surfaces; none of them interact in a way that requires a single coupled change, but several compound.

### 1.1 Where tokens go today

| Surface | Today (per turn / per session) | Driver |
|---------|-------------------------------|--------|
| Bash tool output (bash.py) | up to ~37,500 tokens per call (150,000-char cap) | `daemon/tools/bash.py:1818` blunt `content[:150000]` front-slice |
| proc_logs (proc_tools.py) | up to ~100,000 tokens per read (5,000 lines / 4MB ring) | `_MAX_LOG_LINES = 5000` |
| Blueprint block (context injection) | ~6,240 tokens (25,000 chars) × every non-opt-out agent in a blueprint-active project (55 of 57 agent dirs in this worktree; opt-outs: blueprinter, kb-writer) | uncapped blueprint HumanMessage, threshold 0.30 |
| Related-project metadata (context injection) | ~4,096 tokens = **cap ceiling** from `POK_METADATA_SECTION_CAP_CHARS = 16,384` (not a live measurement); bypassed by allowlist hole in blueprint-active projects | `context_messages.py:1286` `or dropped == len(variable_keys)` |
| Turn-1 skill double-injection | ~2,500 tokens duplicated | `last_injected_skill_ids` unset on turn 1 |
| Tool schemas (leader) | 24,093 tokens (105 tools) | docstring serialization via `convert_to_openai_tool` |
| Tool schemas (developer) | 19,269 tokens (65 tools) | same |
| Tool schemas (tester) | 23,707 tokens (91 tools) | same |
| Tool schemas (reviewer) | 21,556 tokens (72 tools) | same |
| Tool schemas (wanderer) | 25,551 tokens (108 tools) | same |
| MCP tools (when active) | +12,000–18,000 tokens (73 tools) | MCP tool schemas |
| History token counting (per invocation) | 637 ms / 150 msgs and 845 ms / 510 msgs (recorded benchmarks); 122.9 ms / 75 msgs = UNVERIFIED local probe | `loader.py:1211-1425` re-encodes message content every turn |
| Historical ToolMessage content | 5,000–50,000 tokens/session | never compacted after N turns |

### 1.2 Headline savings per lever

| Lever | Surface | Tokens saved (per turn / per instance) | Risk | Effort |
|-------|---------|----------------------------------------|------|--------|
| A. Python output compactor (bash.py + proc_tools.py) | command output | 65–85% of test/build/git output (≈20k–30k tokens per heavy call) — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git), see phase1b-plan.md §1.2/§1.5/§8 | Low | Medium |
| B. Blueprint progressive disclosure (P3) | context injection | ~5,340 tokens/instance | Low | Low |
| B. Turn-1 skill dedup | context injection | ~2,500 tokens | Low | Low |
| B. Metadata absolute cap + role-gated allowlist (P1) | context injection | ~2,600 tokens (**ESTIMATE — verify with Phase-0 measurement harness**) | Medium | Medium |
| B. Stable blueprint message id (P4a) | context injection / checkpoints | checkpoint de-bloat (indirect) | Low | Medium |
| B. Blueprint audience tagging + threshold 0.30→0.55 (P2, **Phase 1 locked**) | context injection | folded into P3 projection (no separate savings line) | Medium | Medium |
| C. QW1 docstring-only slimming (`_full_doc_` pattern) | tool schemas | ≥3,800 tokens saved (docstrings alone 4,021–4,606) | Low | Low |
| C. Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry, Phase 2) | tool schemas | ~25k → ~4.5k (81.3% leader) per turn | Medium-High | High |
| D. Prompt caching instrumentation | provider cache | cache-hit ratio (no token-count change; latency/cost $) | Low | Medium |
| D. History token-count memoization (`ENSEMBLE_TOKEN_COUNT_MEMOIZE`) | history loader | ~600–845 ms → ~0 (latency, not tokens) | Low | Low |
| D. Historical ToolMessage compaction | history | 5k–50k tokens/session | Low-Medium | Medium |

### 1.3 Token budget ledger (surface → today → projected → delta)

Numbers are per-turn, per-instance unless marked. "Projected" assumes all recommended levers land. Reductions are additive within a surface but **not** across surfaces (a token saved in bash output is not a token saved in tool schema).

| Surface | Today | Projected | Delta | % |
|---------|-------|-----------|-------|---|
| Command output (heavy test/build call) | ~37,500 tok | ~5,600–13,100 tok | 24,400–31,900 | 65–85% (HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git) — see phase1b-plan.md §1.2/§1.5/§8) |
| Persistent context (blueprint + metadata + skills) | 19,696 tok | 9,260 tok | ~10,436 | ~53% |
| Tool schemas (leader, no MCP; full OpenAI schema JSON, `sort_keys+compact`, `cl100k_base`) | 24,093 tok | ~4,500 tok | ~19,593 | 81.3% |
| Tool schemas (wanderer, with MCP) | 25,551 + 12k–18k ≈ 40k tok | ~4,500 tok | ~35,500 | ~89% |
| History token counting (recorded benchmark 637 ms / 150 msgs) | 637 ms | ~0 ms (memoized) | ~637 ms | ~100% (latency) |
| Historical ToolMessage (multi-turn session) | 5k–50k tok | stubbed | 5k–50k | up to 100% of stale output |

**Persistent-context arithmetic (R1):** today = 6,240 (blueprint) + 4,096 (metadata cap ceiling) + 2,500 (turn-1 skill dup) + 6,860 (other) = **19,696 tok**; projected after P3 + turn-1 dedup + P1 = 900 + 1,500 + 0 + 6,860 = **9,260 tok**; delta = **~10,436 tok (~53% reduction)**.

### 1.4 Bottom line

The three highest-leverage, lowest-risk levers are **A (output compactor)**, **B-P3 (blueprint progressive disclosure)**, and **B-turn-1-dedup** — together they remove roughly 30k tokens per heavy turn and 7.8k tokens of persistent context per instance with no DB migration and no license. The **C (Two-Tier Tool Registry)** lever is the single largest (81.3% of schema tokens) but carries the highest risk (prompt-cache invalidation, tool-routing correctness) and should land after telemetry (`tool_usage_daily`) has 7 days of data. **D** is mostly latency + provider-cache money, not token count, plus one session-level compaction lever (5k–50k/session).

---

## 2. Topic A — Command Output Compaction & rtk Analysis

### 2.1 Current state

**`daemon/tools/bash.py` — line 1818 (blunt cap + front-slicing bug).**

- Cap: `150,000` characters ≈ 37,500 tokens (`content[:150000]`).
- Zero domain filtering, zero line limits, zero ANSI stripping.
- **FATAL front-slicing bug:** `content[:150000]` discards the **TAIL**. In test runs, builds, and most CLI tools, the summary, failure count, and exit status live at the very bottom. The LLM receives 150k chars of setup logs and is blind to the actual failure. This is the single most damaging defect in the output path: it converts a verbose-but-informative run into a useless wall of setup text followed by silence.

**`daemon/tools/proc_tools.py` — proc_logs.**

- `_MAX_LOG_LINES = 5000` lines from a 4MB ring buffer ≈ 100,000 tokens.
- No compaction, no tail-priority, no ANSI stripping.

**Bash runs `/bin/sh` (dash), not bash.** Bash-only syntax (e.g. `${PIPESTATUS[0]}`) fails; rc must be captured via a bash script wrapper. This is why the shell-wrapper option for rtk is broken (see 2.3).

### 2.2 rtk heuristic analysis — what to borrow, what not to

rtk (https://github.com/rtk-ai/rtk) is a Rust CLI proxy reporting 60–90% token reduction (**externally sourced — unverified in the local worktree**; see `.agents/shared/planning/tokeneconomizer-study/evidence-external.md`). Its heuristics are worth borrowing as **spec**, not as a dependency:

| Domain | rtk heuristic | Borrow? | Rationale |
|--------|---------------|---------|-----------|
| pytest (passing) | collapse to 1 line: `Pytest: 142 passed in 3.12s` (99% saving) | Yes | Highest-value single heuristic; trivially implementable in Python |
| pytest (failing) | hide captured stdout/stderr; strip warnings summary; preserve failing test header `[FAIL] test_name`, `file.py:line`, exact `E AssertionError` | Yes | Preserves the diagnostic signal the LLM actually needs |
| git diff | stat header + hunk context line budget (max 2–3 unchanged lines, 100 lines/hunk, 300–500 line total cap) with reverse recovery hints | Yes (budget numbers) | Diff is the #2 cost driver after test output |
| git status | `--porcelain -b`; strip command advice; preserve detached HEAD and rebase/merge conflict state headers | Yes | Porcelain is already the compact form; rtk just enforces it |
| git log | default `-10` cap; single-line format (`%h %s (%ar)`); 3-line body limit | Yes (cap + format) | Unbounded `git log` is a common token bomb |
| ls / find / grep | collapse noise dirs (`.git`, `node_modules`, `__pycache__`); group grep matches by file | Yes | Cheap, high-value noise reduction |

**What NOT to borrow:**

- The Rust binary itself (host install, multi-arch maintenance, BUSL licensing — see 2.3 option 1).
- rtk's fixed strategy. External study (TokenEconomizer, `.agents/shared/planning/tokeneconomizer-study/evidence-external.md`): RTK cut cost on Django but **raised** it on SymPy. Cost control must adapt per repository. A single fixed heuristic set will regress on some repos; the compactor must be command-aware and fall back to tail-preserving truncation when no domain rule matches.

### 2.3 Options evaluated

| Option | Description | Pros | Cons | Verdict |
|--------|-------------|------|------|---------|
| (1) Native rtk binary | Install rtk on the host, invoke as proxy | Proven 60–90% reduction (externally sourced / unverified locally); battle-tested heuristics | Requires host binary install (violates self-install philosophy); multi-arch maintenance; BUSL engine licensing (external, unverified locally); breaks on hosts without the binary | Rejected |
| (2) Shell wrapper | Alias/wrapper injecting rtk into the shell | No new binary in daemon process | **Broken:** `create_subprocess_shell` runs `/bin/sh` (dash), bypassing `.bashrc` aliases; `create_subprocess_exec` bypasses the shell entirely. Bash-only syntax (`${PIPESTATUS[0]}`) fails under dash | Rejected |
| (3) Custom Python output compactor middleware in `daemon/tools/_output_compactor.py` | Pure-Python post-processing of captured stdout/stderr | Zero host prerequisites; intercepts both exec and shell paths; <2ms overhead; tail-preserving truncation (head 15k + tail 12k); 65–85% reduction on test/build/git outputs — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git), per-family restatement in phase1b-plan.md §1.2/§1.5/§8; no license | Must be maintained in-repo; heuristic quality depends on implementation | **Winner** |

### 2.4 Recommendation, expected savings, risks

**Recommendation: Option (3)** — implement `daemon/tools/_output_compactor.py` as a pure-Python middleware invoked by both `bash.py` and `proc_tools.py` before the result is returned to the graph. Phase 0 introduces the dedicated helper **`daemon/tools/_tail_truncate.py`** (created by QW2, consumed by QW6/`proc_tools.py`); Phase 1 wraps/supersedes it with `_output_compactor.py` (domain heuristics added on top of the same head+tail primitive). All token estimates in this investigation are to be verified by the **Phase-0 token-measurement harness** (`sort_keys+compact` JSON + `cl100k_base`); the golden prompt/tool-selection smoke test is a Phase-0 owned task.

**Design invariants:**

1. **Tail preservation is non-negotiable.** Replace `content[:150000]` with `head 15,000 chars + tail 12,000 chars` (with a `[… N chars omitted …]` marker). This fixes the front-slicing bug regardless of domain heuristics — even an unknown command keeps its summary.
2. **Domain rules are opt-in and command-keyed.** Detect command family (pytest, git diff, git status, git log, ls/find/grep) from the invoked command string; apply the rtk-style compaction; on no match or any exception, fall back to tail-preserving truncation. Never raise from the compactor (it sits on the tool result path).
3. **ANSI stripping** applied to all output (regex over `\x1b\[[0-9;]*m` and OSC sequences) — cheap, removes noise that inflates token counts and confuses the model.
4. **Line caps** per domain (e.g. git log default 10; grep grouped by file with a per-file cap).
5. **proc_logs** gets the same compactor + a reduced default line cap (e.g. 200 lines) with an explicit `--all`/`tail` opt-in for full output, so the 100k-token read becomes the exception, not the default.

**Kill switches (INV-9 / Tail Preservation):** `ENSEMBLE_BASH_COMPACT=0` is the active kill switch, disabling ONLY the ANSI strip and per-domain line cap; **head+tail truncation is ALWAYS on and cannot be switched off**. (Note: `ENSEMBLE_BASH_TAIL_PRESERVE` is an anti-pattern guard / rejected toggle, not an active switch — there is NO switch that reverts head+tail to legacy front-slicing).

**Expected savings:** 65–85% on test/build/git output; a heavy pytest run that today costs ~37,500 tokens drops to ~5,600–13,100 tokens. ANSI stripping alone is typically 5–15%. **Restated 2026-11-30 (per-family, measured, CORPUS-RELATIVE — the 65–85% figure above is PARTLY SUPPORTED for pytest and REFUTED for git; see `phase1b-plan.md` §1.2/§1.5/§8 — this line is dated evidence otherwise unchanged):** pytest ~60–85 % · pytest `--collect-only` ~100 % of the node-list payload (≈39 % of corpus tokens) · git diff ~3 % only · grep ~4 % without a per-file cap · ls/find no measured basis · git status/log unmeasured (zero corpus files).

**Risks:**

- Heuristic over-compaction hiding a diagnostic the LLM needs. Mitigation: preserve failing-test headers, exact assertion lines, exit codes, and diff stat headers unconditionally; make compaction reversible via a "show full output" flag on the tool.
- Command-family mis-detection (e.g. a script named `pytest-foo.sh`). Mitigation: detect on the actual executable + args, not substring; fall back to tail-preserving truncation on ambiguity.
- BUSL/licensing: avoided entirely by pure-Python implementation (no rtk code vendored).

---

## 3. Topic B — Blueprint & Context Injection Bloat

### 3.1 Corrected premises

Two older premises in the explorer notes are wrong and must not drive design:

1. **`context_injection_mode` has been deleted.** Only HumanMessages mode exists (`instance_lifecycle.py:1276` — "HumanMessages mode is the only mode now (ADR-8)"; 1273 was a stale line reference). The HumanMessages persistence/read path that keeps blueprint context in checkpoints is `persistence.py:1164` (`_CONTEXT_KINDS` frozenset including `"blueprint"`). Any proposal that branches on an injection mode is dead code on arrival.
2. **The 74k-token figure is a historical, whole-project-JSON pre-cap basis (408,809 B).** Related-project metadata now has a `POK_METADATA_SECTION_CAP_CHARS = 16,384` cap that bounds non-allowlisted JSON to a ~4,096-token **cap ceiling** (not a live measurement). For blueprint-active projects the allowlisted keys expand the section beyond 16,384 chars. The real, current bloat is the blueprint block and the metadata **allowlist hole**, not the raw metadata size.

**Token-count basis (one basis used throughout):** all token figures are rendered-section characters converted via `cl100k_base`; schema figures are the **full OpenAI tool-schema JSON** serialized `sort_keys+compact` (plain `json.dumps` shifts ~7%). The Phase-0 token-measurement harness is the verification basis for every estimate in this document.

### 3.2 Measured bloat

**(a) Uncapped Blueprint block — ~25,000 chars / ~6,240 tokens**, injected verbatim into every non-opt-out agent in a blueprint-active project (55 of 57 agent dirs in this worktree; opt-outs: blueprinter, kb-writer) unconditionally. No role scoping; threshold 0.30 admits 5 blueprints. This is the largest single persistent-context cost.

**(b) Metadata allowlist hole — `context_messages.py:1286`.** The escape hatch `or dropped == len(variable_keys)` allows **all 11 allowlisted keys** (`upgrade_policy`, `plane_workspace_discipline`, `deferred_key_rotation`, `plugin_*`, etc.) to bypass the 16,384-char section cap completely. The cap exists on paper but is defeated by the allowlist.

**SUPERSESSION (POK §4.8 AC6/AC15):** the `or dropped == len(variable_keys)` escape hatch was the **intentional recovery path** under POK §4.8 AC6/AC15 — it was not originally a bug. This investigation SUPERSEDES that behavior for blueprint-active projects: replace the unconditional escape hatch with **priority-ordered allowlist shedding + a role-gated allowlist**, enforcing an **absolute 16,384-char section cap**. There is ONE target behavior — the escape hatch does not survive; no alternative phrasing is under consideration.

**(c) Turn-1 skill double-injection — ~2,500 tokens duplicated** between auto-load skills and the BM25-injected skills block, because `last_injected_skill_ids` is not populated on turn 1. The same skill body is injected twice in the first turn of every session.

**(d) Blueprints have random uuid4 ids and no supersede mechanism** — frozen in checkpoints forever. A blueprint edit creates a new row; old rows remain referenced by in-flight checkpoints, so stale blueprint text persists in resumed sessions. This is a correctness/size problem, not just a cost problem. P4a fixes it by extending the existing stable-id composer (see §3.3).

### 3.3 Proposals P1 / P2 / P3 / P4a

| ID | Proposal | Savings (per instance) | Migration? | Risk |
|----|----------|------------------------|------------|------|
| P3 | Progressive disclosure for blueprints: title + 200-char summary + `blueprint_get` pointer | ~5,340 tokens | None | Low |
| (bonus) | Turn-1 skill dedup (populate `last_injected_skill_ids` on turn 1) | ~2,500 tokens | None | Low |
| P1 | Priority-ordered allowlist shedding + role-gated allowlist + **absolute 16,384-char section cap** (supersedes POK §4.8 AC6/AC15 escape hatch) | ~2,600 tokens (**ESTIMATE — Phase-0 harness**) | None | Medium |
| P4a | EXTEND existing `_stable_id_for` (`daemon/services/context_block.py:92`) with kind `"blueprint"` (plus `"turn_runtime"` in Phase 2); add rows to the id-format table | checkpoint de-bloat (indirect) | None | Low |
| P2 (**Phase 1 locked**) | Blueprint audience tagging + threshold 0.30 → 0.55 | folded into P3 projection (no separate savings line) | Schema change | Medium |

**Combined before/after (persistent context):**

| Component | Today | Projected | Delta |
|-----------|-------|-----------|-------|
| Blueprint block | 6,240 tok | 900 tok (title+summary+pointer) | 5,340 |
| Metadata (allowlist hole closed) | 4,096 tok (cap ceiling; bypassed → higher in practice) | 1,500 tok | ~2,600 (ESTIMATE — Phase-0 harness) |
| Turn-1 skill double-injection | 2,500 tok (duplicated) | 0 (deduped) | 2,500 |
| Other persistent context (project, shared context, skills base) | 6,860 tok | 6,860 tok (unchanged) | 0 |
| **Total persistent context** | **19,696 tok** (= 6,240 + 4,096 + 2,500 + 6,860) | **9,260 tok** (= 900 + 1,500 + 0 + 6,860) | **~10,436 tok (~53%)** |

**Landing order within B (P2 Phase 1 locked):** Phase 1 = P3 + turn-1 dedup (no migration, 5,340 + 2,500 = 7,840 tok/instance) + P2 (audience tagging + threshold, folded into P3) + P4a (`"blueprint"` stable id, checkpoint-reuse correctness); then P1 (medium risk, allowlist rework).

---

## 4. Topic C — Dynamic Toolcall System & Tool Schema Costs

### 4.1 Measured schema tokens per role

| Role | Tools | Schema tokens | Notes |
|------|-------|---------------|-------|
| leader | 105 | 24,093 | highest tool count among core roles |
| developer | 65 | 19,269 | |
| tester | 91 | 23,707 | |
| reviewer | 72 | 21,556 | |
| wanderer | 108 | 25,551 | plus MCP delta when active |
| + MCP tools (when active) | +73 | +12,000–18,000 | added on top of role baseline |

**Serialization basis (INV-5):** all schema-token figures are the **full OpenAI tool-schema JSON** serialized `sort_keys+compact` and counted with `cl100k_base`; plain `json.dumps` shifts ~7%. The role figures above are measurements; the QW1 and Two-Tier targets below are estimates pending Phase-0 harness verification.

### 4.2 Root cause

Tool schemas are serialized verbatim from the **docstrings** of the tool functions via `convert_to_openai_tool`. Two tools dominate:

- `spawn_instance` — 3,095 tokens
- `send_message` — 2,524 tokens

Together the **full** schemas consume **5,619 tokens = ~22–30% of the entire schema budget** for every role that has them (`spawn_instance` 3,095 full-schema tokens; `send_message` 2,524 full-schema tokens). QW1's measured breakdown: the **docstrings alone** account for 16,090–18,423 chars ≈ **4,021–4,606 tokens**; the remainder up to 5,619 is parameter `Field(description=)` text, which is **model-facing and preserved**. QW1's target is therefore **docstring-only slimming, ≥3,800 tokens saved** — not removal of parameter descriptions. The docstrings carry internal developer architecture docs, incident notes, ASCII flowcharts, and examples that should not be on the wire. Implementation MUST use the repository `_full_doc_` pattern so `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` cleanly swaps `__doc__`/`_full_doc_` at schema assembly time (no unimplementable "move out of source and revert via flag").

### 4.3 Telemetry

- `tool_usage_daily` table (v0.31.25): columns `{day, project_id, tool_name, agent_id, call_count, updated_at}`, PK `(day, project_id, tool_name, agent_id)`.
- Important join caveat: `tool_name` is an **individual tool**, while `meta.json` `tools.allow` lists **categories** — categories must be expanded before joining to `tool_usage_daily`.
- Tap point: `tool-usage-metrics-p1` middleware in `graph.py:14518`.
- Tier assignment for the Two-Tier split follows the **Deterministic Frequency-First Tier Assignment Predicate**:
  ```python
  # Deterministic Frequency-First Tier Assignment Predicate:
  # 1. Hot Tool Rule: Any tool with Σcalls_7d >= 3 (HOT_CALL_THRESHOLD) is assigned to Tier 1 regardless of schema weight (avoids routing hops on hot tools).
  # 2. Heavy Tool Rule: For remaining tools (Σcalls_7d < 3), tools with schema_weight > 250 tokens are routed to Tier 2 (captures 82% of schema weight).
  # 3. Light Tool Packing: Remaining tools (Σcalls_7d < 3 and schema_weight <= 250) are packed into Tier 1 ascending by schema_weight until Tier-1 budget (<=4,500 tokens) is reached; any overflow moves to Tier 2.
  ```
  Tools with high call frequency remain bound in Tier 1 to avoid routing hops; heavy cold tools move to Tier 2.

**FC9 tool-schema budget rule (governance):** `growth_tokens <= max(10_000, 0.25 × baseline_tokens)` AND `growth_pct <= 0.25`; baseline and present legs must use the same serialization form (`sort_keys+compact` vs plain `json.dumps` shifts ~7%). Any schema growth must be measured against this rule.

### 4.4 Two-Tier Tool Registry design (Hybrid Seed + 7-Day Telemetry)

- **Tier 1 (bound):** 10–15 core tools per role, bound directly to the LLM as OpenAI tools (full schema). These are the high-frequency, low-schema-weight tools. Feasibility target: Tier-1 ≤ 4,500–5,500 tok **post-QW1** (verify with Phase-0 harness).
- **Tier 2 (routed):** 73+ MCP tools and specialized tools invoked via `execute_tool(name, args)` + the **extended existing** `tool_help` at `daemon/tools/help.py:166` — signature `tool_help(tool_name: str | None = None, category: str | None = None)`. **Phase 2 extends this existing tool; it does NOT create a second/colliding tool.** Only the dispatcher's tiny schema (~a few hundred tokens) is on the wire; the per-tool schema is fetched on demand. **Routed calls record the INNER tool name in history** (not the dispatcher name), so telemetry and replay stay attributable.

**Projected reduction:** leader 24,093 → 4,500 tokens per turn = **81.3%** (full-schema JSON, `sort_keys+compact`, `cl100k_base` basis); a typical role ~25,000 → ~4,500; wanderer with MCP ~40,000 → ~4,500 (~89%). Estimates pending Phase-0 harness verification.

**Risks:**

- Prompt-cache invalidation: changing the bound tool set changes the tool-block prefix; provider caches keyed on the prefix will miss until re-warmed. Mitigation: land the split in one shot per role, not incrementally; measure cache-hit ratio before/after.
- Tool-routing correctness: `execute_tool` must resolve names unambiguously and return the same result shape as a bound call, including errors. Needs a contract test per tool, plus a **post-flip golden-task parity gate** (routed vs bound result parity) at the Phase-2 flip.
- Latency: an extra round-trip for tier-2 calls. Mitigation: only route low-frequency tools; keep hot tools bound.
- `tool_help` (extended, `daemon/tools/help.py:166`) must be accurate and cheap — it becomes the discovery surface.

**Prerequisite:** 7 days of `tool_usage_daily` data so the split is data-driven, not guessed. **Phase 2** work item; QW1 docstring slimming lands earlier (with QW2) and reduces the baseline before the split.

---

## 5. Topic D — Additional Token Reduction Levers

### 5.1 Prompt caching

Provider prompt caching (OpenAI/Anthropic) is **currently un-instrumented**. Two blockers:

1. **Dynamic timestamps** (microsecond ISO stamps) and **context-key UUIDs** in the system prompt break prefix caching across instances and restarts. The cache key changes every turn, so the cache never hits.
2. No `cache_control: {"type": "ephemeral"}` breakpoints are inserted. Breakpoints can be placed at the tail of: tools block, static persona block, context block.

**Supporting evidence (corroborating):** stable context blocks (project, shared-context, auto-load skills) stay at the top in identical order across runs; the base SystemMessage retains only static persona and `append_context_injection_defense` (100% byte-frozen prefix); runtime-dependent sections (microsecond timestamp, context-key UUID, user language, platform context, and allowed-models) are isolated into `[SYSTEM CONTEXT: Turn Runtime]` after BP3; BM25-injected dynamic skills are evaluated per turn. `PromptCache` is no-TTL and can pin an empty tools-doc if an agent is first-spawned cold.

**Hybrid two-slot context model:** `persistent_msgs` (built once, checkpointed) + `ephemeral_msgs` (rebuilt per turn). `ephemeral_msgs` is **unused and NOT needed for P4a — no P4a design depends on it**; the earlier "ideal first consumer of the ephemeral slot" designation is superseded. Blueprint injection stays **once-per-instance inside the cached prefix** (before BP3), superseding **only when the underlying blueprint row changes**; it is not an ephemeral-slot consumer. The blueprint HumanMessage is built **without an id** — the only context kind affected by stale-message noise. P4a fixes this by extending `_stable_id_for` (see §3.3).

**Action:** strip dynamic fields from the cacheable prefix; insert breakpoints; measure cache-hit ratio. No token-count change, but real $ and latency savings, and it compounds with every other lever (a smaller prefix caches better and cheaper).

### 5.2 History compaction

Inefficient token counting in `loader.py:1211-1425` — `estimate_messages_tokens` **re-encodes message content strings on every turn**. Note: **tiktoken caches the encoder internally via its module-level `ENCODINGS` registry (`registry.py:67-68`)**; encoder-instance caching is NOT the missing piece. The real CPU hotspot is the repeated re-encoding of content strings. Recorded benchmarks: **637 ms / 150 msgs** and **845 ms / 510 msgs**. The `122.9 ms / 75 msgs` figure is an **UNVERIFIED local measurement from Wanderer's probe** and is not the authoritative timing basis.

**Action (`ENSEMBLE_TOKEN_COUNT_MEMOIZE`):** add message-level token-count memoization keyed by `(message.id, content_hash)`; recompute only for new/changed messages. Expected: ~600–845 ms → ~0 ms (or single-digit ms) for the common case. This is a latency defect, not a token defect, but it sits on every turn and blocks the event loop.

### 5.3 Historical ToolMessage compaction

After N turns (N ≥ 2), historical `ToolMessage.content` (>500 chars) can be replaced with a lightweight stub `[Tool output compacted: …]`, preserving the `tool_call_id` pairing invariant. Saves **5,000–50,000 tokens per multi-turn session**.

**Invariants that must hold:**

- `tool_call_id` pairing must be preserved (the stub replaces content only; the id stays).
- Only historical messages (N ≥ 2 turns back) are compacted; the most recent tool results stay verbatim so the model can still reason about them.
- Compaction must be reversible or at least non-destructive to the checkpoint (compact at read time, not write time, so the original is recoverable).

### 5.4 Bounded surfaces (already bounded — do not touch)

- POK: 2,900 chars / ~700 tokens — strictly bounded.
- RAG memory: 2,000 tokens — strictly bounded.

These are already disciplined; no change needed. They are listed here to prevent scope creep into surfaces that are not the problem.

### 5.5 Pre-existing front-slice paths in `daemon/compaction.py` (INV-9)

A second, independent family of front-slicing truncations already exists in `daemon/compaction.py`:

| Line | Path | Behavior |
|------|------|----------|
| `:1755` | function signature | `max_tool_response_chars = 2000`, `max_human_message_chars = 4000` defaults |
| `:1798` | Tool message truncation | `content[:max_tool_response_chars] + "[...truncated]"` |
| `:1810` | Human message truncation | `content[:max_human_message_chars] + "[...truncated]"` |
| `:1958` | grouped Tool message truncation | `msg.content[:max_tool_response_chars] + "[...truncated]"` |
| `:1976` | Tool message truncation (return path) | `content[:max_tool_response_chars] + "[...truncated]"` |

These front-slice Tool/Human messages to 2,000 chars (4,000 for Human), discarding the tail — the same defect class as §2.1. They **must be covered under the Tail Preservation invariant** alongside the bash/proc paths.

**Phase-1 task:** switch `daemon/compaction.py` truncation from front-slice to head+tail (head 1,500 + tail 500 within the same char budget is the safer default), with kill switch `ENSEMBLE_COMPACTION_TAIL_PRESERVE`. An explicit carve-out is permitted **only** where the truncated content is a compaction summary intended to be read front-first; absent such a documented intent, head+tail is the default. Setting `ENSEMBLE_COMPACTION_TAIL_PRESERVE` to `0` must not reintroduce a bare front-slice for non-summary content.

---

## 6. Cross-Topic Synthesis

### 6.1 Interaction effects

| Pair | Interaction |
|------|-------------|
| A (output compactor) × D.5.3 (historical ToolMessage compaction) | Compounding: A shrinks new tool output; D.5.3 shrinks the residue of old tool output. Together they address both the per-turn and per-session cost of tool output. |
| B (context injection) × D.5.1 (prompt caching) | Compounding: B shrinks the persistent prefix; D.5.1 makes the (now smaller) prefix cacheable. Smaller + cacheable = large $ win. |
| C (tool schemas) × D.5.1 (prompt caching) | Compounding: tool block is the cacheable prefix's first segment; shrinking it 81.3% (leader) makes cache writes cheaper and cache hits cheaper. |
| C (tool schemas) × FC9 budget rule | Governing: any schema growth must satisfy `growth_tokens <= max(10_000, 0.25 × baseline_tokens)` and `growth_pct <= 0.25`, same serialization form. The Two-Tier split must be measured against this rule before/after. |
| B.P2 (audience tagging + threshold) × B.P3 (progressive disclosure) | P3's pointer model assumes the agent can fetch the full blueprint on demand (`blueprint_get`); P2's audience tagging decides who even sees the pointer. **Both are Phase 1 locked**; P2 is folded into P3's projection (no separate savings line). |
| QW1 (docstring slimming) × C (Two-Tier Registry) | QW1 shrinks the full-schema baseline before the split; Tier-1 ≤4,500–5,500 tok feasibility is assessed **post-QW1**. QW1 lands early (with QW2), C in Phase 2. |
| A (compactor) × rtk fixed-strategy hazard | Risk: a fixed heuristic regresses on some repos (TokenEconomizer: RTK raised cost on SymPy). Mitigation: command-keyed rules + tail-preserving fallback. |

### 6.2 Landing order (phase-labelled)

**Phase 0 — measurement + primitives:**
1. **Phase-0 token-measurement harness** (`sort_keys+compact` JSON + `cl100k_base`); golden prompt/tool-selection smoke test is a Phase-0 owned task; baseline FC9 check only (full FC9 CI-gate enforcement is Phase 2).
2. **QW2 — `daemon/tools/_tail_truncate.py`** (head+tail primitive; fixes the front-slicing correctness bug first), consumed by QW6/`proc_tools.py`.
3. **QW1 — docstring-only slimming** (`_full_doc_` pattern; ≥3,800 tok target) — lands early, alongside QW2.

**Phase 1:**
4. **`_output_compactor.py`** wraps/supersedes `_tail_truncate.py` (domain heuristics on the same head+tail primitive) for `bash.py` + `proc_tools.py`.
5. **D.5.5 — `daemon/compaction.py` front-slice → head+tail** (kill switch `ENSEMBLE_COMPACTION_TAIL_PRESERVE`).
6. **B-P3 + turn-1 skill dedup** (no migration; 5,340 + 2,500 = 7,840 tok/instance).
7. **B-P2 — blueprint audience tagging + threshold 0.30 → 0.55** (Phase 1 locked; folded into P3).
8. **B-P4a — extend `_stable_id_for` with kind `"blueprint"`** (checkpoint-reuse correctness).
9. **D.5.2 — `ENSEMBLE_TOKEN_COUNT_MEMOIZE`** (message-level token-count memoization; latency).
10. **B-P1 — priority-ordered shedding + role-gated allowlist + absolute cap** (medium risk).

**Phase 2:**
11. **D.5.1 — prompt caching instrumentation** (depends on stable prefix from Phase 1; measure cache-hit ratio).
12. **B-P4a tail — add `"turn_runtime"` kind** to `_stable_id_for`.
13. **D.5.3 — historical ToolMessage compaction** (session-level; pairing-invariant tests).
14. **C — Two-Tier Tool Registry** (largest single win, highest risk; needs 7 days of `tool_usage_daily` data; extends `tool_help` at `daemon/tools/help.py:166`; post-flip golden-task parity gate). Full FC9 CI-gate enforcement.

### 6.3 What must land first and why

- **A first (Phase 0/1)**, because it fixes a correctness defect (front-slicing), not just a cost issue — every test/build run today is potentially blind to its own failure. Cost reduction is a side effect of fixing it; the Phase-0 `_tail_truncate.py` primitive lands before the Phase-1 `_output_compactor.py` wrapper.
- **B-P3 before B-P1**, because P3 needs no schema change and delivers most of B's savings; P1's allowlist rework is riskier and should be validated against the P3 baseline.
- **C last (Phase 2)**, because it requires 7 days of telemetry (`tool_usage_daily`) to make the split data-driven, and because it is the highest-risk change (prompt-cache invalidation, tool-routing correctness). Landing it before telemetry exists would be guessing.

### 6.4 Compounding savings (all levers, leader role, one heavy turn)

| Lever | Tokens removed | Cumulative |
|-------|----------------|------------|
| Baseline (leader, heavy turn, MCP inactive; full schema JSON, `sort_keys+compact`, `cl100k_base`) | 24,093 (schema) + 19,696 (context) + 37,500 (bash) ≈ 81,289 | — |
| + A output compactor | −24,400 (bash: 37,500 → 13,100) | 56,889 |
| + B-P3 + dedup | −7,840 (context) | 49,049 |
| + B-P1 | −2,600 (context; ESTIMATE) | 46,449 |
| + C Two-Tier Registry | −19,593 (schema; 81.3%) | 26,856 |
| + D.5.3 historical ToolMessage (session, not per-turn) | −5k–50k/session | (session-level) |

**Result:** a leader turn that today costs ~81.3k tokens of (schema + context + one heavy bash call) projects to ~26.9k — roughly a 3× reduction, before provider prompt caching. QW1 docstring slimming (≥3,800 tok) lands early and further reduces the schema baseline before C.

---

## 7. Risks & Constraints

### 7.1 Technical risks

- **Heuristic over-compaction (Topic A):** a compactor that strips the wrong lines hides failures from the model. Mitigation: preserve failing-test headers, exact assertion lines, exit codes, diff stat headers unconditionally; tail-preserving fallback; reversible via "show full output".
- **Command-family mis-detection (Topic A):** substring matching misclassifies. Mitigation: detect on executable + args; fall back on ambiguity.
- **Allowlist escape-hatch replacement (Topic B):** replacing the POK §4.8 AC6/AC15 intentional recovery path with priority-ordered allowlist shedding may drop metadata that an agent relied on. Mitigation: role-gated allowlist with an explicit per-role list; audit which agents actually consume each key; enforce absolute 16,384-char cap.
- **Blueprint supersede correctness (Topic B, P4a):** stable ids must not collide across blueprint generations; checkpoint resume must pick up the superseded row. Needs a migration-safety test.
- **Tool-routing correctness (Topic C):** `execute_tool` must match bound-call semantics including errors. Needs per-tool contract tests.
- **Prompt-cache invalidation (Topic C + D):** any change to the bound tool set or prefix ordering invalidates caches. Mitigation: batch changes per role; measure cache-hit ratio; accept a one-time miss.
- **Fixed-strategy cost regression (Topic A):** RTK raised cost on SymPy. Mitigation: command-keyed, repo-adaptive heuristics + tail fallback; no single global strategy.
- **Kill-switch inversion (Topic A / D.5.5):** `ENSEMBLE_BASH_COMPACT=0` is the active kill switch for bash cosmetics (disables only ANSI strip + line caps); head+tail is unconditional (`ENSEMBLE_BASH_TAIL_PRESERVE` is rejected as an active toggle to prevent front-slicing regression); `ENSEMBLE_COMPACTION_TAIL_PRESERVE` governs the compaction path without reintroducing bare front-slice for non-summary content.

### 7.2 Invariants that must hold

- `tool_call_id` pairing invariant (D.5.3): stubs replace content only, never the id.
- FC9 budget rule (C): `growth_tokens <= max(10_000, 0.25 × baseline_tokens)` and `growth_pct <= 0.25`, same serialization form.
- `context_injection_mode` is deleted — only HumanMessages mode exists (`instance_lifecycle.py:1276`; persistence/read path `persistence.py:1164`). Do not re-introduce a mode branch.
- POK (2,900 chars) and RAG memory (2,000 tokens) are already bounded — do not expand.
- Bash runs `/bin/sh` (dash): any shell-based solution must account for this; rc capture via bash script wrapper.
- Every new SQLModel table requires its own `*.sql` migration file in `daemon/migrations/versions/` (144 files, one per table, zero exceptions) — relevant to B-P2 and any new telemetry table.
- **INV-5 (serialization basis):** schema-token figures are full OpenAI tool-schema JSON, `sort_keys+compact`, `cl100k_base`; estimates are labeled and verified by the Phase-0 harness. Distinguish `spawn_instance` 3,095 (full) from `send_message` 2,524.
- **INV-9 (Tail Preservation):** head+tail is always on across `bash.py`, `proc_tools.py`, and `daemon/compaction.py` (`:1755`, `:1798`, `:1810`, `:1958`, `:1976`). `ENSEMBLE_BASH_COMPACT=0` is the active kill switch (disables only ANSI strip / line caps; head+tail is unconditional — `ENSEMBLE_BASH_TAIL_PRESERVE` is an anti-pattern guard, not a toggle); `ENSEMBLE_COMPACTION_TAIL_PRESERVE` governs the compaction path.
- **Prompt-cache prefix stability (Invariant #4):** Stable context blocks (project, shared-context, auto-load skills) stay at the top in identical order across runs; the base SystemMessage retains only static persona and `append_context_injection_defense` (100% byte-frozen prefix); runtime-dependent sections (microsecond timestamp, context-key UUID, user language, platform context, and allowed-models) are isolated into `[SYSTEM CONTEXT: Turn Runtime]` after BP3; BM25-injected dynamic skills are evaluated per turn.

### 7.3 Licensing and philosophy constraints

- **BUSL (rtk engine):** no rtk code may be vendored. The Python compactor is a clean reimplementation of the *heuristic ideas*, not the engine. This is a hard constraint, not a preference.
- **Self-install philosophy:** ensemble self-handles dependency installation; users must not manually install dependencies. Any lever requiring a host binary (rtk) is disqualified on this ground alone, independent of licensing.
- **No Docker / no system packages** on this host (opendesign decisions); any solution must be pure-Python or daemon-managed.

### 7.4 Prompt-cache stability

- The cacheable prefix must be 100% byte-stable across turns: stable context blocks (project, shared-context, auto-load skills) stay at the top in identical order across runs; the base SystemMessage retains only static persona and `append_context_injection_defense`; the 5 runtime-dependent sections (microsecond timestamp, context-key UUID, user language, platform context, and allowed-models) are isolated into `[SYSTEM CONTEXT: Turn Runtime]` placed strictly *after* BP3.
- Blueprint HumanMessage must gain a stable id via extended `_stable_id_for` (P4a, `daemon/services/context_block.py:92`) so supersede works in checkpoints; injection stays once-per-instance inside the cached prefix before BP3.
- Any change to prefix ordering must be a single coordinated edit, not incremental.

---

## 8. Evidence Appendix

### 8.1 Code references cited

| Reference | Location | Claim |
|-----------|----------|-------|
| Bash blunt cap + front-slice | `daemon/tools/bash.py:1818` | 150,000-char cap, `content[:150000]` discards tail |
| proc_logs line cap | `daemon/tools/proc_tools.py` (`_MAX_LOG_LINES = 5000`) | 5,000 lines / 4MB ring ≈ 100k tokens |
| Context injection mode deleted | `instance_lifecycle.py:1276` (ADR-8); `persistence.py:1164` | only HumanMessages mode exists; blueprint persists in checkpoints |
| Metadata section cap | `POK_METADATA_SECTION_CAP_CHARS` = 16,384 chars | cap exists on paper |
| Metadata allowlist hole | `context_messages.py:1286` | `or dropped == len(variable_keys)` bypasses cap for all 11 allowlisted keys |
| Turn-1 skill double-injection | `last_injected_skill_ids` unset on turn 1 | ~2,500 tokens duplicated |
| Blueprint ids | random uuid4, no supersede | frozen in checkpoints |
| Tool schema serialization | `convert_to_openai_tool` | docstrings serialized verbatim |
| spawn_instance schema size | 3,095 tokens (full schema) | ~22–30% of budget (combined) |
| send_message schema size | 2,524 tokens (full schema) | ~22–30% of budget (combined) |
| Telemetry tap | `graph.py:14518` (`tool-usage-metrics-p1`) | ranking source |
| History token-count loop | `loader.py:1211-1425`; `registry.py:67-68` | re-encodes content every turn; 637 ms/150 msgs, 845 ms/510 msgs (recorded); 122.9 ms/75 msgs unverified local probe |
| Precall compaction gate | `graph.py::_maybe_precall_compact_95` | `PRECALL_COMPACTION_RATIO = 0.95` |
| Reasoning echo denylist (context) | `daemon/graph.py:3605-3663` | denylist pattern (not cost-relevant, context only) |
| Stable id composer | `daemon/services/context_block.py:92` (`_stable_id_for`) | extended with `"blueprint"` (P4a) and `"turn_runtime"` (Phase 2) |
| Extended tool_help | `daemon/tools/help.py:166` | `tool_help(tool_name=None, category=None)`; Phase 2 extension, not a new tool |
| compaction.py front-slices | `daemon/compaction.py:1755,1798,1810,1958,1976` | front-slice Tool/Human messages to 2,000/4,000 chars (INV-9) |
| Prompt artifact write guard | `daemon/tools/prompt_artifacts.py` `check_write` | not cost-relevant |

### 8.2 Measurements cited

| Measurement | Value | Source |
|-------------|-------|--------|
| Bash cap | 150,000 chars ≈ 37,500 tokens | finding A |
| proc_logs cap | 5,000 lines / 4MB ≈ 100,000 tokens | finding A |
| Blueprint block | ~25,000 chars / ~6,240 tokens | finding B |
| Metadata cap | 16,384 chars / ~4,096 tokens = **cap ceiling, not a live measurement** | finding B |
| Turn-1 skill dup | ~2,500 tokens | finding B |
| Persistent context (today) | 19,696 tokens (6,240 + 4,096 + 2,500 + 6,860) | finding B |
| Persistent context (projected) | 9,260 tokens (900 + 1,500 + 0 + 6,860) | finding B (P3 + P1 + dedup) |
| Leader schema | 105 tools / 24,093 tokens | finding C |
| Developer schema | 65 tools / 19,269 tokens | finding C |
| Tester schema | 91 tools / 23,707 tokens | finding C |
| Reviewer schema | 72 tools / 21,556 tokens | finding C |
| Wanderer schema | 108 tools / 25,551 tokens | finding C |
| MCP delta | 73 tools / 12,000–18,000 tokens | finding C |
| spawn_instance schema | 3,095 tokens | finding C |
| send_message schema | 2,524 tokens | finding C |
| Combined spawn+send | 5,619 tokens (~22–30% of budget; full schema) | finding C |
| Docstrings alone (spawn_instance + send_message) | 16,090–18,423 chars ≈ 4,021–4,606 tokens; QW1 target ≥3,800 saved | QW1 measurement |
| History token counting (recorded benchmarks) | 637 ms / 150 msgs; 845 ms / 510 msgs | recorded benchmark |
| History token counting (Wanderer probe) | 122.9 ms / 75 msgs — UNVERIFIED local measurement | Wanderer probe |
| Two-Tier projected (leader) | 24,093 → 4,500 = 81.3% (full schema JSON, `sort_keys+compact`, `cl100k_base`) | finding C |
| Two-Tier projected (wanderer+MCP) | ~40,000 → ~4,500 (89%) | finding C |
| History token-counting CPU | 637 ms / 150 msgs; 845 ms / 510 msgs (recorded); 122.9 ms / 75 msgs unverified local probe | finding D |
| Historical ToolMessage compaction | 5,000–50,000 tokens/session | finding D |
| POK bound | 2,900 chars / ~700 tokens | finding D |
| RAG memory bound | 2,000 tokens | finding D |
| Compactor overhead | <2 ms | finding A |
| Compactor reduction | 65–85% (test/build/git) — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git), see phase1b-plan.md §1.2/§1.5/§8 | finding A |
| Output compactor truncation | head 15k + tail 12k | finding A |

### 8.3 External sources cited

| Source | Claim used |
|--------|-----------|
| rtk (https://github.com/rtk-ai/rtk) | 60–90% token reduction; pytest/git diff/git status/git log/ls-find-grep heuristics |
| TokenEconomizer study | RTK cut cost on Django but raised it on SymPy → cost control must adapt per repo; TE+RTK on Opus 4.8: −33.2% with Pass@1 above default |
| OpenAI/Anthropic prompt caching | `cache_control: {"type": "ephemeral"}` breakpoints; prefix stability requirements |
| TokenEconomizer study (evidence file) | `.agents/shared/planning/tokeneconomizer-study/evidence-external.md` — external evidence basis; rtk BUSL licensing and 60–90% reduction table are externally sourced / unverified in the local worktree |

### 8.4 Corrected premises (supersessions)

| Older note | Correction (findings win) | Recorded |
|-----------|--------------------------|----------|
| `context_injection_mode` exists as a switch | Deleted — only HumanMessages mode exists (`instance_lifecycle.py:1276`, ADR-8; persistence path `persistence.py:1164`); 1273 was stale | §3.1 |
| Related-project metadata is 74k tokens of bloat | 74k was the historical whole-project-JSON pre-cap basis (408,809 B); `POK_METADATA_SECTION_CAP_CHARS = 16,384` now caps non-allowlisted JSON (~4,096 tok ceiling); allowlisted keys expand it in blueprint-active projects | §3.1 |
| The metadata cap is the problem | The cap exists; the problem is the allowlist hole at `context_messages.py:1286` | §3.2(b) |
| rtk can be integrated as a shell wrapper | Broken: `/bin/sh` (dash) bypasses aliases and `${PIPESTATUS[0]}` | §2.3 option 2 |
| rtk can be integrated as a host binary | Disqualified by self-install philosophy + BUSL licensing | §2.3 option 1 |
| Reviewer path `daemon/context_block.py:92` | Corrected to the verified path `daemon/services/context_block.py:92` (`_stable_id_for`); the reviewer path omitted `services/` | §3.3, §8.1 |
| POK §4.8 AC6/AC15 escape hatch is a bug | It was the INTENTIONAL recovery path; superseded here by priority-ordered shedding + role-gated allowlist + absolute cap | §3.2(b), §3.3 P1 |
| Front-slicing only exists in bash.py | Also in `daemon/compaction.py:1755,1798,1810,1958,1976` (INV-9) | §5.5 |
| tiktoken encoder caching is missing | Encoder already cached (`registry.py:67-68`); hotspot is re-encoding content; fix = `(message.id, content_hash)` memoization | §5.2 |

---

*End of investigation. Companion plan: plan-overview.md (sibling worker, same directory).*
