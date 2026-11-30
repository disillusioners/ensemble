# Approach Comparison: Token Cost Optimization & Reduction

**Date:** 2026-11-29  
**Status:** P3 (Approach D) **RATIFIED + IMPLEMENTED** (Phase 0); the tool-less-role path = **Phase 1a** — see phase1a-plan.md (the authoritative copy).  
**Worktree:** `/home/nea/ensemble-src-wt-token-cost-optimization`  
**Branch:** `planning/token-cost-optimization`  
**Base:** `07a6fa8a811355e26524e1aff3e82e86b6ae37a0` (`origin/latest`)  
**Companion Documents:**
- `plan-overview.md`
- `investigation.md`
- `architecture-recommendation.md`

---

## 1. Executive Summary

This document presents the competitive 5-axis comparative evaluation across the five primary architectural design decisions required to achieve a ~53% reduction in persistent context (~10,436 tokens saved, from ~19,696 $\to$ ~9,260 tokens), an ~80% aggregate reduction in tool schemas (81.3% on leader: 24,093 $\to$ ~4,500; 82.4% on wanderer), a 65–85% reduction in command outputs, and the reduction of token-counting CPU latency (recorded benchmarks: 637 ms / 150 msgs, 845 ms / 510 msgs; 122.9 ms / 75 msgs unverified probe) to $< 10$ ms.

Each decision was evaluated across five fixed architectural axes:
- **Simplicity:** Cognitive load, implementation surface area, and operational moving parts. (High = simplest / least moving parts).
- **Scalability:** System behavior as tools, sessions, repositories, and context volume scale. (High = highly scalable).
- **Maintainability:** Long-term code evolution, debugging ergonomics, and onboarding friction. (High = clean, easy to maintain).
- **Risk:** Probability and blast radius of failures, and reversibility under failure. (High = lowest risk / safest).
- **Cost:** Direct LLM token expenditures, infrastructure overhead, and runtime latency. (High = lowest financial and latency cost / highest token savings).

*Scoring convention:* Cell values indicate the **quality rating** on that axis:
- **High:** Highly desirable (simplest, most scalable, most maintainable, lowest risk, highest token savings).
- **Med:** Balanced or neutral trade-off.
- **Low:** Undesirable (complex, poor scalability, brittle maintenance, high risk, high cost/low savings).

---

## 2. Decision 1: Tool Registry Architecture (Two-Tier Split)

### 2.1 The Architectural Question
How should the agent daemon present 65–108 tools (~19k–40k schema tokens) to LLM instances without exhausting token budgets or degrading tool-selection accuracy?

### 2.2 Approaches Evaluated
- **Approach A: Monolithic Schema (Status Quo)** — Every permitted tool serialized verbatim into the LLM request.
- **Approach B: Fixed Static Tier Split** — Hard-coded 12-tool Tier-1 roster bound to LLM; remaining tools routed via `execute_tool(name, args)`.
- **Approach C: Pure Telemetry Dynamic Split** — Re-rank tools purely from `tool_usage_daily` 7-day frequency metrics on every startup.
- **Approach D: Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry) (ADOPT)** — Static 12-tool seed for cold start ($<7$ days data); data-driven re-ranking with 7-day dwell time and 20% score hysteresis once telemetry matures, governed by a two-dimensional lexicographic policy (hot tools stay Tier 1; high-weight low-frequency tools move to Tier 2).

### 2.3 5-Axis Trade-Off Comparison

| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A: Monolithic Schema** | High (Trivial) | Low (O(N) token growth, 19k–40k tok/turn) | Med (Heavy docstrings bloat wire) | High (Zero behavior change) | Low (Extremely costly token burn) | **Reject:** Status quo consumes ~22–30% of total turn budget on schemas alone. |
| **B: Fixed Static Split** | High (Simple static list) | Med (Static set drifts from agent needs) | Med-High (Easy to inspect) | Med (Mis-tiering hot tools adds turn hops) | Med-High (Cuts ~80% schema tokens) | **Sub-optimal:** Inflexible across diverse agent specializations; bootstrap only. |
| **C: Pure Telemetry Split** | Low (Complex ranking + cold start edge cases) | High (Fully adaptive to real usage) | Low (Hard to debug flapping tiers; join caveats) | Low (Cold-start failure; flapping invalidates prompt cache) | Med (Needs 7 days to stabilize) | **Reject:** Cold start is brittle; prompt cache hit-rate destroyed by tier churn. |
| **D: Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry) (ADOPT)** | Med (Static seed + telemetry resolver) | **High (Optimal adaptive token efficiency)** | Med (Centralized in `_tier_registry.py`) | Med-High (Shadow mode + hysteresis + kill switch) | **High (~25k $\to$ ~4.5k tokens, 81.3% cut on leader, ~80% aggregate)** | **ADOPT:** Provides immediate cold-start safety with adaptive long-term optimization. |

---

## 3. Decision 2: Command Output Compaction Middleware

### 3.1 The Architectural Question
How should the daemon process command output from `bash`, `proc_tools`, and `compaction.py` to prevent token flooding (37.5k–100k tokens) while fixing the fatal front-slicing bug (`content[:150000]`) that discards failure summaries at the tail?

### 3.2 Approaches Evaluated
- **Approach A: 150k Front-Slice (Status Quo)** — Slice first 150,000 characters; discard tail.
- **Approach B: Native rtk Rust Binary** — Install external `rtk` binary on host; proxy execution.
- **Approach C: Shell-Wrapper rtk** — Inject shell functions/aliases in execution wrapper.
- **Approach D: Generic Head+Tail Truncation Only** — Retain first 15k chars + last 12k chars without domain parsing (unconditional bugfix baseline applied across bash.py and compaction.py:1755, 1798, 1810, 1958, 1976).
- **Approach E: Pure-Python Domain Heuristics + Tail Fallback (Recommended)** — In-repo Python state machines for pytest, git, ls/grep + unconditional tail net (`head 15k + tail 12k`) + `never_worse` fallback.

### 3.3 5-Axis Trade-Off Comparison

| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A: 150k Front-Slice** | High (Trivial 1-line slice) | Low (Unbounded token burn) | Med (Zero code) | **Low (FATAL: Model blind to test failure tail)** | Low (Wastes 37.5k tokens/call) | **Reject:** Functionally broken. Discards failure diagnostic signals. |
| **B: Native rtk Binary** | Low (Heavy multi-arch host install) | Med (Rust binary in execution path) | Low (External dependency, BUSL license) | Low (Violates self-install philosophy) | Med (Requires binary distribution) | **Reject:** Violates project self-install and licensing invariants. |
| **C: Shell-Wrapper rtk** | Med (Wrapper scripts) | Low (Broken) | Low (Fragile shell hooks) | **Low (FATAL: /bin/sh dash bypasses aliases)** | Med | **Reject:** Non-functional under Debian/Ubuntu `/bin/sh` dash environment. |
| **D: Generic Head+Tail** | High (Simple string operations) | Med (Bounded output, but uncompacted noise) | High (Trivial maintainability) | High (Safe: tail and head always preserved) | Med (Prevents worst-case bloat) | **Retain as Baseline/Fallback:** Unconditional bugfix baseline; compactor falls back to this. |
| **E: Pure-Python Heuristics (Winner)**| Med (Command-keyed parser state machines)| **High (65–85% reduction on test/git)** | Med (In-repo state machines, no external deps)| Med-High (never_worse try/except + rc post-check) | **High (Cuts heavy call to ~7k tokens)** | **ADOPT:** High token ROI, zero host prerequisites, 100% diagnostic retention. |

---

## 4. Decision 3: Blueprint Disclosure & Message Identity

### 4.1 The Architectural Question
How should project blueprints (~25,000 chars / ~6,240 tokens) be surfaced into agent context without inflating every turn, and how should LangGraph checkpoints handle blueprint updates without accumulating duplicate stale rows?

### 4.2 Approaches Evaluated
- **Approach A: Monolithic Verbatim Injection (Status Quo)** — Inject full blueprint bodies on turn 1 with random UUIDs; no supersede.
- **Approach B: Audience Tagging Only** — Filter blueprints by agent role, but inject matching bodies in full.
- **Approach C: Ephemeral Rebuild Without IDs** — Rebuild blueprints dynamically on every turn in an ephemeral context slot.
- **Approach D: Progressive Disclosure + Stable ID + Invalidation Superseding (Recommended)** — Emit compact index (title + 200-char summary + `blueprint_get` pointer) with deterministic stable ID `blueprint:{project}:{id}` once-per-instance before BP3; supersede only on content invalidation with observed-ID `RemoveMessage` guard. Phase 1 adds audience tagging and threshold 0.55.

### 4.3 5-Axis Trade-Off Comparison

| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A: Monolithic Verbatim** | High (Simple) | Low (6,905 tok o200k_base / 6,864 tok cl100k_base injected into 53 of 55 receivers in blueprint-active projects) | Med (Zero logic) | Med (Stale blueprint text frozen in checkpoint) | Low (Severe persistent token waste) | **Reject:** Unbounded context inflation on all roles. |
| **B: Audience Tagging Only** | Med (Schema migration + role match) | Med (Cuts irrelevant blueprints, keeps full text) | Med (Audience tags require upkeep) | Med (High threshold may drop useful context) | Med (Saves ~30–50%) | **Partial Step:** Locked to Phase 1 alongside P4a; insufficient alone. |
| **C: Ephemeral Rebuild** | Low (Rebuilt per turn) | Med (Avoids checkpoint accumulation) | Low (Context churn across turns) | Low (Breaks prompt caching if prefix varies) | Med | **Reject:** Churns prompt-cache prefix; violates byte-stability invariant. |
| **D: Progressive + Stable ID (Winner)** | Med (Deterministic ID + index template) | **High (≤450 tokens index, 85%+ reduction)** | Med-High (Deterministic, clean tool handoff) | Med-High (Observed-ID guard prevents ValueError) | **High (6,240 $\to$ <900 tokens per agent)** | **ADOPT:** Radical token reduction, zero checkpoint bloat, full text available on demand. |

**Row D (P3) — RATIFIED + IMPLEMENTED (Phase 0):** the "≤450 tokens index" / "<900 tokens per agent" cells are **superseded by measurement — 512 tok o200k_base / 519 tok cl100k_base** for the compact index (real 5-set); the tool-presence precondition (pointer only for roles whose `tools.allow` grants `blueprint`) and the tool-less-role path are governed by **phase1a-plan.md** (the authoritative copy).

**Row A — RATIFIED + IMPLEMENTED (Phase 0):** the monolithic cost is the measured **6,905 tok o200k_base / 6,864 tok cl100k_base** full block across **53 of 55 receivers** (persistent — re-paid every turn), replacing the ~6.2k / 55-of-57 estimate. **Row D (P3) — RATIFIED + IMPLEMENTED (Phase 0):** the compact index is emitted **only for roles whose `tools.allow` grants the `blueprint` category** (tool-presence precondition — `context_messages.py:2299-2318`, branch `:2333`); roles without it are governed by Phase 1a (phase1a-plan.md).

---

## 5. Decision 4: Historical ToolMessage Compaction

### 5.1 The Architectural Question
How should long multi-turn sessions prevent historical `ToolMessage` outputs from accumulating tens of thousands of tokens of stale logs, diffs, and dumps in downstream turns?

### 5.2 Approaches Evaluated
- **Approach A: Uncompressed History (Status Quo)** — Retain all historical `ToolMessage` contents verbatim indefinitely.
- **Approach B: Checkpoint Write-Time DB Mutation** — Overwrite checkpoint database blobs in PostgreSQL/SQLite to truncate past tool outputs.
- **Approach C: LLM Summarization of Past Turns** — Periodically call an LLM to summarize conversation history and tool interactions.
- **Approach D: Read-Time Content Stubbing ($N \ge 2$) (Recommended)** — Format `ToolMessage.content` into lightweight stubs during prompt formatting in memory, leaving checkpoint storage 100% intact while strictly preserving `tool_call_id` pairing.

### 5.3 5-Axis Trade-Off Comparison

| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A: Uncompressed History** | High (Trivial) | Low (5k–50k tokens accumulated per session) | High (Zero code) | High (Zero mutation risk) | Low (Massive multi-turn token cost) | **Reject:** Destroys multi-turn efficiency; triggers emergency context compaction. |
| **B: Checkpoint Write Mutation** | Low (Complex DB migration + state mutation) | Med (Shrinks DB size, but destroys audit trail) | Low (Irreversible; breaks resume/replay) | **Low (CRITICAL: Destructive, breaks checkpoints)** | Med (Eliminates tokens, but high risk) | **REJECT:** Violates read/write separation invariant; corrupts resume states. |
| **C: LLM Turn Summarization** | Low (Prompt engineering + extra LLM round-trips)| Med (Non-deterministic output) | Med (Summary quality varies) | Low (Hallucinated facts, latency spikes) | **Low (LLM calls cost more than tokens saved)** | **Reject:** Unreliable diagnostics; financial and latency anti-pattern. |
| **D: Read-Time Stubbing (Winner)** | Med (Turn-grouping logic + stub formatting) | **High (Target: saves 5k–50k tokens per session)** | **High (Reversible via kill switch, no DB change)** | **High (tool_call_id pairing strictly preserved)** | **High (Target: ~250 tok/stub, near-zero CPU)** | **ADOPT:** Non-destructive, 100% reversible, audit-safe, perfectly pairs tool IDs. |

---

## 6. Decision 5: Prompt Caching & Prefix Stabilization

### 6.1 The Architectural Question
How should the daemon organize and instrument system prompts and context messages to maximize cache hit rates on Anthropic and OpenAI without risking provider rejection or prefix corruption?

### 6.2 Approaches Evaluated
- **Approach A: Un-Instrumented Prefix (Status Quo)** — Leave timestamps and UUIDs inline in `SystemMessage`; zero `cache_control` breakpoints.
- **Approach B: Blind `cache_control` Breakpoints** — Attach `cache_control: {"type": "ephemeral"}` indiscriminately to all models without denylists or sanitization.
- **Approach C: 3-Breakpoint Layout + Turn Runtime Relocation + Denylist (Recommended)** — Attach 3 static breakpoints (tools tail, persona tail, stable context tail); isolate dynamic fields into a trailing `[SYSTEM CONTEXT: Turn Runtime]` block; enforce model denylist and 400-error circuit breaker.

### 6.3 5-Axis Trade-Off Comparison

| Approach | Simplicity | Scalability | Maintainability | Risk | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A: Un-Instrumented** | High (Trivial) | Low (0% cache hits; prefix changes every turn) | Med (Zero code) | High (Zero risk of provider rejection) | Low (Full price paid on every token every turn) | **Reject:** Leaves massive provider discounts and latency wins on the table. |
| **B: Blind cache_control** | Med (Attach to payload) | Med (Hits cache on supporting models) | Low (Fails on strict OpenAI-compatible proxies) | **Low (CRITICAL: HTTP 400 on strict endpoints)** | Med (Caches where supported, breaks elsewhere) | **Reject:** Causes hard crashes on endpoints that reject unknown fields. |
| **C: 3 Breakpoints + Isolation (Winner)** | Med (Relocation + breakpoint injection) | **High (Byte-frozen prefix guarantees >75% hits target)**| Med (Clean separation of static vs runtime) | Med-High (Denylist + circuit breaker prevents 400) | **High (Dramatic latency and cost reduction)** | **ADOPT:** Robust, standards-compliant, protects non-supporting endpoints. |

---

## 7. Comparative Recommendation Summary

The synthesis of these five decisions forms a cohesive, mutually reinforcing system:

```
  Two-Tier Tool Registry (81.3% Schema Cut) 
           │
           ▼
  Output Compactor (75% Output Cut) ──────► Dramatically Smaller Context
           │                                          │
           ▼                                          ▼
  Progressive Blueprint (85% Cut)    ──────► High-Efficiency Prompt Caching (>75% Hits Target)
           │                                          ▲
           ▼                                          │
  Read-Time ToolMessage Stubbing (95% Cut) ───────────┘
```

1. **Tool Registry:** Adopt **Approach D: Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry)** to capture an immediate 81.3% leader schema token reduction (~80% aggregate) while guaranteeing cold-start safety.
2. **Command Output:** Adopt **Approach E (Pure-Python Domain Heuristics + Unconditional Tail Net)** to resolve the critical front-slicing defect and slash command tokens by 65–85% across `bash.py`, `proc_tools.py`, and `compaction.py`.
3. **Blueprint Disclosure:** Adopt **Approach D (Progressive Index + Stable Deterministic ID)** to reduce persistent context by ~5,340 tokens per agent while eliminating checkpoint bloat.
4. **History Compaction:** Adopt **Approach D (Read-Time Content Stubbing, $N \ge 2$)** to eliminate up to 50,000 tokens of stale logs per session without mutating checkpoint databases.
5. **Prompt Caching:** Adopt **Approach C (3 Breakpoints + Turn Runtime Relocation + Denylist)** to lock in byte-identical prefixes and maximize provider cache hits.
