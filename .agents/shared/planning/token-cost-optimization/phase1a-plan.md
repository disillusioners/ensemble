# Phase 1a — Blueprint scope-trimming for roles WITHOUT `blueprint_get`

## 0. Header

- **Date:** 2026-11-30 · **Author:** plan-creation worker (commissioned via planner[v2]) · **Status:** amendment RATIFIED (leader R1–R5) + plan-review fixes applied 2026-11-30 (B1, B2, M1–M12)
- **Worktree:** `/home/nea/ensemble-src-wt-tc-p1a` · **Branch:** `feature/token-cost-p1a-blueprint-scope` · **Base:** `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (= `origin/latest`)
- **Supersedes:** nothing. **Sequential over** the Phase 0 QW3/QW5 edits to `daemon/services/context_messages.py` — Phase 1a never re-owns a Phase 0 edit.
- **Companion (authoritative for the initiative):** `plan-overview.md` (same directory). This file is the **single authoritative copy for Phase 1a**; siblings cite it and never restate it.
- **Binding evidence:** `/tmp/wanderer-tc-p1a/VERIFICATION-REPORT.md` §1–§9 (Wanderer, read-only, tree `@10f4a0261`). §10 is Phase 1b, out of scope here.

## 1. Goal

**Emperor's design goal.** Roles that do NOT hold `blueprint_get` receive only the blueprint sections relevant to their task — scoped from the task text plus target paths/modules inferred from that text, matched against blueprint section metadata — plus a compact index of what was omitted.
**Leader decisions (binding).**
- **D1 — scope of 1a.** 1a owns **(b)** scope-trimming for tool-less roles and **(c)** the per-role harness extension. **(a)** widening `blueprint` allow-lists is OUT of scope → follow-up with trade-offs (§13).
- **D2 — acceptance baseline.** The LIVE real set (5 blueprints) is the headline: full block **6,905 tok o200k_base / 6,864 tok cl100k_base**. The synthetic single-blueprint fixture (**4,464 tok cl100k_base** — the harness basis; its `o200k_base` figure is to be derived by the 1a harness, AC11) stays as the deterministic regression fixture. The misleading best-case booking is corrected by ANNOTATION, never by mutating the committed Phase 0 receipts (§8e, §14 R2).
- **D3 — amend the ratified plan.** Retroactively authorise the existing `_agent_has_blueprint_get` gate; add Phase 1a; correct the baselines; record the compact index as **512 tok o200k_base / 519 tok cl100k_base** against the plan's "≤900 per agent" criterion (the QW3 success-criterion bullet in `plan-overview.md` §2 Quick Win 3 — cited by heading, not by line, so the pin cannot redden).
- **D4 — guard rails.** Low scoping confidence ⇒ today's full block (fail-open; never under-inject). The 3 compact-index roles stay byte-identical. Own kill switch, default ON; switch OFF ⇒ byte-identical to today. Omitted index = titles only, NO pointer.

**Tokenizer rule.** Every token figure in this plan names its basis and is given in **both** `cl100k_base` (Phase 0 harness basis) and `o200k_base`. Where the verification report measured only `o200k_base`, the `cl100k_base` figure is marked **to be derived by the 1a harness** (AC11) — it is never estimated here.

## 2. Verified facts

Receipts copied from the verification report; not re-derived here.

| # | Fact | Value | Receipt |
|---|---|---|---|
| F1 | Live full-verbatim block, real 5-blueprint set | 27,488 chars / **6,905 tok o200k_base** / **6,864 tok cl100k_base** | VR §5 `:158-162` |
| F2 | Compact index, same set (3 tool-bearing roles) | 1,671 chars / **512 tok o200k_base** / **519 tok cl100k_base** — a **LIVE measurement**: it must be **re-measured against the live tree** for the live number. The **committed fixture reproduces it exactly** (1,671 ch / 512 o200k_base / 519 tok cl100k_base) **because it carries the row `id` values**; an id-less fixture would render 1,634 ch / 411 / 418. Figures unchanged | VR §5 `:161` |
| F3 | Block decomposition | body 22,685 chars / 5,787 tok (o200k_base); `file_refs` 4,267 chars / 983 tok (o200k_base); structural overhead 536 chars / **135 tok** (o200k_base) | VR §5 `:154`, `:167` + arithmetic below |
| F4 | Granularity | **48 paragraphs** across the 5, mean **121 tok/paragraph** (o200k_base), min 33, max 423 | VR §5 `:166` |
| F5 | Population | 55 `agents/*/meta.json` minus 2 `_`-prefixed template dirs minus 2 opt-outs ⇒ **51 receivers**; of those **3 tool-bearing** (explorer, tester, wanderer) and **48 gate-tool-less** (47 scannable + 1 ambiguous `watcher`) | VR §2 `:53-56` |
| F6 | QW3 is NOT live | running release `v0.31.68` (`07a6fa8a`) predates Phase 0 (`10f4a0261`) by 12h17m ⇒ **today EVERY role pays the full block** | VR §4 `:117-129` |
| F7 | Gate + decision branch | `_agent_has_blueprint_get` `daemon/services/context_messages.py:2299-2318`; branch `:2333` | VR §3 `:79-80` |
| F8 | Seam inputs | `user_query` only; **no path list, no context dict** at the seam (`context_messages.py:2374-2386`, `:2882-2889`) | VR §3 `:95-107` |
| F9 | Storage granularity | **No section metadata exists** — core has 0 headings, only 2 of 55 have any ⇒ "sections" = paragraphs | VR §6 `:205-211` |
| F10 | `file_refs` signal | near-disjoint across the 5 (Core 3, Designer 2, Pause-Resume 2, Frontend 0, Self-Upgrade 0) | VR §5 `:168` |
| F11 | Env-flag copies | **19 constants / 20 readers = 6 new (Phase 0) + 13 pre-existing** (the VR's 18 counted readers only — leader-verified re-census, §9); **no shared helper exists** | VR §7 `:232-266`, `:255` |
| F12 | Harness limitation | `ROLES` is schema-only; the blueprint leg is single-shot with a hardcoded tool-bearing meta ⇒ the committed 79-token figure is the **BEST CASE** | VR §9 `:355-386` |
| F13 | Harness tree trap | the project venv's editable install points at the stale main checkout; `_REPO_ROOT` derives from the SCRIPT's own `__file__` (`measure_tokens.py:40`), NOT from CWD — the trap is invoking the MAIN checkout's copy of the harness; the `sys.path` insert (`:41-42`) then puts the worktree ahead of the venv's editable `.pth` | VR §9 `:400-401` |

**Re-derived arithmetic (o200k_base):** body 5,787 + `file_refs` 983 = 6,770; 6,905 − 6,770 = **135 tok structural overhead**; 5,786 ÷ 48 = **120.5 ≈ 121 tok/paragraph**. Char-level (encoding-independent): 22,685 + 4,267 + 536 = 27,488.

## 3. Falsification table

| # | Claim | Verdict | Receipt |
|---|---|---|---|
| c1 | After QW3 only explorer/tester/wanderer get the compact index; tool-less roles still get the full verbatim block | **CONFIRMED** (code-level) **+ 2 corrections**: the tool-bearing set is exactly **3** (`blueprinter` carries the category but sets `blueprint_inactive=true` ⇒ receives nothing); and **QW3 is NOT live** ⇒ today nobody gets the compact index | VR `:16` |
| c2 | The full block costs ~4.4k tokens per instance | **REFUTED as stated** — right magnitude, wrong number/basis/unit: **6,905 o200k_base / 6,864 cl100k_base**; 4,464 is the harness's **synthetic single-blueprint** fixture; "per instance" is wrong — the block is built once but **PERSISTENT** ⇒ re-paid every turn | VR `:17`, `:160-162`, `:184-187` |
| c3 | The reason tool-less roles still get the full block is that the alternative was a pointer they cannot follow | **CONFIRMED** — verbatim in code | VR `:18` |
| c4 | The plan's P3 assumed on-demand pull for every agent | **CONFIRMED** — the shipped gate is a code-level addition the plan never authorised (plan↔code divergence) | VR `:19`, `:301-309` |
| c5 | "Phase 0 follow-up #3 = extract a shared env-flag helper" | **REFUTED — no such item exists** in the plan set or the Phase 0 verification report. The real anchor is the tidier Low (`6× duplicated env-flag polarity rule`, `.agents/tidier/notes.md:8`). The copy count is **19 constants / 20 readers = 6 new + 13 pre-existing** | VR `:257-266` |
| c6 | arch §4.1's "≤450 tokens" budget | **REFUTED** — measured **512 tok o200k_base / 519 tok cl100k_base** for the compact index (real 5-set) | VR §5 `:161` |
| c7 | The Emperor's "blueprint section metadata" exists to scope against | **REFUTED as a premise** — no section metadata exists; the granularity is **paragraph + file_refs** | VR §6 `:205-211` |
| c8 | "50 tool-less roles are scannable" | **CORRECTED to 47 scannable** (of 48 gate-tool-less) — `watcher` is capability-ambiguous (empty `tools.allow` ⇒ all tools at runtime) and is never scoped | VR §2 `:63` |

## 4. Design contract (WHAT — not HOW)

### 4.1 Scoping UNIT
- A blueprint **paragraph** = `content` split on blank lines. The Emperor's word "sections" maps to **paragraphs**: there is no section metadata (F9). Per-blueprint metadata available at the seam: `name`, `kind`, `score`, `tags`, `trigger_queries`, `file_refs` — the authored `file_refs` path list is the second scoping axis (F10).
- Retention granularity is **whole-paragraph**: a paragraph is kept WHOLE or omitted WHOLE. Never partially truncated (anti front-slice).

### 4.2 Relevance INPUTS
- `user_query` only — the first user message; the block is rebuilt once per instance (F6, F8). **Path tokens are inferred from the task text** (regex for file paths and directory tokens), since no path list reaches the seam (F8). Matching surfaces: `file_refs` (basename or path-prefix), paragraph text, `trigger_queries`.

### 4.3 Mechanism (proposal only — implementation is the developer's)
**Scorer (named, B2a):** min-max normalised BM25 **mirroring `daemon/services/blueprint_matcher.py:342-363`** (min-max normalisation to [0,1]; span==0 ⇒ 1.0/0.0 edges), computed over the **39 AREA paragraphs (Core excluded)**, **per PARAGRAPH**, **additive**, **capped 1.0**. The `file_refs` boost is pinned at **+0.30**, applies to **PARAGRAPH scores** and **NEVER retains a whole blueprint** (near-disjoint ⇒ strong scope signal, F10). **Trigger queries are a per-blueprint boost** (additive, capped 1.0, same shape as the `file_refs` +0.30 boost; consistent with matcher BM25 inputs at `daemon/services/blueprint_matcher.py:21-24`); they boost paragraph scores without whole-blueprint retention. Threshold `τ` is a **measured, not asserted**, constant. **τ is a MINIMUM score threshold — a HIGHER τ retains FEWER paragraphs** (the more aggressive cut), a **LOWER τ retains MORE paragraphs** (errs toward inclusion). Start from `τ ≈ 0.12` (below the blueprint-level 0.30 because paragraph text is far shorter) and let the harness (§8) tune it to the AC13 band — **tuned on the harness corpus, then FROZEN; the tuning set and the frozen value are recorded in the **T3b report + `tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json`** (AC13 (i)). A LOW `τ` errs toward inclusion; failing to retain falls back to the full block, so the error direction is never under-injection.

**τ ENVELOPE, not a hard-coded value (B2b).** Reviewer sweep on a real corpus N=1,219 (0 texts trip rule 1), re-derived on the frozen template: `τ=0.12` → 4,601 tok (33.4 % smaller); `τ=0.40` → 3,266 (52.7 %, 186 tok headroom); `τ=0.50` → 2,854 (58.7 %); fallback 0.57 % (7/1,219). The band is reachable at **τ≈0.40 with no rail relaxed**; the developer may deviate from 0.40 **only with evidence + a note to the leader**. *(Pre-scrub calibration run; post-scrub + `trigger_queries` re-derivation: `<PENDING_REPIN: frozen τ + envelope figures (τ=.12/.40/.50 tokens, % smaller, fallback %)>` — the developer re-derives and records.)*

### 4.4 Core Architecture — ALWAYS ON, never trimmed
Core is 4,067 chars / **911 tok o200k_base** **BODY ONLY** (cl100k_base to be derived by the harness, AC11); the **measured Core render** is precisely the frozen template's header + the Core body + the Core `For more detail read:` line, **EXCLUDING omitted-index lines** = **4,913 chars / 1,096 tok o200k_base / 1,087 tok cl100k_base** (measured via the real renderer + the committed fixture) ⇒ the budget left for trimmable content is **2,356 tok o200k_base** (= 3,452 − 1,096; the +94 tok / +4 % shift over 2,262 is the conservative direction per the reviewer). The **shared index preamble (~94 tok) is NOT deducted from the threshold**, so a worst-case per-entry render may exceed the 3,452 ceiling by ≤ ~94 tok — tolerable because the band is a **MEAN** (AC13 (ii)). Note **1,190 = Core + shared index preamble** and was NOT the Core block. Core is **force-included in every scoped render** because the matcher always returns core (slot 1, score 1.0) even when unmatched. It stays whole in every scoped render. Justification against never-under-inject: Core is the cross-cutting map (agents, prompt artifacts, migrations-per-table, pause-first, repositories) whose invariants are **not task-local** — a task about the frontend still needs the write-refusal and migration rules. Trimming Core risks under-injection for **every** role, so it is excluded from the trimmable set by contract, not by heuristic.

### 4.5 Confidence rule ⇒ FULL block (fail-open)
The scoped render is abandoned and today's **full verbatim** block is returned when ANY of these holds:
1. the task text is below the floor (**< 6 tokens or < 40 chars**);
2. **zero** paragraphs score ≥ `τ` across the trimmable blueprints (the scorer-side trigger — the render-side backstop for the same zero-contribution predicate is rule 6 / AC8);
3. the scoped block would be **≥ the full block in characters** (scoping bought nothing);
4. **any exception** is raised inside the scoper (fail-open, never a partial render);
5. the scope kill switch is OFF;
6. **zero contribution** — the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs ⇒ the scoped render is **byte-identical to the full verbatim block** (AC8) — the matcher admitted a blueprint the scoper then dropped, so scorer and matcher disagree entirely ⇒ full block.
7. the role's capability is **ambiguous**: `tools.allow` is empty or absent (⇒ the runtime grants **every** tool, `daemon/registry.py:124`, `daemon/tools/instance.py:484-489`), so the role may in fact hold `blueprint_get` while the gate says it does not. The scoped path refuses to trim such a role ⇒ it stays on the full block. This is the `watcher` case (§12 S1): its gate answer is wrong, and the fail-open direction is the safe one.
8. a **retained paragraph is LARGER than the remaining budget** (= "3,452 − measured Core render" = **3,452 − 1,096 = 2,356 tok o200k_base** on the frozen template, after the force-included Core, §4.4) ⇒ today's full block. Rationale: 7 of 55 blueprints are single-paragraph and the largest is 3,723 tok — an oversized ATOMIC paragraph cannot be trimmed, so the only safe response is the full block.

A **trimmable** blueprint whose best paragraph scores < `τ` is **omitted whole** (title only in the index). Core is never omitted. Rule 7 removes `watcher` from the scannable set ⇒ **47 of the 48 gate-tool-less roles are scannable** (F5).
**Offline-safe encoder:** the scoper never fetches the encoder inline (§4.7); until warm it uses the **byte-basis estimate**, which over-counts ⇒ keeps more ⇒ fails open, plus a one-time WARN.

**Zero-contribution predicate (rules 2 and 6, GR2, AC8).** Rules 2 and 6 are the two sides of ONE predicate: rule 2 fires on the scorer (nothing cleared `τ`), rule 6 on the render (nothing survived into the render even though the matcher admitted an area blueprint). Both are the same fail-open outcome. The acceptance form is fixed by **AC8** — "the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs" — and **GR2** is the matching rule: a role is scoped only when ≥ 1 TRIMMABLE paragraph is retained from the matched set; a matched area blueprint with no paragraph ≥ `τ` is omitted whole and listed by title.

### 4.6 Omitted index shape — "titles only, NO pointer"
**Frozen scoped-render template (M11) — byte-level layout, section markers and the two index line formats are part of THIS CONTRACT.** The band moves ±~200 tok with template drift, so the developer implements the frozen template and nothing else:
```
Matched Project Blueprints (scoped — {retained} of {total} sections retained):
--- {name} ---
{paragraph text — WHOLE, verbatim}
For more detail read: {file_refs}
[omitted index]
✓ {name} (score: {score:.2f}, source: {source}) — {k} sections omitted
- {title}
```
- **Paragraph TITLE** = first sentence, whitespace-collapsed, head-capped at **100 chars + "…"**. Per omitted blueprint: one line — `✓ {name} (score, source) — {k} sections omitted` (`k` = omitted paragraph count; "sections" is the Emperor's word for paragraphs, §4.1). Per omitted paragraph **inside a retained blueprint**: one line — `- {title}`.
- `file_refs`: **KEEP** the `For more detail read:` line for **retained** blueprints — for a tool-less role it is the only navigation aid, and removing it under-injects. **OMIT** it for omitted blueprints. `file_refs` sub-scoping is a follow-up lever (§13).
- The index never names a blueprint **id** and never contains the string `blueprint_get` (dead pointer — §11).

### 4.7 Branch topology + 2×2 switch matrix
**CONTRACT (R1, ratified 2026-11-30): either kill switch OFF ⇒ never LESS content than today for any role.**
**Explicit non-goals of the contract:** no LLM call, no DB access, no schema change, no new dependency, no change to the compact renderer, no change to any tool-bearing role's output.
**Scoper cost budget:** ≤ 2 ms per render, measured by the harness; the block is built once per instance (F6), so the cost amortises over the instance lifetime.
**Offline-safe encoder contract:** encoder warm-up is a background task that is **NOT awaited before `readyz`** (Boot SLO: `boot_epoch → readyz ≤ 120s`); the render path **NEVER fetches inline** — until the encoder is warm it uses the **byte-basis estimate** (over-counts ⇒ keeps more ⇒ fails open) plus a **one-time WARN**.```
if   progressive_enabled() and has_tool                          -> compact         (UNCHANGED)
elif progressive_enabled() and scope_enabled() and not has_tool  -> scoped          (NEW; fail-open returns the existing full renderer)
else                                                              -> full verbatim   (UNCHANGED)
```
| scope | progressive | tool-bearing (3 roles) | tool-less (48 by the gate; 47 scannable) | vs today |
|---|---|---|---|---|
| ON (default) | ON (default) | compact index | **scoped block (NEW)** | **CHANGED — the only behavioural delta of 1a** |
| ON | OFF | full verbatim | full verbatim | identical |
| OFF | ON | compact index | full verbatim | identical |
| OFF | OFF | full verbatim | full verbatim | identical |

`ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` is a **master restore** of the full verbatim block for every role (its documented meaning at `context_messages.py:2326-2327`); `ENSEMBLE_BLUEPRINT_SCOPE_TRIM` is the separate lever for the scoped path and has its own default (ON). **The only behavioural delta 1a introduces is the top row's tool-less column** — in every other cell all 51 receivers render byte-identical to today (rows 2–4) or to today's tool-bearing rendering (row 1, tool-bearing column). R1 ratified this matrix (see §14).

## 5. Guard rails (D4 as testable rules)

| # | Rule | Testable form |
|---|---|---|
| GR1 | Fail-open | any confidence-rule trigger ⇒ output is **byte-identical** to today's full verbatim block (sha256 per role) |
| GR2 | Never under-inject a tool-less role | a role is scoped only when ≥ 1 TRIMMABLE paragraph is retained from the matched set (zero-contribution rule, AC8); no partial paragraph is ever emitted; a matched area blueprint with no paragraph ≥ τ is omitted whole and listed by title |
| GR3 | Tool-bearing roles untouched | explorer/tester/wanderer render byte-identical (sha256) before and after, in both scope states |
| GR4 | Scope OFF ⇒ today | with `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`, all 51 receivers render byte-identical (sha256) to the pre-1a commit |
| GR5 | Own kill switch | `ENSEMBLE_BLUEPRINT_SCOPE_TRIM`, default ON, disable values {`0`,`false`,`no`,`off`}, case/whitespace-insensitive |
| GR6 | No dead pointer | rendered text for tool-less roles contains **0** occurrences of `blueprint_get` and **0** blueprint ids |
| GR7 | Core always present | the core body appears byte-identical in every scoped render |
| GR8 | Ambiguous capability ⇒ no trim | a role with empty/absent `tools.allow` (⇒ all tools at runtime) is never scoped; it renders byte-identical to today |

## 6. Task list (single-ownership per edit)

| # | Task | Owns (edit-level) | Acceptance |
|---|---|---|---|
| T1 | **Harness extension (test-only)** — per-role `tools.allow` loader, real-set fixture loader (**verifies the COMMITTED fixture's sha256**, AC17), corpus loader, both tokenizers, new sibling JSON keys, **output-path/dir option (R2)** | `tests/benchmarks/measure_tokens.py`; `tests/benchmarks/fixtures/task_texts/**`; **verification of the committed fixture's sha256** | AC10, AC11, AC16, AC17 |
| T2 | **Baseline run** → commit `phase1a_baseline_tokens.json` | new file `.agents/shared/planning/token-cost-optimization/phase1a_baseline_tokens.json` | AC10, AC11 |
| T3 | **Production change** — new `daemon/_env_flag.py` (neutral leaf helper), new `daemon/services/_blueprint_scope.py` (scoper), 7th switch + scoped branch in `context_messages.py` (sequential over QW3/QW5), ≤ 6 one-line behaviour-identical env-flag swaps | `daemon/services/_env_flag.py` (new), `daemon/services/_blueprint_scope.py` (new), `daemon/services/context_messages.py` (branch + switch), `daemon/tools/_schema_registry.py`, `daemon/tools/_tail_truncate.py`, `daemon/tools/proc_tools.py`, `daemon/services/skill_identity_dedupe.py` (swaps only) | AC1–AC9, AC14 |
| T3b | **τ calibration (test-only)** — sweep `τ` on the harness corpus → freeze → record (frozen `τ` + scorer id + tuning-set sha256) in the T3b report AND in the committed calibration file | **EXACTLY** `tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json` | AC13 (i) |
| T4 | **Current run** → commit `phase1a_current_tokens.json` | new file `.agents/shared/planning/token-cost-optimization/phase1a_current_tokens.json` | AC10, AC11, AC13 |
| T5 | **Unit tests** — incl. the **import-guard test**: the resolved `daemon.services.context_messages.__file__` starts with the worktree prefix | new `tests/unit/test_blueprint_scope.py` | AC1–AC9, AC11, AC14, AC15 (AC8 = the zero-contribution case) |
| T6 | **Gates** — reviewer + tidier + tester; the reviewer also verifies the import-guard result (worktree prefix) | no production edit | AC12 |

Order is load-bearing: **T2 (baseline) precedes T3 (any production change)**; **T3 precedes T3b** (the τ sweep runs against the shipped scorer). Phase 0 files are "sequential over QW3/QW5" — Phase 1a never re-owns a Phase 0 edit; the ≤ 6 env-flag swaps are behaviour-identical refactors of Phase 0 switch readers, not re-implementations.

## 7. Acceptance criteria (mechanically checkable)

- **AC1** — Scoped render for tool-less roles contains **0** occurrences of `blueprint_get`, **0** blueprint ids, **0** fixture-row ids and **0** UUID-pattern matches (grep over the rendered text of all 48 gate-tool-less roles).
- **AC2** — Explorer, tester and wanderer render **byte-identical** (sha256 of rendered text) before and after the change, in scope ON and scope OFF states.
- **AC3** — With `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`, all **51** receivers render **byte-identical** (sha256 per role) to the pre-1a commit.
- **AC4** — For every corpus task text that trips a confidence rule, the render is **byte-identical** to the full verbatim block.
- **AC5** — The omitted index carries **titles only**: exactly one `✓ {name}` line per omitted blueprint, exactly one `- {title}` line per omitted paragraph of a retained blueprint, every title ≤ 101 chars.
- **AC6** — Whole-paragraph granularity: every retained paragraph is a **verbatim substring** of its source blueprint `content`; every omitted paragraph's text is **absent** (no partial truncation, no front-slice).
- **AC7** — The Core Architecture body appears **byte-identical** in every scoped render.
- **AC8** — Zero-contribution rule: whenever the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs, the render is byte-identical to the full verbatim block (a test constructs this case; mutating the rule turns it RED).
- **AC9** — Env-flag truth table: the new helper and each of the ≤ 6 swapped call sites agree on absent / `1` / `0` / `false` / `no` / `off` / case variants / whitespace variants, and each swapped site is byte-equivalent to its pre-swap behaviour (pinned by the previous implementation's truth table); **the six Phase 0 PUBLIC wrapper names REMAIN importable and behave identically** — `slim_docstrings_enabled`, `bash_compact_enabled`, `proc_logs_bound_enabled`, `blueprint_progressive_enabled`, `metadata_absolute_cap_enabled`, `turn1_skill_dedup_enabled`.
- **AC10** — The harness emits the sibling keys `blueprint_per_role`, `blueprint_real_set_per_role`, `blueprint_fallback_rate` **without** changing the committed JSON shape; the committed `phase0_baseline_tokens.json` (sha256 `faa029a1fe84d0eb6f9cb295c08c5277abc33e808b920a52bb3986be7cabe748`) and `phase0_current_tokens.json` (sha256 `54ca0c071750cc64857bf29eca53b222872aea8b360fa5f97c2675645c9abbec`) are **unmodified** (sha256 unchanged); the synthetic single-blueprint fixture (4,464 tok cl100k_base) is **byte-pinned**: harness `tests/benchmarks/measure_tokens.py` sha256 at `10f4a0261` = `a6814a58fbfd9a00157b75f24bee0ebacc064461d40a23b053654385e2543e68`; synthetic full-verbatim render sha256 = `6879cd192a8e7bd583ae001af062eab5c90b9ea9e52f7a7e13139a996cb54353` (25,161 chars).
- **AC11** — Every 1a snapshot figure carries **both** encodings (`cl100k_base` and `o200k_base`) with its basis line, plus the resolved `context_messages.__file__` path proving the worktree tree was measured; the **import guard** asserts the resolved `daemon.services.context_messages.__file__` starts with the **worktree** prefix (without the `sys.path` insert it resolves to the stale `/home/nea/ensemble-src/...` tree).
- **AC12** — Gates green: new lever verified in **both** states; Phase 0 levers re-verified in both states after the swaps; Tier-1 dual-side **NET-NEW = ∅**; golden suite unchanged; FC9 unchanged.
- **AC13** — **RATIFIED (leader, 2026-11-30)** Headline band: for the 11 headline tool-less roles, the scoped render is **≥ 50 % smaller** than 6,905 tok o200k_base (≤ 3,452 tok o200k_base) at **fallback rate ≤ 20 %**; the worst case is the full block by construction. **(i) PRECEDENCE:** the never-under-inject guard rails (§5) and the §4.5 fallback rules OUTRANK the band; τ is tuned on the harness corpus and then FROZEN, with the tuning set and the frozen value recorded in the **T3b report + `tests/benchmarks/fixtures/blueprints/scope-trim-calibration.json`**. **(ii) EVALUATION (LEADER RULING, M4):** the band is a **MEAN** over the committed REAL task-text corpus, with an **absolute ceiling ≤ 3,452 tok o200k_base**; the band denominator is **6,905 tok o200k_base** (the committed REAL fixture IS the live 5-set). Report **median + worst case** (worst = full block by construction) — not only the 11-role table; at `τ=0.40` only **55.9 %** of entries are individually ≤ 3,452, so **the band is a MEAN, not a per-entry guarantee**. The matched set is query-gated, not agent-gated, so the 11 tool-less rows are role-invariant by construction; the corpus is measured against the committed REAL fixture (B1 provenance). **(iii) ESCALATION:** if the band cannot be met without weakening a guard rail, the developer reports the achieved numbers and the leader decides — never weaken a rule to hit the band.
- **AC14** — No behaviour change for tool-bearing roles and no change to the compact renderer's text; the scoped branch is reachable only for tool-less roles.
- **AC15** — progressive OFF × scope ON renders all 51 receivers byte-identical to the pre-1a commit (the other cells are covered by AC2 and AC3 — cited, not restated) — **evidence**: a `--blueprint-legs-progressive 0` snapshot (a **NEW file**, never overwriting the committed `phase0_*.json` receipts) proving it.
- **AC16** — a normal `--baseline`/`--current` run leaves every committed receipt byte-identical (sha256); 1a snapshots land under new filenames; the phase0 write path is reachable only by explicit request
- **AC17** — the committed real-set fixture's sha256 == `<PENDING_REPIN: real-matched-set.json sha256 (post-scrub, uuid/host_port placeholders applied)>` (34,248 B, row_count 5, export_time 2026-11-30T02:59:58Z, scrub outcome "1 hit (header digest, exempt); 0 on content") — verified by the harness, not by prose

## 8. Measurement protocol (harness-first)

Extends the Phase 0 harness along the verification report's 5 points (VR `:388-396` — per-role `tools.allow` source; loop `measure_blueprint_block()` over roles; carry the per-role map through `measure_context_blocks()`; surface it in `measure_all()`; print one line per role plus the per-role delta).
**(a) Per-role `tools.allow` loader** — reads `agents/<role>/meta.json` → `tools.allow`, including bracket-named dirs (`developer[v2]`, `planner[v2]`, …). Drift assumption disclosed: the `*[v2]` dirs may diverge from their base role's allow list; the loader reads each directory literally, so base-vs-versioned drift stays visible as a measurement difference (§12).
**(b) REAL 5-blueprint fixture (B1)** — `tests/benchmarks/fixtures/blueprints/real-matched-set.json` is **COMMITTED (this commit)**, sha256 `<PENDING_REPIN: real-matched-set.json sha256 (post-scrub)>` (34,248 B, row_count 5, content total 22,685 ch, export_time 2026-11-30T02:59:58Z). Its `_provenance` header carries source_table, `source_ref` ("wanderer-tc-p1a/bp_rows.json"), `source_note` (ephemeral scratch — the committed fixture is the DURABLE artifact), source_sha256, export_time, row_count, the selection + scores **1.00 / 0.52 / 0.49 / 0.48 / 0.48** (Core Architecture (core, 4067 ch, 24 refs) · Designer Agent & OD Plugin Integration (area, 6442, 34) · Pause/Resume Report Delivery (area, 3445, 12) · Frontend Architecture (area, 3341, 17) · Self-Upgrade Pipeline (Shell Substrate) (area, 5390, 35)) and the scrub outcome **"1 hit (header digest, exempt); 0 on content"** (`scrub.content_hits = 0`, `scrub.header_digest_hits_exempt = 1`). The fixture is **NOT produced by a DB export**: it is the **5 matched rows extracted from the wanderer's read-only verification export** (56-row list, sha256 `3185fcf5de38d6528c80753f97d75ae1203c67b700a224ef320dbcc41272ceda`, 298,643 B; row keys id/slug/name/kind/version/is_active/status/content/file_refs/tags). **NEVER commit the full 56-row export.** **T1 VERIFIES the committed fixture's sha256** (AC17); regeneration stays an **OPTIONAL operator-run, NEVER a gate**; **no production DB contact anywhere in 1a** (no PG credential, no `/proc/<pid>/environ` read). The synthetic single-blueprint fixture (4,464 tok cl100k_base) remains the deterministic regression fixture and is **byte-pinned** (M7).
**Mandatory pre-commit scrub (M3) — VALUE-SHAPED patterns only; prose words like "token"/"secret" are NEVER a match criterion:** IPv4 `\b(?:\d{1,3}\.){3}\d{1,3}\b` · cred-URL `scheme://user:pass@` · AWS key shapes `AKIA`/`ASIA`+16 · PEM block · long hex ≥ 32 · long base64 TOKEN ≥ 32 (non-path, mixed-case+digit — a path token must NOT trip it) · secret assignment (keyword + `[:=]` + ≥ 8-char value) · **`uuid`** (project UUID) · **`host_port`** (host:port, e.g. localhost:8079, 4199, 8099). **Scope:** the **content + file_refs + tags of the 5 selected rows ONLY**; `_provenance` digests are **EXEMPT** (a header sha256 is a digest, not a secret). **Measured outcome (post-scrub): 5 rows → "1 hit (header digest, exempt); 0 on content"; corpus → 0 after scrub** (developer replaced the live UUID/ports with `<project-uuid>`/`<port>` placeholders and re-scrubbed). Any content hit ⇒ scrub or **STOP and report**.
**(c) REAL task-text corpus** — `tests/benchmarks/fixtures/task_texts/*.txt` (the directory now **exists on disk** — 28 entries + `manifest.json` landed with T1; the plan's earlier "does not exist yet" was stale): the corpus is **scrubbed of identifiers/ports** (`<project-uuid>`, `<port>`) while **retaining internal project vocabulary** (which IS the measurement signal) — **REAL task texts, never synthetic** — commission/dispatch-style texts drawn from on-disk planning objectives, approver trackers, tester RESULTS headers, or this commission itself; **committed as a fixture with per-entry provenance (source path)**; **N >= 20**; de-identified, no secrets ⇒ **fallback rate = corpus texts where any §4.5 rule fires ÷ N; worst case = max scoped-render tokens over the corpus (= the full block whenever a rule fires)**.
**(d) Both tokenizers** — every figure carries `cl100k_base` **and** `o200k_base` with its basis line; every snapshot stamps the resolved `context_messages.__file__` (tree-resolution guard, F13).
**(e) New sibling JSON keys + IMMUTABLE receipts (R2)** — `blueprint_per_role`, `blueprint_real_set_per_role`, `blueprint_fallback_rate`; the committed shape is not broken. **`phase0_*.json` are IMMUTABLE gate receipts (sha256-pinned, AC10)** — the "fix" for the misleading best-case booking is (i) the plan-overview annotation and (ii) the NEW per-role snapshot filenames (`phase1a_*.json`) carrying basis lines (AC11), never a rewrite of a committed receipt. **NEW REQUIREMENT (R2):** the harness must NOT silently overwrite committed receipts on a normal run — today both modes hardcode writes into the repo (`tests/benchmarks/measure_tokens.py:63-65 / :324 / :395 / :400 / :407`), so T1 adds an **output-path/dir option** (or routes 1a snapshots to new filenames); the phase0 write path stays reachable **only when explicitly requested**. Developer judges the shape; reviewer verifies (AC16). **AC15 evidence:** a `--blueprint-legs-progressive 0` run produces a **NEW snapshot file** (never overwriting the committed `phase0_*.json` receipts) proving progressive OFF × scope ON renders all 51 receivers byte-identical to the pre-1a commit.
**(f) 7th switch** — added to the forced tuple in `main()` so `--baseline` / `--current` toggle it alongside the Phase 0 six; the AC15 snapshot is produced with `--blueprint-legs-progressive 0` as a separate new file. **(g) Run from INSIDE the worktree** with the project venv: `cd /home/nea/ensemble-src-wt-tc-p1a && /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/measure_tokens.py --baseline` — the venv editable install points at the stale main checkout. **Correction (M10):** `_REPO_ROOT` derives from the **SCRIPT's own `__file__`** (`tests/benchmarks/measure_tokens.py:40`), **NOT from CWD**; the trap is invoking the **MAIN checkout's copy of the harness**, which measures the stale tree — the `sys.path` insert (`:41-42`) then puts the worktree ahead of the venv's editable `.pth`. With the R2 output-path option (AC16), a normal run never overwrites a committed receipt; ad-hoc read-only runs still use a `/tmp` copy of the tree.
**(h) Coverage** — measure **all 51 receivers** (cheap); headline the 11 tool-less roles (leader, developer, developer[v2], reviewer, planner, architect, tidier, approver, giter, devops, doc-writer) and the 3 compact roles (explorer, tester, wanderer — must be unchanged).
**(i) Report** — per-role before/after, fallback rate, worst case; target band per AC13. The band is a **MEAN** over the committed REAL task-text corpus with an **absolute ceiling ≤ 3,452 tok o200k_base** (tied to the live 6,905); the band denominator is **6,905 tok o200k_base** (the committed REAL fixture IS the live 5-set); report **median + worst case** (worst = full block by construction); at `τ=0.40` only 55.9 % of entries are individually ≤ 3,452 — the band is a MEAN, not a per-entry guarantee; the matched set is **query-gated, not agent-gated**, so the 11 tool-less rows are **role-invariant by construction** (AC13 (ii)).

## 9. Kill switch + env-flag helper policy

- **7th switch:** `ENSEMBLE_BLUEPRINT_SCOPE_TRIM`, **default ON**, disable values {`0`, `false`, `no`, `off`}, case/whitespace-insensitive; own env var and default — the scoped branch additionally requires `ENSEMBLE_BLUEPRINT_PROGRESSIVE=ON` (master restore — §4.7). - **Shared leaf helper:** new `daemon/_env_flag.py` — pure `os` import, **no dependencies**, importable from `daemon/tools/` and `daemon/services/` without cycles (a neutral leaf module; it imports nothing from the daemon). **Policy-as-data contract:** `env_flag_enabled(var, *, disable_values, warn_unknown)` with the DEFAULT preserving the six Phase 0 sites byte-for-byte (`unknown ⇒ ON`, `disable_values=frozenset({"0","false","no","off"})`); the extended-spelling family (≥ 5 supersets, e.g. `daemon/services/job_recovery_service.py:344` alongside `blueprint_lease_reaper.py:143`, `decision/kill.py:111`, `daemon/tools/prompt_assent.py:335`, `daemon/tools/prompt_reload.py:91`, `daemon/config.py:4096`) is NOT migrated in 1a (pinned untouched) but must be migratable later without a breaking change — recorded as a follow-up (§13). **Policy-as-data contract:** `env_flag_enabled(var, *, disable_values, warn_unknown)` with the DEFAULT preserving the six Phase 0 sites byte-for-byte (`unknown ⇒ ON`, `disable_values=frozenset({"0","false","no","off"})`); the extended-spelling family (≥ 5 supersets, e.g. `daemon/services/job_recovery_service.py:344` alongside `blueprint_lease_reaper.py:143`, `decision/kill.py:111`, `daemon/tools/prompt_assent.py:335`, `daemon/tools/prompt_reload.py:91`, `daemon/config.py:4096`) is NOT migrated in 1a (pinned untouched) but must be migratable later without a breaking change — recorded as a follow-up (§13). **Helper contract (M8):** `env_flag_enabled(var: str) -> bool` — default ON; disable set = frozenset({"0","false","no","off"}); case/whitespace-insensitive. **Policy-as-data contract:** `env_flag_enabled(var, *, disable_values, warn_unknown)` with the DEFAULT preserving the six Phase 0 sites byte-for-byte (`unknown ⇒ ON`, `disable_values=frozenset({"0","false","no","off"})`); the extended-spelling family (≥ 5 supersets, e.g. `daemon/services/job_recovery_service.py:344` alongside `blueprint_lease_reaper.py:143`, `decision/kill.py:111`, `daemon/tools/prompt_assent.py:335`, `daemon/tools/prompt_reload.py:91`, `daemon/config.py:4096`) is NOT migrated in 1a (pinned untouched) but must be migratable later without a breaking change — recorded as a follow-up (§13).
- **The six Phase 0 PUBLIC wrapper names MUST REMAIN** as thin wrappers (the Phase 0 tests import them by name): `slim_docstrings_enabled` (`daemon/tools/_schema_registry.py:107`), `bash_compact_enabled` (`daemon/tools/_tail_truncate.py:70`), `proc_logs_bound_enabled` (`daemon/tools/proc_tools.py:194`), `blueprint_progressive_enabled` (`daemon/services/context_messages.py:144`), `metadata_absolute_cap_enabled` (`daemon/services/context_messages.py:159`), `turn1_skill_dedup_enabled` (`daemon/services/skill_identity_dedupe.py:362`, exported `:60`). **VERIFIED census:** **19 constants / 20 readers = 6 Phase 0 + 13 pre-existing** (the 13th pre-existing is `daemon/services/bash_spawn_reaper.py:126`, readers `:169`/`:183`); the **supersets (≥ 5)** — `daemon/services/blueprint_lease_reaper.py:143`, `daemon/services/decision/kill.py:111`, `daemon/tools/prompt_assent.py:335` (`_OFF_SPELLINGS`), `daemon/tools/prompt_reload.py:91`, `config.py:4096` — are **not same-shape** and stay untouched.
- **Migration of the Phase 0 copies:** the six Phase 0 switch readers may be migrated **only** as one-line, behaviour-identical swaps. Each keeps its **own** env-var constant; the truth table (absent / `1` / `0` / `false` / `no` / `off` / case / whitespace) must be **identical** to today, pinned by a test (AC9). The **13 pre-existing** copies are **OUT of scope** (§13).
- **Size guard + fallback:** the intended shape is ≈ 1 leaf module + ≤ 6 one-line swaps. **If that cannot hold, the plan says so and leaves the decision to the leader** — fallback = inline 7th copy (a 7th duplicate), helper deferred. The plan does not silently grow the helper.

## 10. Gates

- **Reviewer + tidier + tester** sign-off (T6).
- **AC12 (gate):** Gates green: new lever verified in **both** states; Phase 0 levers re-verified in both states after the swaps; Tier-1 dual-side **NET-NEW = ∅**; golden suite unchanged; FC9 unchanged.
- **Tier-1 dual-side NET-NEW = ∅** — reusable definition: `.agents/tester/RESULTS/2026-11-29-token-cost-phase0-verification.md:7` (Tier-1 scoped dual-side FAILED-digest leg), `:25` (NET-NEW = ∅), `:39` (540-node comparable set), `:116` (FC9 rule: `growth_tokens ≤ max(10,000, 0.25·baseline)` ∧ `growth_pct ≤ 0.25`, same serialization form on both legs).
- **Golden suite unchanged** (`tests/unit/test_tool_selection_golden.py`) and **FC9 unchanged**; plan/gate definitions reused from `plan-overview.md` §7 (Test Strategy) and §8 (Rollout Gates).
- **Tier selection:** 1a touches **no Tier-2 core seam** (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py`) ⇒ **Tier 1** again, unless the tester rules otherwise.
- **PACKS.md registration:** `token_cost_phase1a_blueprint_scope_unit_test` (26 nodes) — owned by the **TESTER** (planner/developer do NOT edit `PACKS.md`).

## 11. Traps to carry

1. **Dead pointer** — never emit `blueprint_get` to a tool-less role; a test greps the rendered text (AC1, GR6).
2. **Front-slice** — bodies are kept WHOLE or omitted WHOLE at paragraph granularity; only titles are head-capped (as labels). **Progressive disclosure MUST gate on recipient tool access** — the `_agent_has_blueprint_get` gate is the load-bearing seam, not an optimisation.
3. **Static-pin staleness** — tests are **pattern-based, not line-pinned** (a merged tip moves line numbers).
4. **Plan-body-vs-ledger agreement** — predicate strings must be **character-for-character identical** between the task exit criteria, the ACs and the gate lines; a marker-grep cannot detect a mismatch.
5. **A `#` comment inside a backslash-continued command SPLITS it** — a bare `env` then prints the whole environment (live keys into transcripts). Every command written into this plan avoids that shape; **`env -u POSTGRES_*` is a silent no-op** — scrub env vars one by one, never trust that idiom as a fence.
6. **Test scripts must never resolve HOME-derived live paths** — fence with `mktemp` FAKE_HOME + escape guard.
7. **File tools resolve relative paths against the STALE main checkout** — use absolute worktree paths for every file operation.
8. **Harness tree trap (corrected, M10)** — `_REPO_ROOT` derives from the **SCRIPT's own `__file__`** (`tests/benchmarks/measure_tokens.py:40`), **NOT from CWD**: the trap is invoking the **MAIN checkout's copy of the harness**, which measures the stale tree; the `sys.path` insert (`:41-42`) then puts the worktree ahead of the venv's editable `.pth`. Run the worktree's copy; ad-hoc read-only runs still use a `/tmp` copy.

## 12. Pre-existing defects → follow-ups (NOT fixed in 1a)

| # | Defect | Why not in 1a |
|---|---|---|
| S1 | `watcher` has `tools.allow: []` ⇒ the gate says "no `blueprint_get`" while the runtime grants every tool ⇒ it is charged the full block | the gate itself is not fixed in 1a (owner-gated), but §4.5 rule 7 makes the SCOPED path refuse to trim a role whose capability is ambiguous ⇒ `watcher` stays on the full block and cannot be under-injected. The gate's wrong answer remains a follow-up |
| S2 | `_agent_has_blueprint_get` ignores `deny` and list-shaped tools (tidier `:2298`) | gate rewrite is out of 1a's edit scope |
| S3 | Base-vs-versioned `tools.allow` drift for `*[v2]` agents | visible as a measurement difference (§8a); fix needs an owner ruling |
| S4 | Harness `--baseline` writes into the repo | addressed by R2 in T1 — output-path option (AC16); the committed receipts are never overwritten by a normal run. (`tests/benchmarks/__init__.py` IS tracked — added in Phase 0 commit `d9172c718` — so the earlier "lacks `__init__.py`" claim is struck.) |
| S5 | `daemon/services/context_messages.py` is 3,070 lines (tidier flagged > 3,000) | 1a mitigates by putting the scoper in a new module; the split itself is a separate task |

## 13. Out of scope + follow-ups

**Out of scope for 1a:** Two-Tier tool registry; provider prompt caching; history compaction; token-count memoization; **widening `blueprint` allow-lists (D1 — trade-offs: a wider allow-list makes the compact index reachable for more roles, but adds per-request schema cost and breaks the golden-suite tool surface, and it does not help the roles that must stay tool-less)**; T6 audience tagging / threshold change (Phase 1 T6); the Phase 1b output compactor; `file_refs` sub-scoping; scoped **plus pointer** for tool-bearing roles.

**Follow-ups raised by 1a:** `file_refs` sub-scoping (drop the 24/34/35-path lists to the relevant subset for retained blueprints); paragraph-level metadata authoring (so scoping stops guessing from prose); base-vs-versioned `tools.allow` drift (S3); `watcher` gate semantics (S1); **migrating the extended-spelling env-flag family** (`>= 5` supersets) onto the policy-as-data helper without a breaking change.

## 14. Leader rulings (2026-11-30) — no open questions

- **R1 — ACCEPTED:** master restore — `ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` returns every role to the full verbatim block (§4.7 CONTRACT; AC15).
- **R2 — ACCEPTED:** immutable receipts — `phase0_*.json` stay sha256-pinned (AC10); the fix is the plan-overview annotation + new `phase1a_*.json` snapshots with basis lines (AC11); no silent overwrite of a committed receipt on a normal run (AC16).
- **R3 — RATIFIED:** the AC13 band plus its precedence, evaluation and escalation clauses; guard rails and §4.5 fallbacks outrank the band; τ tuned then FROZEN.
- **R4 — ACCEPTED:** the corpus is REAL task text with per-entry provenance, **N >= 20** (§8c).
- **R5 — ACCEPTED:** arch `:22` annotated with the measured figures (architecture-recommendation.md only); **investigation.md untouched** (dated evidence).

**Plan-review round (2026-11-30) — leader rulings:**
- **Band statistic = MEAN** (M4) — the AC13 band is a mean over the real corpus with an absolute ceiling ≤ 3,452 tok o200k_base; per-entry coverage at `τ=0.40` is 55.9 %.
- **Six Phase 0 PUBLIC wrapper names PRESERVED** (M8) — `slim_docstrings_enabled`, `bash_compact_enabled`, `proc_logs_bound_enabled`, `blueprint_progressive_enabled`, `metadata_absolute_cap_enabled`, `turn1_skill_dedup_enabled`.
- **arch `:22` + approach-comparison annotations** (M9) — measured figures annotated in place; `approach-comparison.md` `:4` status updated; nothing else in those files changed.

**Re-pin note (A10):** the committed fixture's sha256 and the frozen `τ` + envelope figures are **`<PENDING_REPIN>`** until the post-scrub + `trigger_queries` re-derivation lands; the pre-scrub values are labelled superseded, not current.

**Reviewer PASS receipts (A9):** all 8 fail-open rules reachable + rule 8 proven to fire (12,004-tok paragraph ⇒ render sha == full sha); 1,428 renders (51 receivers × 28 corpus; covering all 48 tool-less roles) ⇒ 0 `blueprint_get`, 0 UUIDs, 0 row ids across 11 surfaces; AC2 / AC3 / AC14 byte-identical 28/28 vs the pre-1a blob; env-flag truth table identical (18 values), 6 public wrapper names importable, 13 same-shape + ≥5 supersets untouched.
