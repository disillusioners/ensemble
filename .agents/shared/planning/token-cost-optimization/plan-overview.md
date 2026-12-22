# Token Cost Optimization & Reduction — Plan Overview

Date: 2026-11-29
Author: planner[v2] via plan-creation worker
Status: plan ready for executive review
Revision: 3 — Phase 1a amendment (2026-11-30): leader decisions D1–D4 — Phase 1a scope-trimming for roles WITHOUT `blueprint_get`; retroactive authorisation of the `_agent_has_blueprint_get` gate (D3); measured blueprint baselines replacing the ~6,240 ESTIMATE; leader rulings R1–R5 applied 2026-11-30
Companion plan (Phase 1a): phase1a-plan.md (same directory; SINGLE AUTHORITATIVE COPY for Phase 1a — its tasks, criteria and gates are NOT restated here)
Companion evidence: investigation.md (same directory; sibling worker)
Worktree: <planning-worktree>
Branch: planning/token-cost-optimization
Base: 07a6fa8a811355e26524e1aff3e82e86b6ae37a0 (origin/latest)

## 1. Executive Summary

**Problem.** Ensemble agents carry an inflated, persistent token footprint on every turn: a full uncapped Blueprint block (measured on the live real 5-blueprint set: 27,488 chars / 6,905 tok o200k_base / 6,864 tok cl100k_base; the earlier ~25,000 chars / ~6,240 tokens figure was an ESTIMATE) injected verbatim into every non-opt-out agent in a blueprint-active project (51 receivers — 55 `agents/*/meta.json` minus 2 `_`-prefixed template dirs `_baby_template`/`_mother` minus 2 opt-outs `blueprinter`/`kb-writer`); a metadata section that lets all 11 allowlisted keys bypass the 16,384-char section cap via the intentional recovery hatch at `context_messages.py:1286` (POK §4.8 AC6/AC15 — superseded by QW5); spawn_instance (3,095 schema tokens, full) and send_message (2,524 schema tokens) alone consuming 5,619 schema tokens (~22–30% of the tool budget; schema basis: full OpenAI schema JSON, `sort_keys+compact`, `cl100k_base`), of which the two docstrings alone measure 16,090–18,423 chars (~4,021–4,606 tokens) — internal dev notes, incident notes, ASCII flowcharts, and examples serialized verbatim; a blunt 150,000-char front-slicing bash cap that discards the tail where test summaries, failure counts, and exit status live; and a 5,000-line proc_logs ceiling (~100k tokens). Plus un-instrumented provider prompt caching, a blocking per-turn token-count loop (recorded benchmarks: 637 ms / 150 msgs, 845 ms / 510 msgs), and uncapped historical ToolMessage output.

**Strategy.** Three waves, each independently shippable and independently reversible:
- **Wave 0 (P0, this week): six quick wins** — docstring slimming (docstring-only, `_full_doc_` swap pattern), bash tail-preservation + ANSI strip (via new `daemon/tools/_tail_truncate.py`), blueprint progressive disclosure (P3), turn-1 skill dedup, metadata allowlist-cap supersession (P1), proc_logs bounding. Cumulative ~14,240+ tokens saved per agent (≥3,800 + 5,340 + 2,500 + 2,600; the 5,340 and 2,600 figures are ESTIMATES pending the Phase-0 measurement harness), with near-zero risk.
- **Wave 1 (P1): output compactor + history optimization** — Python output compactor middleware with domain heuristics (65–85% reduction on test/build/git output — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git); per-family restatement + corpus-relative caveat: phase1b-plan.md §1.2/§1.5/§8), message-level token-count memoization (`ENSEMBLE_TOKEN_COUNT_MEMOIZE`; recorded benchmarks 637 ms / 150 msgs and 845 ms / 510 msgs — the 122.9 ms / 75 msgs figure is an UNVERIFIED local probe (Wanderer)), historical ToolMessage compaction (5,000–50,000 tokens/session), stable blueprint message IDs (P4a supersede-in-place), blueprint audience tagging + threshold 0.30 → 0.55 (P2), and compaction-path tail preservation (`daemon/compaction.py` front-slice upgrade).
- **Wave 2 (P2): Layer-2 dynamic tool dispatcher + provider caching** — Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry) dropping schema tokens from ~25k to ~4.5k (~80% aggregate (81.3% on leader, 82.4% on wanderer); 5-role average 80.3%); provider prompt-cache instrumentation with stable prefix ordering and cache_control breakpoints.

**Projected end-state token budget (persistent context per agent; basis: measured rendered-section chars converted with `cl100k_base` — see R2 note in Research Insights).**
- Today: **19,696 tokens (~19.7k)** = blueprint 6,240 + metadata ceiling 4,096 + turn-1 skills 2,500 + other persistent blocks 6,860. (The 6,240 blueprint component is the ESTIMATE; the measured value is 6,905 tok o200k_base / 6,864 tok cl100k_base — the arithmetic is re-based by the Phase 1a harness, see §9 footnote and phase1a-plan.md §8.)
- Projected (after P3 + dedup + P1): **9,260 tokens (~9.3k)** = 900 + 1,500 + 0 + 6,860.
- Delta: **~10,436 tokens (~53% reduction)**.
- Tool schema: ~25k → ~4.5k (~80% aggregate (81.3% on leader, 82.4% on wanderer); 5-role average 80.3% — §9). Plus per-turn output/history savings of 5,000–50,000 tokens on multi-turn sessions. **All changes are pure Python, behind kill switches, with zero host-binary prerequisites (self-install philosophy).**

## 2. Quick Wins — Ranked "Easy + High Value"

Written to be read in one sitting. Execute in the listed order.

### Ranked table

| Rank | Quick win | Effort | Token savings | Risk | Files touched |
|------|-----------|--------|---------------|------|---------------|
| 1 | Slim spawn_instance + send_message tool DOCSTRINGS only (internal dev notes/incident notes/ASCII flowcharts/examples out of the serialized description; `_full_doc_` swap pattern) | S | ≥3,800 docstring tokens/turn (of the pair's 5,619 total, ~22–30% of tool budget; remainder is model-facing `Field(description=)` text, preserved intact) | Low | `daemon/tools/instance.py` (docstrings + `_full_doc_` only) |
| 2 | Fix bash.py front-slicing bug → tail-preserving truncation (head 15k + tail 12k) + ANSI strip + line cap, via new shared helper `daemon/tools/_tail_truncate.py` | S | correctness-critical (LLM blind to test summaries/failures/exit status today) | Low | `daemon/tools/bash.py` (~line 1818) + new `daemon/tools/_tail_truncate.py` |
| 3 | Blueprint progressive disclosure (P3): title + 200-char summary + blueprint_get pointer instead of full ~25k-char block | M | ~5,340 tokens/instance (ESTIMATE — SUPERSEDED by measurement: the real 5-blueprint full block measures 6,905 tok o200k_base / 6,864 tok cl100k_base, and the compact index 512 tok o200k_base / 519 tok cl100k_base; on latest the saving reaches 3 of 51 receivers — the 48 tool-less roles (47 scannable + 1 `watcher`) are Phase 1a, see phase1a-plan.md) | Medium | `daemon/services/context_messages.py` (blueprint injection hook) |
| 4 | Turn-1 skill double-injection dedup: seed/populate last_injected_skill_ids on turn 1 (dedupe auto-load vs BM25-injected skills block) | M | ~2,500 tokens on turn 1 | Low | skill injection / context assembly |
| 5 | SUPERSEDE the metadata allowlist escape hatch (P1): replace `or dropped == len(variable_keys)` at context_messages.py:1286 (intentional recovery path per POK §4.8 AC6/AC15) with priority-ordered allowlist shedding + role-gated allowlist under an absolute 16,384-char section cap | M | ~2,600 tokens (ESTIMATE — verified by QW0a harness) | Medium | `daemon/services/context_messages.py:1286` |
| 6 | Bound proc_logs: reduce _MAX_LOG_LINES from 5,000 to a tail-bounded value with head/tail split + ANSI strip, consuming `daemon/tools/_tail_truncate.py` | S | worst case ~100k tokens → bounded | Low | `daemon/tools/proc_tools.py` (consumes `_tail_truncate.py`) |

### Quick Win 1 — Slim spawn_instance + send_message tool docstrings (docstring-only)

- **What:** Slim ONLY the docstrings of `spawn_instance` and `send_message` — move internal developer architecture notes, incident notes, ASCII flowcharts, and examples out of the serialized description. Parameter `Field(description=)` text is model-facing and is PRESERVED intact.
- **Why:** Measured docstrings alone = 16,090–18,423 chars (~4,021–4,606 tokens). The pair totals 5,619 schema tokens (spawn_instance 3,095 full + send_message 2,524; schema basis: full OpenAI schema JSON, `sort_keys+compact`, `cl100k_base`), ~22–30% of the entire tool budget. The delta between the docstring share and 5,619 is `Field(description=)` text, which stays. Target = docstring-only slimming, ≥3,800 tokens saved.
- **How:** Adopt the `_full_doc_` repository pattern — the slim model-facing text lives in `__doc__` (what `convert_to_openai_tool` serializes); the full internal text lives in `_full_doc_` (never serialized). `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` cleanly swaps `__doc__`/`_full_doc_` at schema assembly time. Internal notes are ALSO relocated to a non-serialized home (`daemon/tools/_internal/` docs or the knowledge base via `experience()`); `_full_doc_` remains the in-source swap source so the revert is clean.
- **Success criterion:** Schema-token measurement per role (QW0a harness) drops by ≥3,800 from docstring slimming alone; tool-selection accuracy on the QW0b golden prompt set does not regress; QW0c FC9 baseline check passes.
- **Kill switch:** `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` swaps `__doc__`/`_full_doc_` back at schema assembly time (clean revert, no source surgery).

### Quick Win 2 — Fix bash.py front-slicing bug

- **What:** Replace `content[:150000]` with tail-preserving truncation (head 15k + tail 12k), add ANSI strip, add line cap. Correctness-critical: today the LLM receives 150k chars of setup logs and is blind to the actual failure at the bottom.
- **Why:** Test summaries, failure counts, and exit status live at the very bottom of test/build output. Front-slicing discards them entirely.
- **How:** Create the shared helper module `daemon/tools/_tail_truncate.py` (head+tail split with an explicit truncation marker `[... N chars truncated ...]` in between; ANSI strip; line cap — pure Python) and wire it into `bash.py` (~line 1818). The helper is consumed by QW6 (`proc_tools.py`) and wrapped/superseded in Phase 1 by `_output_compactor.py`.
- **Success criterion:** Golden test runs where the failure is at the bottom are correctly reported by the LLM; unit test asserts tail presence.
- **Kill switch:** `ENSEMBLE_BASH_COMPACT=0` disables ONLY the ANSI strip and line cap (cosmetics). Head+tail truncation is ALWAYS on — there is NO switch that reverts to legacy front-slicing, because the front-slice IS the bug.

### Quick Win 3 — Blueprint progressive disclosure (P3)

- **What:** Inject title + 200-char summary + `blueprint_get` pointer instead of the full ~25,000-char block. No DB migration. **Precondition — tool presence:** the compact index is emitted ONLY when the recipient's `tools.allow` grants the `blueprint` category (`blueprint_get`) — gate `daemon/services/context_messages.py:2299-2318`, decision branch `:2333`; roles without the tool receive the full verbatim block. **This gate is retroactively AUTHORISED by D3** (it shipped in Phase 0 ahead of the plan text).
- **Why:** **Pre-QW3:** The Blueprint block is injected verbatim into every non-opt-out agent in a blueprint-active project — **51 of 55 receivers** (55 `agents/*/meta.json` minus 2 `_`-prefixed template dirs `_baby_template`/`_mother` minus 2 opt-outs `blueprinter`/`kb-writer`) — unconditionally, with no role scoping (threshold 0.30 admits 5 blueprints). Measured on the live real 5-blueprint set: **27,488 chars / 6,905 tok o200k_base / 6,864 tok cl100k_base** (the ~25,000 chars / ~6,240 tokens figure was an ESTIMATE). The block is built once per instance but PERSISTENT ⇒ re-paid as input on every turn. Most of that content is never read per-turn.
- **How:** In `context_messages.py` blueprint injection hook, emit a compact index (title + 200-char summary + pointer) and let the agent pull full content via `blueprint_get` on demand. **Precondition (tool presence):** the pointer is emitted ONLY for roles whose `tools.allow` grants the `blueprint` category; roles without it are governed by phase1a-plan.md §4.1.
- **Success criterion (mechanical):** `blueprint_get` resolves 100% of golden blueprint-needed prompts; `blueprint_get` hit-rate is recorded as a baseline by QW0a and compared across the change; blueprint-injection tokens per agent ≤900 — **corrected by D3 to the measured compact index: 512 tok o200k_base / 519 tok cl100k_base** (within the 900 ceiling). **This criterion applies to TOOL-BEARING roles only** (3 roles: explorer, tester, wanderer); the 50 tool-less roles are governed by phase1a-plan.md.
- **Kill switch:** `ENSEMBLE_BLUEPRINT_PROGRESSIVE=0`.

### Quick Win 4 — Turn-1 skill double-injection dedup

- **What:** Seed/populate `last_injected_skill_ids` on turn 1 so auto-load skills and the BM25-injected skills block are deduplicated.
- **Why:** ~2,500 tokens duplicated between auto-load skills and the BM25-injected skills block on turn 1 because `last_injected_skill_ids` isn't populated yet.
- **How:** Populate the dedup set before the first skill injection pass on turn 1.
- **Success criterion:** Turn-1 skill token count drops by ~2,500; no skill is omitted that was previously injected.
- **Kill switch:** `ENSEMBLE_SKILL_DEDUP_TURN1=0`.

### Quick Win 5 — Supersede the metadata allowlist escape hatch (P1)

- **What (ONE behavior):** Replace the unconditional escape hatch `or dropped == len(variable_keys)` at `context_messages.py:1286` with priority-ordered allowlist shedding + a role-gated allowlist, enforcing an absolute 16,384-char section cap. No second mode; no "condition or keep" fork.
- **Why (supersession note):** The escape hatch was the INTENTIONAL recovery path ratified by POK §4.8 AC6/AC15 (when every allowlisted key would be dropped, inject all rather than none). QW5 SUPERSEDES that ruling: with the hatch open, all 11 allowlisted keys (upgrade_policy, plane_workspace_discipline, deferred_key_rotation, plugin_*, etc.) bypass the 16,384-char section cap completely. Priority-ordered shedding preserves the recovery intent (operationally critical keys survive first) while restoring the cap.
- **Token basis:** "74k tokens" was the HISTORICAL whole-project-JSON pre-cap basis (408,809 B); post-cap, `POK_METADATA_SECTION_CAP_CHARS = 16,384` caps non-allowlisted JSON (~4,096-token CEILING, not a live measurement); blueprint-active projects' allowlisted keys expand the section beyond 16,384 chars. The "~2,600 tokens saved" figure is an ESTIMATE, verified or corrected by the QW0a harness.
- **How:** Apply the absolute cap AFTER allowlist filtering with a declared priority order; shed lowest-priority keys first; role-gate the allowlist so non-relevant keys drop before the cap is reached. **[ROUND-1 DESIGN TEXT — SUPERSEDED 2026-12-21, review residual R3.** This bullet records the round-1 DESIGN intent as it was written; it is round-1 design text, not a description of the shipped shed policy. The named, measured policy round 2 actually shipped for the KV render budget is DESCENDING KEY-NAME order (review-fix D3) — see the HANDOFF §What changed items 2 and 10. Do not read "lowest-priority" here as a claim about a shipped mechanism.]**
- **Success criterion:** Rendered metadata section ≤16,384 chars in every non-opt-out agent; priority order keeps operationally critical keys (QW0a before/after); the ~2,600-token ESTIMATE is confirmed or corrected by the harness.
- **Kill switch:** `ENSEMBLE_METADATA_ABSOLUTE_CAP=0`.

### Quick Win 6 — Bound proc_logs

- **What:** Reduce `_MAX_LOG_LINES` from 5,000 to a tail-bounded value with head/tail split + ANSI strip.
- **Why:** proc_logs can return up to 5,000 lines from a 4MB ring buffer (~100k tokens) — worst case an order of magnitude beyond the bash cap.
- **How:** Consume the `daemon/tools/_tail_truncate.py` helpers created by QW2 (head+tail truncation + ANSI strip); reduce the default line cap.
- **Success criterion:** proc_logs worst-case output ≤ bounded token count; tail preserved.
- **Kill switch:** `ENSEMBLE_PROC_LOGS_BOUND=0` (bounds/reverts the line cap only; head+tail truncation of returned logs is always on).

## 3. Difficulty × ROI Matrix

Every initiative from all four topics placed by effort (Easy / Medium / Hard) and ROI (High / Medium / Low). Easy/High is the visual anchor (top-left).

| | High ROI | Medium ROI | Low ROI |
|---|---|---|---|
| **Easy** | QW1 docstring slimming (≥3,800 tok docstring-only); QW2 bash tail-preservation (correctness fix + tokens); QW6 proc_logs bound (~100k tok worst case) | token-count memoization (ENSEMBLE_TOKEN_COUNT_MEMOIZE) (637 ms / 150 msgs recorded baseline → memo hit; latency, not tokens) | — |
| **Medium** | QW3 blueprint progressive disclosure (5,340 tok, ESTIMATE); QW5 metadata cap-hole supersession (P1, ~2,600 tok, ESTIMATE); historical ToolMessage compaction (5k–50k/session); Python output compactor middleware (65–85% — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git); see phase1b-plan.md §1.2/§1.5/§8); two-tier tool registry (~80% aggregate (81.3% on leader, 82.4% on wanderer), ~25k→~4.5k); provider prompt caching; blueprint audience tagging + threshold 0.30→0.55 (P2) | QW4 turn-1 skill dedup (2,500 tok); stable blueprint IDs (P4a — extend `_stable_id_for`, `daemon/services/context_block.py:92`) | POK/RAG memory bounds (already bounded — no action) |
| **Hard** | — | rtk native binary (rejected — host binary prerequisite + BUSL licensing [external source, unverified locally]); shell wrapper (rejected — /bin/sh bypass) | — |

Effort axis follows the ranked table's Effort column (S → Easy, M → Medium) and investigation §1.2 (historical ToolMessage compaction = Medium; token-count memoization = Low). ROI axis is tokens saved per turn/instance, with latency-only levers rated Medium.

## 4. Phased Roadmap

### 4.0 Phase 0 — Quick Wins (Immediate P0)

- **Objective:** Land all six quick wins with before/after token measurements (QW0a harness) and zero tool-contract regressions (QW0b golden set).
- **Tasks:**
  1. **QW0a — Token-measurement script/harness (OWNED, runs FIRST):** `sort_keys+compact` JSON serialization + `cl100k_base` counting; measures schema tokens per role, context-injection tokens per agent, and before/after per lever. Records the BASELINE before any quick win lands.
  2. **QW0b — Golden prompt/tool-selection smoke test (OWNED):** the fixed prompt set used by QW1's regression gate and Phase 2's parity gate.
  3. **QW0c — Phase-0 BASELINE FC9 check (OWNED):** baseline-only FC9 snapshot so Phase 0 has zero forward references; full FC9 CI-gate enforcement lives in Phase 2 (Task 4).
  4. QW1 — Slim spawn_instance + send_message docstrings, `_full_doc_` swap pattern (owner: single task; no other phase touches these docstrings).
  5. QW2 — bash.py tail-preserving truncation + ANSI strip + line cap; CREATES `daemon/tools/_tail_truncate.py`.
  6. QW3 — Blueprint progressive disclosure (P3) in context_messages.py.
  7. QW4 — Turn-1 skill dedup.
  8. QW5 — Metadata allowlist-cap supersession (P1; supersedes POK §4.8 AC6/AC15 recovery hatch).
  9. QW6 — proc_logs bound; CONSUMES `daemon/tools/_tail_truncate.py`.
- **Deliverables:** QW0a harness + QW0b golden set + QW0c FC9 baseline + six merged quick wins + before/after measurement report; each behind its kill switch.
- **Exit criteria:** All six merged; before/after token measurements recorded by the QW0a harness; zero tool-contract regressions on the QW0b golden prompt set; QW0c FC9 baseline check passes; kill switches verified (note: no switch reverts bash head+tail to legacy front-slicing).
- **Dependencies:** QW0a–QW0c precede QW1–QW6 (baseline before change; zero forward references). QW2 creates `daemon/tools/_tail_truncate.py`, QW6 consumes it — symbol-creation ordering satisfied within Phase 0.
- **Estimated savings:** ~14,240+ tokens/agent (≥3,800 + 5,340 + 2,500 + 2,600; the 5,340 and 2,600 figures are ESTIMATES pending the QW0a harness), plus output/proc savings (QW2/QW6, not counted in the persistent-context sum).
- **Kill switches:** `ENSEMBLE_SLIM_TOOL_DOCSTRINGS`, `ENSEMBLE_BASH_COMPACT`, `ENSEMBLE_BLUEPRINT_PROGRESSIVE`, `ENSEMBLE_SKILL_DEDUP_TURN1`, `ENSEMBLE_METADATA_ABSOLUTE_CAP`, `ENSEMBLE_PROC_LOGS_BOUND`.

### 4.0a Phase 1a — Blueprint scope-trimming for roles WITHOUT `blueprint_get`

- **Objective:** Roles that do not hold `blueprint_get` receive only the blueprint paragraphs relevant to their task — scoped from the task text plus path tokens inferred from it — plus a titles-only index of what was omitted (never a pointer they cannot follow). Low scoping confidence falls back to today's full block.
- **Authoritative copy:** phase1a-plan.md (same directory). Objective and link only here — the tasks, acceptance criteria, measurement protocol and gates are NOT restated.

### 4.1 Phase 1 — Output Compactor & History Optimization (Medium-Term P1)

- **Objective:** Ship a pure-Python output compactor with domain heuristics, eliminate the per-turn token-count hot path, compact historical ToolMessages, harden blueprint message identity, and extend tail preservation to the compaction paths.
- **Tasks:**
  0. Phase 1a — see phase1a-plan.md (authoritative copy; tasks not restated here)
  1. Create `daemon/tools/_output_compactor.py` — domain heuristics for pytest (passing tests collapse to 1 line; failing tests preserve header + file:line + exact assertion), git diff (stat header + hunk context budget, max 2–3 unchanged lines, 100 lines/hunk, 300–500 line total cap, reverse recovery hints), git status (--porcelain -b, preserve detached HEAD / rebase / merge conflict headers), git log (default -10, single-line format, 3-line body limit), ls/find/grep (collapse noise dirs, group grep by file). Tail-preserving truncation (head 15k + tail 12k). <2ms overhead. Intercept both exec and shell paths. **Phase 1b scope (authoritative copy: `phase1b-plan.md` — NOT restated here): 4 families in scope — pytest (with `pytest --collect-only` as a DISTINCT rule), git diff, grep, ls/find; git status/log are OUT (UNMEASURED — zero corpus files). The per-family MUST-SURVIVE contract, the `compacted: N lines -> M` marker and the collection hint live in `phase1b-plan.md` §2–§3.**
  2. Wire compactor into bash.py and proc_tools.py — SUPERSEDES Phase 0 QW2/QW6's generic tail-preserving truncation with the command-keyed heuristic path. Ownership is sequential, not duplicated: Phase 0 owns the first edit to these files (tail-preserve + ANSI strip), Phase 1 owns the superseding edit (heuristic path); Phase 0's truncation is retained verbatim as the kill-switch / raw fallback. `_tail_truncate.py` is WRAPPED/superseded by `_output_compactor.py` (not deleted). **Phase 1b wiring (authoritative copy: `phase1b-plan.md` §5 — NOT restated here): the DOMAIN compactor runs BEFORE `_tail_truncate` (leader ruling R4 — the tail net is a blind positional cut and the pytest FAILURES block sits mid-output); the seam points are `bash.py` between `:1799` and `:1825`, and `proc_tools.py` between `:2761` and `:2772`; `_tail_truncate` stays the unconditional final safety net.**
  3. Message-level token-count memoization in `loader.py:1211-1425` (`estimate_messages_tokens`): memoize per-message token counts keyed by `(message.id, content_hash)`. tiktoken caches the encoder internally via its module-level `ENCODINGS` registry (`registry.py:67-68`) — no encoder caching is needed; the hotspot is re-encoding message content strings every turn. Timing basis: recorded benchmarks 637 ms / 150 msgs and 845 ms / 510 msgs; the 122.9 ms / 75 msgs figure is an UNVERIFIED local probe (Wanderer) — the QW0a harness re-measures before/after.
  4. Historical ToolMessage compaction: after N ≥ 2 turns, replace `ToolMessage.content` (>500 chars) with `[Tool output compacted: ...]` stub, preserving `tool_call_id` pairing invariant (wired in `daemon/graph.py` via read-time compaction hook; Phase 2 cache breakpoint insertion is sequential over Phase 1 read-time compaction hook).
  5. Stable blueprint message IDs (P4a): EXTEND the EXISTING `_stable_id_for` at `daemon/services/context_block.py:92` with kind `"blueprint"` (plus `"turn_runtime"` in Phase 2), adding rows to the id-format table. Blueprint injection stays ONCE-PER-INSTANCE inside the cached prefix before BP3, superseding only when the underlying blueprint row changes — no accumulation of stale messages. In `daemon/services/context_messages.py`: extends Phase 0 QW3/QW5 additions with P4a context hook (sequential over Phase 0).
  6. Blueprint audience tagging + threshold 0.30 → 0.55 (P2): tag blueprints by audience; raise match threshold so only relevant blueprints inject. Additive DB migration: audience column on project_blueprints (`daemon/migrations/versions/20261130_000001_add_blueprint_audience.sql`) and the PG mirror in `daemon/manager.py::_ensure_postgres_columns`.
  7. Golden-output tests per compactor heuristic; pairing-invariant tests for ToolMessage stubs; performance budget tests (compactor <2ms, memo-hit token counting). **Phase 1b acceptance instrument (authoritative copy: `phase1b-plan.md` §6.4 — NOT restated here): per file, EVERY must-survive marker present in the input is present VERBATIM in the compacted output (0 violations). The committed corpus is GIT-RESIDENT ONLY (55 files / 2,064,596 B / 572,229 tok), scrubbed, self-describing, under `tests/benchmarks/fixtures/` — the 1a fixture+corpus precedent.**
  8. **Compaction-path tail preservation (new):** upgrade the pre-existing front-slice paths in `daemon/compaction.py` (`:1755`, `:1798`, `:1810`, `:1958`, `:1976` — Tool/Human messages front-sliced to 2,000 chars) to head+tail under the Tail Preservation invariant; explicit carve-out ONLY where a compaction summary is intended (head+tail is the safer default). Kill switch: `ENSEMBLE_COMPACTION_TAIL_PRESERVE=0`. **Phase 1b does NOT touch `daemon/compaction.py` — this task stays a Phase-1 task; 1b's role is the command-output seams only (`phase1b-plan.md` §5.2, §7.3).**
- **Deliverables:** `_output_compactor.py` (wrapping/superseding `_tail_truncate.py`) + wiring + token-count memoization + ToolMessage compaction + blueprint identity/audience changes + compaction.py tail-preserve upgrade + test suite + Phase 1a scope-trim lever and per-role harness extension (see phase1a-plan.md).
- **Exit criteria:** Heuristic coverage + golden outputs green; CPU budget met (compactor <2ms; memo-hit counting verified against the recorded benchmarks); zero pairing violations; no regression in tool-selection accuracy; compaction.py paths head+tail (or documented carve-out); Phase 1a exit criteria per phase1a-plan.md §7 (**AC1–AC17**).
- **Dependencies:** Phase 0 (compactor wraps the `_tail_truncate.py` helper from QW2). P4a stable IDs do NOT depend on the hybrid two-slot context model — that messaging dependency is UNUSED and NOT needed for this initiative; blueprint injection is already once-per-instance inside the cached prefix.
- **Estimated savings:** 65–85% on test/build/git output — HISTORICAL; PARTLY SUPPORTED (pytest) / REFUTED (git); per-family restatement + corpus-relative caveat: phase1b-plan.md §1.2/§1.5/§8. 5,000–50,000 tokens/session on historical ToolMessages; P2 (audience tagging + threshold) is folded into P3's blueprint projection — no separate savings line.
- **Kill switches:** `ENSEMBLE_OUTPUT_COMPACTOR=0`, `ENSEMBLE_TOKEN_COUNT_MEMOIZE=0`, `ENSEMBLE_HISTORICAL_TOOL_COMPACT=0`, `ENSEMBLE_BLUEPRINT_STABLE_ID=0`, `ENSEMBLE_BLUEPRINT_AUDIENCE=0`, `ENSEMBLE_COMPACTION_TAIL_PRESERVE=0`, `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0` (Phase 1a — see phase1a-plan.md §9).

### 4.2 Phase 2 — Layer-2 Dynamic Tool Dispatcher & Provider Caching (Strategic P2)

- **Objective:** Cut tool schema tokens ~80% aggregate (81.3% on leader, 82.4% on wanderer; 5-role average 80.3%) via a two-tier registry (shadow-then-flip) and instrument provider prompt caching.
- **Tasks:**
  1. Implement Two-Tier Tool Registry (Hybrid Seed + 7-Day Telemetry): 10–15 core tools bound directly; the rest (73+ MCP tools and specialized tools) routed via `execute_tool(name, args)` + the EXISTING `tool_help(tool_name: str | None = None, category: str | None = None)` (`daemon/tools/help.py:166`) — EXTEND the existing surface, do NOT create a colliding category-only variant of `tool_help`. Shadow mode first (log what would be routed), then flip. Routed calls record the INNER tool name in history so per-tool telemetry attribution survives the hop. In `daemon/tools/instance.py`: Phase 2 two-tier tool filter wiring is sequential over Phase 0 QW1 docstring slimming.
  2. Telemetry-driven tier assignment via `tool_usage_daily`: governed by the Deterministic Frequency-First Tier Assignment Predicate:
     ```python
     # Deterministic Frequency-First Tier Assignment Predicate:
     # 1. Hot Tool Rule: Any tool with Σcalls_7d >= 3 (HOT_CALL_THRESHOLD) is assigned to Tier 1 regardless of schema weight (avoids routing hops on hot tools).
     # 2. Heavy Tool Rule: For remaining tools (Σcalls_7d < 3), tools with schema_weight > 250 tokens are routed to Tier 2 (captures 82% of schema weight).
     # 3. Light Tool Packing: Remaining tools (Σcalls_7d < 3 and schema_weight <= 250) are packed into Tier 1 ascending by schema_weight until Tier-1 budget (<=4,500 tokens) is reached; any overflow moves to Tier 2.
     ```
     Expand categories before joining (meta.json tools.allow lists categories, not individual tools).
  3. Provider prompt caching instrumentation: stable prefix ordering (project, shared-context, skills at top in identical order); remove dynamic timestamps (microsecond ISO) and context-key UUIDs from the cacheable prefix; insert `cache_control: {"type": "ephemeral"}` breakpoints at the tail of tools, static persona, and context blocks. In `daemon/graph.py`: Phase 2 cache breakpoint insertion is sequential over Phase 1 read-time compaction hook.
  4. FC9 tool-schema budget CI-gate enforcement (full enforcement lands HERE; Phase 0 holds only the QW0c baseline): growth_tokens ≤ max(10_000, 0.25 × baseline_tokens) AND growth_pct ≤ 0.25; baseline and present legs use the same serialization form (sort_keys+compact).
  5. Cache-stability tests: prefix hash stable across turns/restarts; non-vacuity proofs per project convention.
  6. Tier-1 feasibility check: post-QW1, the Tier-1 bound set must fit ≤4,500–5,500 schema tokens (measured by the QW0a harness).
  7. Post-flip golden-task parity gate: routed vs bound result parity on the QW0b golden task set.
- **Deliverables:** Two-tier registry + telemetry assignment + prompt-cache instrumentation + FC9 CI gate + tests.
- **Exit criteria:** Shadow-mode observation complete; cache hit-rate improvement measured; FC9 CI gate enforced and green; Tier-1 feasibility ≤4,500–5,500 tok confirmed; post-flip parity gate green; two-tier registry flipped only after shadow-mode green.
- **Dependencies:** Phase 1 (P4a stable blueprint ids); 7 days of telemetry accumulation before tier assignment.
- **Estimated savings:** ~25k → ~4.5k schema tokens (~80% aggregate (81.3% on leader, 82.4% on wanderer); 5-role average 80.3%); provider cache hit-rate improvement (unmeasured baseline — capture before/after).
- **Kill switches:** `ENSEMBLE_TWO_TIER_REGISTRY=0`, `ENSEMBLE_PROMPT_CACHE=0`.

## 5. Invariants (binding, REJECT-grade if violated)

1. **Tail preservation.** Never front-slice output; truncation is always head+tail with an explicit marker. The LLM must retain access to test summaries, failure counts, and exit status. This extends to the pre-existing front-slice paths in `daemon/compaction.py` (`:1755`, `:1798`, `:1810`, `:1958`, `:1976`), upgraded in Phase 1 Task 8; the ONLY carve-out is where a compaction summary is intended (head+tail is the safer default).
2. **tool_call_id pairing.** Historical ToolMessage stubs must preserve the `tool_call_id` pairing invariant; a stub with a missing/wrong pairing is REJECT-grade.
3. **Behavior-preservation of model-facing tool contracts in quick wins.** Slimming docstrings must not remove parameter descriptions, required/optional semantics, or return-shape notes (including `Field(description=)` text) the model relies on.
4. **Prompt-cache prefix stability.** Stable context blocks (project, shared-context, auto-load skills) stay at the top in identical order across runs; the base SystemMessage retains only static persona and append_context_injection_defense (100% byte-frozen prefix); runtime-dependent sections (microsecond timestamp, context-key UUID, user language, platform context, and allowed-models) are isolated into [SYSTEM CONTEXT: Turn Runtime] after BP3; BM25-injected dynamic skills are evaluated per turn.
5. **Single-ownership (edit-level).** Each file edit is claimed by exactly ONE phase task; a later phase may supersede an earlier phase's edit to the same file ONLY when the later task explicitly names the earlier task it supersedes (e.g., Phase 1 Task 2 supersedes QW2/QW6 via `_output_compactor.py` wrapping `_tail_truncate.py`).
6. **Symbol-creation ordering.** Every symbol in a phase's exit criterion is CREATED within or before that phase; no forward references to later-born symbols.
7. **FC9 tool-schema budget rule.** growth_tokens ≤ max(10_000, 0.25 × baseline_tokens) AND growth_pct ≤ 0.25; baseline and present legs use the same serialization form (full OpenAI schema JSON, `sort_keys+compact`, `cl100k_base`).
8. **Self-install philosophy.** No host-binary prerequisites; pure Python only. rtk native binary and shell-wrapper options are rejected (BUSL licensing [external source, unverified locally], multi-arch maintenance, /bin/sh bypass).
9. **Kill switch.** Every change is behind a kill switch where feasible; flipping a kill switch restores prior behavior with no data migration — EXCEPT the bash head+tail bugfix, which has no legacy-revert switch (front-slicing was the defect; `ENSEMBLE_BASH_COMPACT=0` disables only the ANSI strip / line cap cosmetics).
10. **State carriage.** N/A for this initiative (no GET/reporting surface with running truth is introduced); retained for template completeness.

## 6. Risk Management

| # | Risk | Likelihood | Impact | Mitigation | Owner phase |
|---|------|-----------|--------|------------|-------------|
| 1 | Compaction hides a failure signal (pytest heuristic strips the wrong line) | Medium | High | Golden-output tests per heuristic; preserve failing-test header + file:line + exact assertion; kill switch restores raw output | Phase 1 |
| 2 | Tool schema slimming degrades tool-selection accuracy | Low | High | Docstring-only slimming with `Field(description=)` preserved; `_full_doc_` clean revert; QW0b golden prompt set regression gate; QW0c FC9 baseline | Phase 0 |
| 3 | Blueprint disclosure loses needed context (agent can't find a blueprint) | Medium | Medium | Mechanical gate: `blueprint_get` resolves 100% of golden blueprint-needed prompts; hit-rate baselined by QW0a and compared across the change; threshold tuning; kill switch | Phase 0/1 |
| 4 | Metadata cap drops operationally critical keys | Low | High | Priority-ordered allowlist shedding (critical keys survive first) + role-gated allowlist; verify all 55 non-opt-out agents still receive critical keys via the QW0a harness | Phase 0 |
| 5 | Two-tier registry adds a dispatch hop / breaks prompt caching | Medium | Medium | Shadow mode first; routed calls record the INNER tool name in history; flip only after green; cache-stability tests; post-flip parity gate | Phase 2 |
| 6 | Prompt-cache breakpoints misconfigured → cache never hits | Medium | High | Prefix-hash stability tests across turns/restarts; verify cache_control placement | Phase 2 |
| 7 | Historical ToolMessage stub breaks pairing | Low | Critical | Pairing-invariant tests; tool_call_id preserved verbatim in stub | Phase 1 |
| 8 | Token-count memoization changes estimates | Low | Medium | Memo key `(message.id, content_hash)` invalidates on content change (tiktoken's own encoder cache at `registry.py:67-68` is untouched); regression test on estimate accuracy vs QW0a harness | Phase 1 |
| 9 | rtk native binary / shell wrapper reintroduced (violates self-install) | Low | High | Rejected options documented; invariant #8; any future proposal must be pure Python | All |
| 10 | Stale blueprint messages accumulate in checkpoints (no supersede) | Medium | Medium | P4a stable IDs (`_stable_id_for`, `daemon/services/context_block.py:92`) + supersede-in-place — supersede only when the underlying blueprint row changes; injection stays once-per-instance in the cached prefix | Phase 1 |
| 11 | Compaction tail-preserve upgrade misses a path or breaks an intended compaction summary | Low | Medium | Audit all five `daemon/compaction.py` sites (`:1755`, `:1798`, `:1810`, `:1958`, `:1976`); head+tail default with explicit intended-summary carve-out; `ENSEMBLE_COMPACTION_TAIL_PRESERVE` kill switch; golden tests on compaction outputs | Phase 1 |
| 12 | Blueprint scope-trimming under-injects a tool-less role (a task-relevant paragraph is omitted) | Medium | High | Fail-open — any §4.5 confidence rule renders today's full block (incl. the zero-contribution rule, AC8); whole-paragraph granularity only (never partial truncation); the omitted index carries titles only, NO pointer; own kill switch `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`; per-role before/after measurement (phase1a-plan.md §8) | Phase 1a |
| 13 | **Frozen first-message task drift** — the blueprint block is built ONCE from the turn-1 text; later turns cannot re-scope it | Medium | Medium | Mitigations the rails already give: the §4.5 fallbacks return the full block on low confidence. **What they do NOT cover:** a later turn that is unrelated to the turn-1 text keeps the turn-1 scoped block for the whole instance lifetime — no rail detects it; only the measured corpus catches it | Phase 1a |
| 14 | **Paraphrase lexical miss** — BM25 overlap misses a relevant paragraph (paraphrase, no shared tokens) | Medium | High | Mitigations the rails already give: the zero-contribution rule (AC8) returns the full block when NOTHING clears `τ`. **What they do NOT cover:** the case where SOME paragraph clears `τ` and the relevant one does not — a partial under-injection no rail catches | Phase 1a |

## 7. Test Strategy

- **Golden-output tests per compactor heuristic:** pytest pass/fail, git diff/status/log, ls/find/grep — each with a captured real output fixture and an expected compacted output. Non-vacuity proof: mutate the heuristic, assert the test fails.
- **Token-count regression gates:** schema tokens per role (leader/developer/tester/reviewer/wanderer) and context-injection tokens per agent, measured before/after each phase by the QW0a harness (`sort_keys+compact` JSON + `cl100k_base`). FC9: baseline-only in Phase 0 (QW0c); full CI-gate enforcement in Phase 2.
- **Mutation / non-vacuity proofs per project convention:** every gate node carries a RED proof; badges/prose are not evidence.
- **Pairing-invariant tests for ToolMessage stubs:** assert tool_call_id equality before/after compaction; assert no orphaned tool results.
- **Cache-stability tests:** prefix hash stable across turns and restarts; dynamic fields excluded from cacheable prefix.
- **Performance budget tests:** compactor <2ms per call; token-count memoization eliminates the per-turn re-encoding hot path — baseline recorded benchmarks 637 ms / 150 msgs and 845 ms / 510 msgs (the 122.9 ms / 75 msgs figure is an UNVERIFIED local probe (Wanderer); the QW0a harness re-measures before/after).
- **Parity tests (Phase 2):** routed vs bound result parity on the QW0b golden task set, post-flip.

## 8. Rollout Gates

### Phase 0 gate
- All six quick wins merged.
- Before/after token measurements recorded per role and per lever by the QW0a harness.
- Zero tool-contract regressions on the QW0b golden prompt set.
- QW0c FC9 baseline check passes (full FC9 CI-gate enforcement is Phase 2).
- Kill switches verified functional (flip each, confirm revert; note: no switch reverts bash head+tail to legacy front-slicing).

### Phase 1 gate
- Heuristic coverage + golden outputs green.
- CPU budget met (compactor <2ms; memo-hit counting verified against recorded benchmarks).
- Zero pairing violations.
- Stable blueprint IDs verified (no stale-message accumulation in checkpoint).
- Compaction paths head+tail (or documented intended-summary carve-out).
- Phase 1a gate (see phase1a-plan.md §10): Gates green: new lever verified in **both** states; Phase 0 levers re-verified in both states after the swaps; Tier-1 dual-side **NET-NEW = ∅**; golden suite unchanged; FC9 unchanged.

### Phase 2 gate
- Two-tier registry observed in shadow mode first (≥7 days telemetry).
- Cache hit-rate improvement measured (before/after).
- FC9 CI gate enforced and green.
- Tier-1 feasibility ≤4,500–5,500 tok confirmed post-QW1.
- Post-flip golden-task parity gate green.
- Registry flipped only after shadow-mode green.

## 9. Success Metrics

Schema-token basis throughout: full OpenAI schema JSON serialized `sort_keys+compact`, counted with `cl100k_base`; spawn_instance 3,095 (full) vs send_message 2,524.

### Before/after token table per lever

| Lever | Before | After | Reduction |
|-------|--------|-------|-----------|
| Persistent context per agent | 19,696 tokens = 6,240 (blueprint) + 4,096 (metadata ceiling) + 2,500 (turn-1 skills) + 6,860 (other persistent) | 9,260 tokens = 900 + 1,500 + 0 + 6,860 | ~10,436 tokens (~53%) |
| Blueprint block | 6,905 tok o200k_base / 6,864 tok cl100k_base (27,488 chars, real 5-set — the ~6,240-token figure was an ESTIMATE) | 512 tok o200k_base / 519 tok cl100k_base (3 tool-bearing roles) / further (P2); 1a: tool-less roles — target band per phase1a-plan.md | ~85%+ (tool-bearing) |
| Metadata section | uncapped in practice (all 11 allowlisted keys bypass via the hatch) | ≤16,384 chars (absolute, priority-ordered shedding) | ~2,600 tokens (ESTIMATE — QW0a harness) |
| Turn-1 skill injection | duplicated ~2,500 tokens | deduped | ~2,500 tokens |
| Tool schema (leader) | 24,093 tokens (105 tools) | ~4,500 tokens (two-tier) | 81.3% |
| Tool schema (developer) | 19,269 tokens (65 tools) | ~4,500 tokens | ~77% |
| Tool schema (tester) | 23,707 tokens (91 tools) | ~4,500 tokens | ~81% |
| Tool schema (reviewer) | 21,556 tokens (72 tools) | ~4,500 tokens | ~79% |
| Tool schema (wanderer) | 25,551 tokens (108 tools) | ~4,500 tokens | ~82% |
| bash output (worst case) | 37,500 tokens (150k chars, front-sliced) | head 15k + tail 12k (~6,750 tokens) + ANSI strip | ~82%+ and correctness fix |
| proc_logs (worst case) | ~100,000 tokens (5,000 lines) | bounded (head+tail) | ~90%+ |
| Output compactor (test/build/git) | baseline | per-family restatement (measured): pytest **~60–85 %** · pytest `--collect-only` **~100 % of the node-list payload** (≈39 % of corpus tokens) · git diff **~3 % ONLY** (the `del` payload is 88.5 % of the family and IS the change) · grep **~4 %** without a per-file cap · ls/find **NO MEASURED BASIS** · git status/log **UNMEASURED** (zero corpus files) | **65–85 % is PARTLY SUPPORTED (pytest) / REFUTED (git)** — every figure is **CORPUS-RELATIVE** (a test-runner corpus), NOT fleet-relative; restatement + receipts: `phase1b-plan.md` §1.2 / §1.5 / §8 |
| Historical ToolMessages (multi-turn) | 5,000–50,000 tokens | stubbed (>500 chars) | large |
| Token-count memoization | 637 ms / 150 msgs; 845 ms / 510 msgs (recorded benchmarks; 122.9 ms / 75 msgs = UNVERIFIED local probe (Wanderer)) | memo hit, no per-turn re-encode | hot path eliminated |

*Footnote (Revision 3):* the 19,696 → 9,260 persistent-context arithmetic (the §1 bullet and the "Persistent context per agent" row above) used the ~6,240 blueprint ESTIMATE; it is re-based by the Phase 1a harness against the measured 6,905 tok o200k_base / 6,864 tok cl100k_base real-set figures (see phase1a-plan.md §8).

*Annotation (R2, leader 2026-11-30):* `phase0_current_tokens.json` books the **3-of-51 BEST CASE** (79 tok cl100k_base, tool-bearing meta), **not a fleet-wide figure**; fleet-wide per-role numbers land in the new `phase1a_*.json` snapshots (phase1a-plan.md §8).

**Cumulative target:** persistent context 19,696 → 9,260 tokens (~53% reduction; arithmetic in §1); tool schema ~25k → ~4.5k (~80% aggregate (81.3% on leader, 82.4% on wanderer); 5-role average 80.3%); plus output/history savings of 5,000–50,000 tokens per multi-turn session.

## 10. Decisions Requested (Emperor)

1. **Ratify Phase 0 quick-win order.** Recommended: execute in ranked order 1→6 (QW1 docstring slimming first — highest schema-token impact, lowest risk), with QW0a–QW0c (harness, golden set, FC9 baseline) landing BEFORE any quick win. Alternative: reorder by file locality to reduce merge conflicts.
2. **Approve docstring relocation policy + `_full_doc_` pattern.** Recommended: relocate internal dev notes/incident notes/ASCII flowcharts/examples to a non-serialized home (`daemon/tools/_internal/` docs or the knowledge base via `experience()`) AND adopt the `_full_doc_` repository pattern — slim model-facing text in `__doc__` (serialized), full internal text in `_full_doc_` (never serialized); `ENSEMBLE_SLIM_TOOL_DOCSTRINGS=0` cleanly swaps `__doc__`/`_full_doc_` at schema assembly time. Alternative: strip at serialization time only (rejected — no clean in-source revert).
3. **Approve two-tier registry shadow-then-flip approach.** Recommended: shadow mode ≥7 days, then flip with kill switch, plus the post-flip golden-task parity gate. Alternative: big-bang flip (rejected — risk of tool-selection regression with no rollback signal).
4. **Confirm BUSL/self-install stance (no native rtk).** Recommended: pure Python compactor; reject rtk native binary and shell wrapper. Alternative: vendor rtk as a Rust binary (violates self-install philosophy and BUSL licensing). Note: rtk external details (60–90% claims, BUSL engine licensing) are externally sourced and unverified locally (`.agents/shared/planning/tokeneconomizer-study/evidence-external.md`).
5. **Ratify QW5's supersession of POK §4.8 AC6/AC15.** Recommended: supersede the intentional recovery hatch (`or dropped == len(variable_keys)`, `context_messages.py:1286`) with priority-ordered allowlist shedding + role-gated allowlist under the absolute 16,384-char cap — recovery intent preserved (critical keys survive first), cap restored. Alternative: keep the hatch and add a hard cap beside it (rejected — leaves the bypass open).
6. **Approve metadata allowlist role-gating.** Recommended: role-gated allowlist as part of the QW5 single behavior. Alternative: cap-only without role gating (weaker savings).
7. **Approve blueprint threshold 0.30 → 0.55 + audience tagging.** Recommended: ship in Phase 1 (Task 6). Alternative: defer to Phase 2 pending telemetry on blueprint hit-rates.
8. **Approve compaction-path tail preservation.** Recommended: upgrade the five `daemon/compaction.py` front-slice sites to head+tail under the Tail Preservation invariant, with an explicit carve-out only where a compaction summary is intended; `ENSEMBLE_COMPACTION_TAIL_PRESERVE` kill switch. Alternative: leave compaction paths front-sliced (rejected — same blind-to-the-tail defect class as the bash bug).

---

## Research Insights

Key findings that shaped this plan (full evidence in investigation.md):
- `context_injection_mode` has been **deleted** — "HumanMessages mode is the only mode now (ADR-8)" (`instance_lifecycle.py:1276`); HumanMessages persistence path `persistence.py:1164`.
- **Related-project token basis (single basis for this plan):** "74k tokens" was the HISTORICAL whole-project-JSON pre-cap basis (408,809 B); post-cap, `POK_METADATA_SECTION_CAP_CHARS = 16,384` caps non-allowlisted JSON (~4,096-token CEILING, not a live measurement); blueprint-active projects' allowlisted keys expand the section beyond 16,384 chars. This plan's basis: measured rendered-section chars, converted with `cl100k_base`; estimates pending the QW0a harness.
- The metadata allowlist escape hatch `or dropped == len(variable_keys)` (`context_messages.py:1286`) is the INTENTIONAL recovery path ratified by POK §4.8 AC6/AC15 — QW5 supersedes it (not a "bug fix"; a ruled supersession).
- Blueprints have random uuid4 ids and no supersede mechanism — frozen in checkpoints forever; fixed by EXTENDING the existing `_stable_id_for` (`daemon/services/context_block.py:92`) with kind `"blueprint"`.
- `daemon/tools/bash.py` line 1818: `content[:150000]` front-slice; `_MAX_LOG_LINES = 5000` in proc_tools.py.
- `tool_usage_daily` (v0.31.25) columns `{day, project_id, tool_name, agent_id, call_count, updated_at}`, PK (day, project_id, tool_name, agent_id); meta.json tools.allow lists CATEGORIES (expand before joining).
- Compaction thresholds: precall gate `PRECALL_COMPACTION_RATIO = 0.95` (`graph.py::_maybe_precall_compact_95`); proactive ladder 80% pre-dispatch → 95% pre-call → CLE ~600k ungated backstop.
- TokenEconomizer study (external source, unverified locally: `.agents/shared/planning/tokeneconomizer-study/evidence-external.md`): RTK as a fixed-strategy competitor cut cost on Django but raised it on SymPy — cost control must adapt per repository.
- Bash tool runs `/bin/sh` (dash), not bash — this is why the rtk shell-wrapper option is broken.
- tiktoken caches the encoder internally via its module-level `ENCODINGS` registry (`registry.py:67-68`); the real hotspot is re-encoding message content strings every turn in `estimate_messages_tokens` (`loader.py:1211-1425`) — hence memoization, not encoder caching.
- Existing surfaces to EXTEND (not re-create): `_stable_id_for` at `daemon/services/context_block.py:92`; `tool_help(tool_name: str | None = None, category: str | None = None)` at `daemon/tools/help.py:166`; reasoning-echo denylist ClassVar at `daemon/graph.py:3605-3663`.
- ~22–30% figure: the 5,619-token pair (spawn_instance 3,095 + send_message 2,524) against the measured per-role schema budgets (19,269–25,551) spans roughly 22–30% depending on role.

## Open Questions

1. Should the output compactor's pytest heuristic treat `pytest -x` (stop-on-first-failure) specially, or rely on the generic failing-test path? (Recommendation: generic path; `-x` still emits the failing header.)
2. For historical ToolMessage compaction, is N ≥ 2 turns the right threshold, or should it be N ≥ 3 to preserve more recent context? (Recommendation: N ≥ 2 per findings; revisit if golden tests show context loss.)
3. Should provider prompt caching be gated behind a per-model denylist (like reasoning-echo, `daemon/graph.py:3605-3663`) for endpoints that reject `cache_control`? (Recommendation: yes — mirror the denylist pattern in `reasoning_echo_disabled_models`.)
4. Where should relocated docstring internal notes live — `_internal/` doc file or knowledge base? (Recommendation: knowledge base via `experience()` for searchability; `_internal/` for large reference material; `_full_doc_` stays as the in-source swap source either way.)
