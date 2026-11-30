# Phase 1a — Blueprint scope-trimming for roles WITHOUT `blueprint_get`

## 0. Header

- **Date:** 2026-11-30 · **Author:** plan-creation worker (commissioned via planner[v2]) · **Status:** amendment RATIFIED (leader, 2026-11-30, R1–R5) — ready for implementation dispatch
- **Worktree:** `/home/nea/ensemble-src-wt-tc-p1a` · **Branch:** `feature/token-cost-p1a-blueprint-scope` · **Base:** `10f4a0261ae36d4c45f89af8c7006846d11a0e49` (= `origin/latest`)
- **Supersedes:** nothing. **Sequential over** the Phase 0 QW3/QW5 edits to `daemon/services/context_messages.py` — Phase 1a never re-owns a Phase 0 edit.
- **Companion (authoritative for the initiative):** `plan-overview.md` (same directory). This file is the **single authoritative copy for Phase 1a**; siblings cite it and never restate it.
- **Binding evidence:** `/tmp/wanderer-tc-p1a/VERIFICATION-REPORT.md` §1–§9 (Wanderer, read-only, tree `@10f4a0261`). §10 is Phase 1b, out of scope here.

## 1. Goal

**Emperor's design goal.** Roles that do NOT hold `blueprint_get` receive only the blueprint sections relevant to their task — scoped from the task text plus target paths/modules inferred from that text, matched against blueprint section metadata — plus a compact index of what was omitted.
**Leader decisions (binding).**
- **D1 — scope of 1a.** 1a owns **(b)** scope-trimming for tool-less roles and **(c)** the per-role harness extension. **(a)** widening `blueprint` allow-lists is OUT of scope → follow-up with trade-offs (§13).
- **D2 — acceptance baseline.** The LIVE real set (5 blueprints) is the headline: full block **6,905 tok o200k_base / 6,864 tok cl100k_base**. The synthetic single-blueprint fixture (**4,464 tok cl100k_base** — the harness basis; its `o200k_base` figure is to be derived by the 1a harness, AC11) stays as the deterministic regression fixture. The misleading best-case booking is corrected by ANNOTATION, never by mutating the committed Phase 0 receipts (§8e, §14 Q2).
- **D3 — amend the ratified plan.** Retroactively authorise the existing `_agent_has_blueprint_get` gate; add Phase 1a; correct the baselines; record the compact index as **512 tok o200k_base / 519 tok cl100k_base** against the plan's "≤900 per agent" criterion (the QW3 success-criterion bullet in `plan-overview.md` §2 Quick Win 3 — cited by heading, not by line, so the pin cannot redden).
- **D4 — guard rails.** Low scoping confidence ⇒ today's full block (fail-open; never under-inject). The 3 compact-index roles stay byte-identical. Own kill switch, default ON; switch OFF ⇒ byte-identical to today. Omitted index = titles only, NO pointer.

**Tokenizer rule.** Every token figure in this plan names its basis and is given in **both** `cl100k_base` (Phase 0 harness basis) and `o200k_base`. Where the verification report measured only `o200k_base`, the `cl100k_base` figure is marked **to be derived by the 1a harness** (AC11) — it is never estimated here.

## 2. Verified facts

Receipts copied from the verification report; not re-derived here.

| # | Fact | Value | Receipt |
|---|---|---|---|
| F1 | Live full-verbatim block, real 5-blueprint set | 27,488 chars / **6,905 tok o200k_base** / **6,864 tok cl100k_base** | VR §5 `:158-162` |
| F2 | Compact index, same set (3 tool-bearing roles) | 1,671 chars / **512 tok o200k_base** / **519 tok cl100k_base** | VR §5 `:161` |
| F3 | Block decomposition | body 22,685 chars / 5,787 tok (o200k_base); `file_refs` 4,267 chars / 983 tok (o200k_base); structural overhead 536 chars / **135 tok** (o200k_base) | VR §5 `:154`, `:167` + arithmetic below |
| F4 | Granularity | **48 paragraphs** across the 5, mean **121 tok/paragraph** (o200k_base), min 33, max 423 | VR §5 `:166` |
| F5 | Population | 55 `agents/*/meta.json`; `blueprinter` + `kb-writer` opt out ⇒ **53 receivers**; of those **3 tool-bearing** (explorer, tester, wanderer) and **50 tool-less** by the gate. One of the 50 (`watcher`) is **capability-ambiguous** (§4.5 rule 7) ⇒ **49 roles are scannable in practice** | VR §2 `:53-56` |
| F6 | QW3 is NOT live | running release `v0.31.68` (`07a6fa8a`) predates Phase 0 (`10f4a0261`) by 12h17m ⇒ **today EVERY role pays the full block** | VR §4 `:117-129` |
| F7 | Gate + decision branch | `_agent_has_blueprint_get` `daemon/services/context_messages.py:2299-2318`; branch `:2333` | VR §3 `:79-80` |
| F8 | Seam inputs | `user_query` only; **no path list, no context dict** at the seam (`context_messages.py:2374-2386`, `:2882-2889`) | VR §3 `:95-107` |
| F9 | Storage granularity | **No section metadata exists** — core has 0 headings, only 2 of 55 have any ⇒ "sections" = paragraphs | VR §6 `:205-211` |
| F10 | `file_refs` signal | near-disjoint across the 5 (Core 3, Designer 2, Pause-Resume 2, Frontend 0, Self-Upgrade 0) | VR §5 `:168` |
| F11 | Env-flag copies | **18 total = 6 new (Phase 0) + 12 pre-existing**; **no shared helper exists** | VR §7 `:232-266`, `:255` |
| F12 | Harness limitation | `ROLES` is schema-only; the blueprint leg is single-shot with a hardcoded tool-bearing meta ⇒ the committed 79-token figure is the **BEST CASE** | VR §9 `:355-386` |
| F13 | Harness tree trap | the project venv's editable install points at the **stale** main checkout; `_REPO_ROOT` wins only when run from **inside** the worktree | VR §9 `:400-401` |

**Re-derived arithmetic (o200k_base):** body 5,787 + `file_refs` 983 = 6,770; 6,905 − 6,770 = **135 tok structural overhead**; 5,786 ÷ 48 = **120.5 ≈ 121 tok/paragraph**. Char-level (encoding-independent): 22,685 + 4,267 + 536 = 27,488.

## 3. Falsification table

| # | Claim | Verdict | Receipt |
|---|---|---|---|
| c1 | After QW3 only explorer/tester/wanderer get the compact index; tool-less roles still get the full verbatim block | **CONFIRMED** (code-level) **+ 2 corrections**: the tool-bearing set is exactly **3** (`blueprinter` carries the category but sets `blueprint_inactive=true` ⇒ receives nothing); and **QW3 is NOT live** ⇒ today nobody gets the compact index | VR `:16` |
| c2 | The full block costs ~4.4k tokens per instance | **REFUTED as stated** — right magnitude, wrong number/basis/unit: **6,905 o200k_base / 6,864 cl100k_base**; 4,464 is the harness's **synthetic single-blueprint** fixture; "per instance" is wrong — the block is built once but **PERSISTENT** ⇒ re-paid every turn | VR `:17`, `:160-162`, `:184-187` |
| c3 | The reason tool-less roles still get the full block is that the alternative was a pointer they cannot follow | **CONFIRMED** — verbatim in code | VR `:18` |
| c4 | The plan's P3 assumed on-demand pull for every agent | **CONFIRMED** — the shipped gate is a code-level addition the plan never authorised (plan↔code divergence) | VR `:19`, `:301-309` |
| c5 | "Phase 0 follow-up #3 = extract a shared env-flag helper" | **REFUTED — no such item exists** in the plan set or the Phase 0 verification report. The real anchor is the tidier Low (`6× duplicated env-flag polarity rule`, `.agents/tidier/notes.md:8`). The copy count is **18 = 6 new + 12 pre-existing** | VR `:257-266` |
| c6 | arch §4.1's "≤450 tokens" budget | **REFUTED** — measured **512 tok o200k_base / 519 tok cl100k_base** for the compact index (real 5-set) | VR §5 `:161` |
| c7 | The Emperor's "blueprint section metadata" exists to scope against | **REFUTED as a premise** — no section metadata exists; the granularity is **paragraph + file_refs** | VR §6 `:205-211` |
| c8 | "50 tool-less roles are scannable" | **CORRECTED to 49** — `watcher` is capability-ambiguous (empty `tools.allow` ⇒ all tools at runtime) and is never scoped | VR §2 `:63` |

## 4. Design contract (WHAT — not HOW)

### 4.1 Scoping UNIT
- A blueprint **paragraph** = `content` split on blank lines. The Emperor's word "sections" maps to **paragraphs**: there is no section metadata (F9). Per-blueprint metadata available at the seam: `name`, `kind`, `score`, `tags`, `trigger_queries`, `file_refs` — the authored `file_refs` path list is the second scoping axis (F10).
- Retention granularity is **whole-paragraph**: a paragraph is kept WHOLE or omitted WHOLE. Never partially truncated (anti front-slice).

### 4.2 Relevance INPUTS
- `user_query` only — the first user message; the block is rebuilt once per instance (F6, F8). **Path tokens are inferred from the task text** (regex for file paths and directory tokens), since no path list reaches the seam (F8). Matching surfaces: `file_refs` (basename or path-prefix), paragraph text, `trigger_queries`.

### 4.3 Mechanism (proposal only — implementation is the developer's)
Per-paragraph lexical overlap score (BM25-style or normalised term overlap; may reuse the matcher's normalisation) **plus** a blueprint-level boost when any task-text path token hits one of that blueprint's `file_refs` (near-disjoint ⇒ strong scope signal, F10). Threshold `τ` is a **measured, not asserted**, constant: start from `τ ≈ 0.12` (below the blueprint-level 0.30 because paragraph text is far shorter) and let the harness (§8) tune it to the AC13 band — **tuned on the harness corpus, then FROZEN; the tuning set and the frozen value are recorded in the plan/report** (AC13 (i)). A LOW `τ` errs toward inclusion; failing to retain falls back to the full block, so the error direction is never under-injection.

### 4.4 Core Architecture — ALWAYS ON, never trimmed
Core is 4,067 chars / **911 tok o200k_base** (cl100k_base to be derived by the harness, AC11). It stays whole in every scoped render. Justification against never-under-inject: Core is the cross-cutting map (agents, prompt artifacts, migrations-per-table, pause-first, repositories) whose invariants are **not task-local** — a task about the frontend still needs the write-refusal and migration rules. Trimming Core risks under-injection for **every** role, so it is excluded from the trimmable set by contract, not by heuristic.

### 4.5 Confidence rule ⇒ FULL block (fail-open)
The scoped render is abandoned and today's **full verbatim** block is returned when ANY of these holds:
1. the task text is below the floor (**< 6 tokens or < 40 chars**);
2. **zero** paragraphs score ≥ `τ` across the trimmable blueprints (the scorer-side trigger — the render-side backstop for the same zero-contribution predicate is rule 6 / AC8);
3. the scoped block would be **≥ the full block in characters** (scoping bought nothing);
4. **any exception** is raised inside the scoper (fail-open, never a partial render);
5. the scope kill switch is OFF;
6. **zero contribution** — the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs ⇒ the scoped render is **byte-identical to the full verbatim block** (AC8) — the matcher admitted a blueprint the scoper then dropped, so scorer and matcher disagree entirely ⇒ full block.
7. the role's capability is **ambiguous**: `tools.allow` is empty or absent (⇒ the runtime grants **every** tool, `daemon/registry.py:124`, `daemon/tools/instance.py:487`), so the role may in fact hold `blueprint_get` while the gate says it does not. The scoped path refuses to trim such a role ⇒ it stays on the full block. This is the `watcher` case (§12 S1): its gate answer is wrong, and the fail-open direction is the safe one.

A **trimmable** blueprint whose best paragraph scores < `τ` is **omitted whole** (title only in the index). Core is never omitted. Rule 7 removes `watcher` from the scannable set ⇒ **49 of the 50 gate-tool-less roles are scannable** (F5).

**Zero-contribution predicate (rules 2 and 6, GR2, AC8).** Rules 2 and 6 are the two sides of ONE predicate: rule 2 fires on the scorer (nothing cleared `τ`), rule 6 on the render (nothing survived into the render even though the matcher admitted an area blueprint). Both are the same fail-open outcome. The acceptance form is fixed by **AC8** — "the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs" — and **GR2** is the matching rule: a role is scoped only when ≥ 1 TRIMMABLE paragraph is retained from the matched set; a matched area blueprint with no paragraph ≥ `τ` is omitted whole and listed by title.

### 4.6 Omitted index shape — "titles only, NO pointer"
- **Paragraph TITLE** = first sentence, whitespace-collapsed, head-capped at **100 chars + "…"**. Per omitted blueprint: one line — `✓ {name} (score, source) — {k} sections omitted` (`k` = omitted paragraph count; "sections" is the Emperor's word for paragraphs, §4.1). Per omitted paragraph **inside a retained blueprint**: one line — `- {title}`.
- `file_refs`: **KEEP** the `For more detail read:` line for **retained** blueprints — for a tool-less role it is the only navigation aid, and removing it under-injects. **OMIT** it for omitted blueprints. `file_refs` sub-scoping is a follow-up lever (§13).
- The index never names a blueprint **id** and never contains the string `blueprint_get` (dead pointer — §11).

### 4.7 Branch topology + 2×2 switch matrix
**CONTRACT (R1, ratified 2026-11-30): either kill switch OFF ⇒ never LESS content than today for any role.**
**Explicit non-goals of the contract:** no LLM call, no DB access, no schema change, no new dependency, no change to the compact renderer, no change to any tool-bearing role's output.
```
if   progressive_enabled() and has_tool                          -> compact         (UNCHANGED)
elif progressive_enabled() and scope_enabled() and not has_tool  -> scoped          (NEW; fail-open returns the existing full renderer)
else                                                              -> full verbatim   (UNCHANGED)
```
| scope | progressive | tool-bearing (3 roles) | tool-less (50 by the gate; 49 scannable) | vs today |
|---|---|---|---|---|
| ON (default) | ON (default) | compact index | **scoped block (NEW)** | **CHANGED — the only behavioural delta of 1a** |
| ON | OFF | full verbatim | full verbatim | identical |
| OFF | ON | compact index | full verbatim | identical |
| OFF | OFF | full verbatim | full verbatim | identical |

`ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` is a **master restore** of the full verbatim block for every role (its documented meaning at `context_messages.py:2326-2327`); `ENSEMBLE_BLUEPRINT_SCOPE_TRIM` is the separate lever for the scoped path and has its own default (ON). **The only behavioural delta 1a introduces is the top row's tool-less column** — in every other cell all 53 receivers render byte-identical to today (rows 2–4) or to today's tool-bearing rendering (row 1, tool-bearing column). R1 ratified this matrix (see §14).

## 5. Guard rails (D4 as testable rules)

| # | Rule | Testable form |
|---|---|---|
| GR1 | Fail-open | any confidence-rule trigger ⇒ output is **byte-identical** to today's full verbatim block (sha256 per role) |
| GR2 | Never under-inject a tool-less role | a role is scoped only when ≥ 1 TRIMMABLE paragraph is retained from the matched set (zero-contribution rule, AC8); no partial paragraph is ever emitted; a matched area blueprint with no paragraph ≥ τ is omitted whole and listed by title |
| GR3 | Tool-bearing roles untouched | explorer/tester/wanderer render byte-identical (sha256) before and after, in both scope states |
| GR4 | Scope OFF ⇒ today | with `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`, all 53 receivers render byte-identical (sha256) to the pre-1a commit |
| GR5 | Own kill switch | `ENSEMBLE_BLUEPRINT_SCOPE_TRIM`, default ON, disable values {`0`,`false`,`no`,`off`}, case/whitespace-insensitive |
| GR6 | No dead pointer | rendered text for tool-less roles contains **0** occurrences of `blueprint_get` and **0** blueprint ids |
| GR7 | Core always present | the core body appears byte-identical in every scoped render |
| GR8 | Ambiguous capability ⇒ no trim | a role with empty/absent `tools.allow` (⇒ all tools at runtime) is never scoped; it renders byte-identical to today |

## 6. Task list (single-ownership per edit)

| # | Task | Owns (edit-level) | Acceptance |
|---|---|---|---|
| T1 | **Harness extension (test-only)** — per-role `tools.allow` loader, real-set fixture loader, corpus loader, both tokenizers, new sibling JSON keys, **output-path/dir option (R2)** | `tests/benchmarks/measure_tokens.py`; new `tests/benchmarks/fixtures/**` | AC10, AC11, AC16 |
| T2 | **Baseline run** → commit `phase1a_baseline_tokens.json` | new file `.agents/shared/planning/token-cost-optimization/phase1a_baseline_tokens.json` | AC10, AC11, AC12 |
| T3 | **Production change** — new `daemon/services/_env_flag.py` (leaf helper), new `daemon/services/_blueprint_scope.py` (scoper), 7th switch + scoped branch in `context_messages.py` (sequential over QW3/QW5), ≤ 6 one-line behaviour-identical env-flag swaps | `daemon/services/_env_flag.py` (new), `daemon/services/_blueprint_scope.py` (new), `daemon/services/context_messages.py` (branch + switch), `daemon/tools/_schema_registry.py`, `daemon/tools/_tail_truncate.py`, `daemon/tools/proc_tools.py`, `daemon/services/skill_identity_dedupe.py` (swaps only) | AC1–AC9, AC14 |
| T4 | **Current run** → commit `phase1a_current_tokens.json` | new file `.agents/shared/planning/token-cost-optimization/phase1a_current_tokens.json` | AC10, AC11, AC13 |
| T5 | **Unit tests** | new `tests/unit/test_blueprint_scope.py` | AC1–AC9, AC14, AC15 (AC8 = the zero-contribution case) |
| T6 | **Gates** — reviewer + tidier + tester | no production edit | AC12 |

Order is load-bearing: **T2 (baseline) precedes T3 (any production change)**. Phase 0 files are "sequential over QW3/QW5" — Phase 1a never re-owns a Phase 0 edit; the ≤ 6 env-flag swaps are behaviour-identical refactors of Phase 0 switch readers, not re-implementations.

## 7. Acceptance criteria (mechanically checkable)

- **AC1** — Scoped render for tool-less roles contains **0** occurrences of `blueprint_get` and **0** blueprint ids (grep over the rendered text of all 50 tool-less roles).
- **AC2** — Explorer, tester and wanderer render **byte-identical** (sha256 of rendered text) before and after the change, in scope ON and scope OFF states.
- **AC3** — With `ENSEMBLE_BLUEPRINT_SCOPE_TRIM=0`, all **53** receivers render **byte-identical** (sha256 per role) to the pre-1a commit.
- **AC4** — For every corpus task text that trips a confidence rule, the render is **byte-identical** to the full verbatim block.
- **AC5** — The omitted index carries **titles only**: exactly one `✓ {name}` line per omitted blueprint, exactly one `- {title}` line per omitted paragraph of a retained blueprint, every title ≤ 101 chars.
- **AC6** — Whole-paragraph granularity: every retained paragraph is a **verbatim substring** of its source blueprint `content`; every omitted paragraph's text is **absent** (no partial truncation, no front-slice).
- **AC7** — The Core Architecture body appears **byte-identical** in every scoped render.
- **AC8** — Zero-contribution rule: whenever the matcher admits ≥ 1 area blueprint and the scoper retains zero trimmable paragraphs, the render is byte-identical to the full verbatim block (a test constructs this case; mutating the rule turns it RED).
- **AC9** — Env-flag truth table: the new helper and each of the ≤ 6 swapped call sites agree on absent / `1` / `0` / `false` / `no` / `off` / case variants / whitespace variants, and each swapped site is byte-equivalent to its pre-swap behaviour (pinned by the previous implementation's truth table).
- **AC10** — The harness emits the sibling keys `blueprint_per_role`, `blueprint_real_set_per_role`, `blueprint_fallback_rate` **without** changing the committed JSON shape, and the committed `phase0_baseline_tokens.json` / `phase0_current_tokens.json` are **unmodified** (sha256 unchanged).
- **AC11** — Every 1a snapshot figure carries **both** encodings (`cl100k_base` and `o200k_base`) with its basis line, plus the resolved `context_messages.__file__` path proving the worktree tree was measured.
- **AC12** — Gates green: new lever verified in **both** states; Phase 0 levers re-verified in both states after the swaps; Tier-1 dual-side **NET-NEW = ∅**; golden suite unchanged; FC9 unchanged.
- **AC13** — **RATIFIED (leader, 2026-11-30)** Headline band: for the 11 headline tool-less roles, the scoped render is **≥ 50 % smaller** than 6,905 tok o200k_base (≤ 3,452 tok o200k_base) at **fallback rate ≤ 20 %**; the worst case is the full block by construction. **(i) PRECEDENCE:** the never-under-inject guard rails (§5) and the §4.5 fallback rules OUTRANK the band; τ is tuned on the harness corpus and then FROZEN, with the tuning set and the frozen value recorded in the plan/report. **(ii) EVALUATION:** the band is evaluated over the committed REAL task-text corpus — report mean, median and worst case, not only the 11-role table; the matched set is query-gated, not agent-gated, so the 11 tool-less rows are role-invariant by construction. **(iii) ESCALATION:** if the band cannot be met without weakening a guard rail, the developer reports the achieved numbers and the leader decides — never weaken a rule to hit the band.
- **AC14** — No behaviour change for tool-bearing roles and no change to the compact renderer's text; the scoped branch is reachable only for tool-less roles.
- **AC15** — progressive OFF × scope ON renders all 53 receivers byte-identical to the pre-1a commit (the other cells are covered by AC2 and AC3 — cited, not restated).
- **AC16** — a normal `--baseline`/`--current` run leaves every committed receipt byte-identical (sha256); 1a snapshots land under new filenames; the phase0 write path is reachable only by explicit request

## 8. Measurement protocol (harness-first)

Extends the Phase 0 harness along the verification report's 5 points (VR `:388-396` — per-role `tools.allow` source; loop `measure_blueprint_block()` over roles; carry the per-role map through `measure_context_blocks()`; surface it in `measure_all()`; print one line per role plus the per-role delta).
**(a) Per-role `tools.allow` loader** — reads `agents/<role>/meta.json` → `tools.allow`, including bracket-named dirs (`developer[v2]`, `planner[v2]`, …). Drift assumption disclosed: the `*[v2]` dirs may diverge from their base role's allow list; the loader reads each directory literally, so base-vs-versioned drift stays visible as a measurement difference (§12).
**(b) REAL 5-blueprint fixture** — committed, provenance-stamped JSON `tests/benchmarks/fixtures/blueprints/real-matched-set.json`: 5 rows verbatim from the live project rows at export time, produced by the developer via a **read-only PG export**, no secrets. Loaded **when present**; the synthetic single-blueprint fixture remains the deterministic regression fixture.
**(c) REAL task-text corpus** — `tests/benchmarks/fixtures/task_texts/*.txt`: **REAL task texts, never synthetic** — commission/dispatch-style texts drawn from on-disk planning objectives, approver trackers, tester RESULTS headers, or this commission itself; **committed as a fixture with per-entry provenance (source path)**; **N target ≥ 20**; de-identified, no secrets ⇒ **fallback rate = corpus texts where any §4.5 rule fires ÷ N; worst case = max scoped-render tokens over the corpus (= the full block whenever a rule fires)**.
**(d) Both tokenizers** — every figure carries `cl100k_base` **and** `o200k_base` with its basis line; every snapshot stamps the resolved `context_messages.__file__` (tree-resolution guard, F13).
**(e) New sibling JSON keys + IMMUTABLE receipts (R2)** — `blueprint_per_role`, `blueprint_real_set_per_role`, `blueprint_fallback_rate`; the committed shape is not broken. **`phase0_*.json` are IMMUTABLE gate receipts (sha256-pinned, AC10)** — the "fix" for the misleading best-case booking is (i) the plan-overview annotation and (ii) the NEW per-role snapshot filenames (`phase1a_*.json`) carrying basis lines (AC11), never a rewrite of a committed receipt. **NEW REQUIREMENT (R2):** the harness must NOT silently overwrite committed receipts on a normal run — today both modes hardcode writes into the repo (`tests/benchmarks/measure_tokens.py:329-331`), so T1 adds an **output-path/dir option** (or routes 1a snapshots to new filenames); the phase0 write path stays reachable **only when explicitly requested**. Developer judges the shape; reviewer verifies (AC16).
**(f) 7th switch** — added to the forced tuple in `main()` so `--baseline` / `--current` toggle it alongside the Phase 0 six. **(g) Run from INSIDE the worktree** with the project venv: `cd /home/nea/ensemble-src-wt-tc-p1a && /home/nea/ensemble-src/.venv/bin/python tests/benchmarks/measure_tokens.py --baseline` — the venv editable install points at the stale main checkout, so `_REPO_ROOT` must win by CWD (F13). With the R2 output-path option (AC16), a normal run never overwrites a committed receipt; ad-hoc read-only runs still use a `/tmp` copy of the tree.
**(h) Coverage** — measure **all 53 receivers** (cheap); headline the 11 tool-less roles (leader, developer, developer[v2], reviewer, planner, architect, tidier, approver, giter, devops, doc-writer) and the 3 compact roles (explorer, tester, wanderer — must be unchanged).
**(i) Report** — per-role before/after, fallback rate, worst case; target band per AC13. The band is evaluated over the committed REAL task-text corpus: report **mean, median and worst case**, not only the 11-role table; the matched set is **query-gated, not agent-gated**, so the 11 tool-less rows are **role-invariant by construction** (AC13 (ii)).

## 9. Kill switch + env-flag helper policy

- **7th switch:** `ENSEMBLE_BLUEPRINT_SCOPE_TRIM`, **default ON**, disable values {`0`, `false`, `no`, `off`}, case/whitespace-insensitive; own env var and default — the scoped branch additionally requires `ENSEMBLE_BLUEPRINT_PROGRESSIVE=ON` (master restore — §4.7). **Shared leaf helper:** new `daemon/services/_env_flag.py` — pure `os` import, **no dependencies**, importable from `daemon/tools/` and `daemon/services/` without cycles (it is a leaf module; it imports nothing from the daemon).
- **Migration of the Phase 0 copies:** the six Phase 0 switch readers may be migrated **only** as one-line, behaviour-identical swaps. Each keeps its **own** env-var constant; the truth table (absent / `1` / `0` / `false` / `no` / `off` / case / whitespace) must be **identical** to today, pinned by a test (AC9). The **12 pre-existing** copies are **OUT of scope** (§13).
- **Size guard + fallback:** the intended shape is ≈ 1 leaf module + ≤ 6 one-line swaps. **If that cannot hold, the plan says so and leaves the decision to the leader** — fallback = inline 7th copy (a 7th duplicate), helper deferred. The plan does not silently grow the helper.

## 10. Gates

- **Reviewer + tidier + tester** sign-off (T6).
- New lever verified in **both** states (ON ⇒ scoped for tool-less roles; OFF ⇒ byte-identical to today).
- **Phase 0 levers re-verified in both states** after the env-flag swaps (the swaps must not move any Phase 0 truth-table value).
- **Tier-1 dual-side NET-NEW = ∅** — reusable definition: `.agents/tester/RESULTS/2026-11-29-token-cost-phase0-verification.md:7` (Tier-1 scoped dual-side FAILED-digest leg), `:25` (NET-NEW = ∅), `:39` (540-node comparable set), `:116` (FC9 rule: `growth_tokens ≤ max(10,000, 0.25·baseline)` ∧ `growth_pct ≤ 0.25`, same serialization form on both legs).
- **Golden suite unchanged** (`tests/unit/test_tool_selection_golden.py`) and **FC9 unchanged**; plan/gate definitions reused from `plan-overview.md` §7 (Test Strategy) and §8 (Rollout Gates).
- **Tier selection:** 1a touches **no Tier-2 core seam** (`daemon/graph.py`, `daemon/manager.py`, `daemon/api.py`, `daemon/services/instance_messaging.py`, `daemon/services/task_processor.py`, `daemon/services/job_queue_service.py`) ⇒ **Tier 1** again, unless the tester rules otherwise.

## 11. Traps to carry

1. **Dead pointer** — never emit `blueprint_get` to a tool-less role; a test greps the rendered text (AC1, GR6).
2. **Front-slice** — bodies are kept WHOLE or omitted WHOLE at paragraph granularity; only titles are head-capped (as labels). **Progressive disclosure MUST gate on recipient tool access** — the `_agent_has_blueprint_get` gate is the load-bearing seam, not an optimisation.
3. **Static-pin staleness** — tests are **pattern-based, not line-pinned** (a merged tip moves line numbers).
4. **Plan-body-vs-ledger agreement** — predicate strings must be **character-for-character identical** between the task exit criteria, the ACs and the gate lines; a marker-grep cannot detect a mismatch.
5. **A `#` comment inside a backslash-continued command SPLITS it** — a bare `env` then prints the whole environment (live keys into transcripts). Every command written into this plan avoids that shape; **`env -u POSTGRES_*` is a silent no-op** — scrub env vars one by one, never trust that idiom as a fence.
6. **Test scripts must never resolve HOME-derived live paths** — fence with `mktemp` FAKE_HOME + escape guard.
7. **File tools resolve relative paths against the STALE main checkout** — use absolute worktree paths for every file operation.
8. **Harness tree trap** — run the harness from **inside** the worktree (F13); the harness also writes JSON into the repo, so read-only runs use a `/tmp` copy.

## 12. Pre-existing defects → follow-ups (NOT fixed in 1a)

| # | Defect | Why not in 1a |
|---|---|---|
| S1 | `watcher` has `tools.allow: []` ⇒ the gate says "no `blueprint_get`" while the runtime grants every tool ⇒ it is charged the full block | the gate itself is not fixed in 1a (owner-gated), but §4.5 rule 7 makes the SCOPED path refuse to trim a role whose capability is ambiguous ⇒ `watcher` stays on the full block and cannot be under-injected. The gate's wrong answer remains a follow-up |
| S2 | `_agent_has_blueprint_get` ignores `deny` and list-shaped tools (tidier `:2298`) | gate rewrite is out of 1a's edit scope |
| S3 | Base-vs-versioned `tools.allow` drift for `*[v2]` agents | visible as a measurement difference (§8a); fix needs an owner ruling |
| S4 | `tests/benchmarks/` lacks `__init__.py` | packaging nit, unrelated to 1a. (The repo-write behaviour of `--baseline` is addressed by R2 in T1 — output-path option, AC16.) |
| S5 | `daemon/services/context_messages.py` is 3,070 lines (tidier flagged > 3,000) | 1a mitigates by putting the scoper in a new module; the split itself is a separate task |

## 13. Out of scope + follow-ups

**Out of scope for 1a:** Two-Tier tool registry; provider prompt caching; history compaction; token-count memoization; **widening `blueprint` allow-lists (D1 — trade-offs: a wider allow-list makes the compact index reachable for more roles, but adds per-request schema cost and breaks the golden-suite tool surface, and it does not help the roles that must stay tool-less)**; T6 audience tagging / threshold change (Phase 1 T6); the Phase 1b output compactor; `file_refs` sub-scoping; scoped **plus pointer** for tool-bearing roles.

**Follow-ups raised by 1a:** `file_refs` sub-scoping (drop the 24/34/35-path lists to the relevant subset for retained blueprints); paragraph-level metadata authoring (so scoping stops guessing from prose); base-vs-versioned `tools.allow` drift (S3); `watcher` gate semantics (S1).

## 14. Leader rulings (2026-11-30) — no open questions

- **R1 — ACCEPTED:** master restore — `ENSEMBLE_BLUEPRINT_PROGRESSIVE=0` returns every role to the full verbatim block (§4.7 CONTRACT; AC15).
- **R2 — ACCEPTED:** immutable receipts — `phase0_*.json` stay sha256-pinned (AC10); the fix is the plan-overview annotation + new `phase1a_*.json` snapshots with basis lines (AC11); no silent overwrite of a committed receipt on a normal run (AC16).
- **R3 — RATIFIED:** the AC13 band plus its precedence, evaluation and escalation clauses; guard rails and §4.5 fallbacks outrank the band; τ tuned then FROZEN.
- **R4 — ACCEPTED:** the corpus is REAL task text with per-entry provenance, N ≥ 20 (§8c).
- **R5 — ACCEPTED:** arch `:22` annotated with the measured figures (architecture-recommendation.md only); **investigation.md untouched** (dated evidence).
