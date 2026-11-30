# Phase 1b — Pure-Python Output Compactor (domain-keyed command-output compaction)

## 0. Header

- **Date:** 2026-11-30 · **Author:** plan-creation worker (commissioned via planner[v2]) · **Status:** DRAFT for leader ratification — grounded in the Wanderer evidence packet + the leader's R1–R4 rulings (2026-11-30)
- **Worktree:** `<tree-root>` · **Branch:** `feature/token-cost-p1b-output-compactor` · **Base:** `bc5465541` (= `origin/latest`; Phase 1a merged)
- **SINGLE AUTHORITATIVE COPY for Phase 1b.** Siblings (`plan-overview.md`, `architecture-recommendation.md`, `investigation.md`) **CITE this file and never restate it**. A co-resident artifact that keeps the old contract is REJECT-grade — the sibling edits below carry pointers + the per-family restatement only.
- **Companion (authoritative for the initiative):** `plan-overview.md`. **Phase 1a (MERGED, PINNED):** `phase1a-plan.md` sha256 `cb6c79af9af08da60664cf91ce35a612f04ad6bc2471f92007bd4a8e6f3e7707` — **cited, NEVER rewritten.**
- **Binding evidence:** the Wanderer evidence packet (read-only, tree `@bc5465541`) — §1 corpus, §2 family ranking, §3 must-survive inventory, §4 measured anatomy, §5 plan cross-check + seam lines, §6 the prod-export option (NOT taken), §7 scrub status + committable corpus. Machine-readable family table: the packet's `tokened.json` / `index.json` (904 records).
- **Tokenizer/estimator:** `tiktoken` **0.12.0**. Every figure in this plan is given in **both** `o200k_base` (primary) and `cl100k_base` (the harness's encoding). **No figure is estimated** — each is a measured count from the corpus.

## 1. Goal, evidence base, and family scope

### 1.1 Goal

**Ship a pure-Python, domain-keyed output compactor** that shrinks captured command output (stdout/stderr of `bash`, the body of `proc_logs`) while **never dropping a failure signal**. The compactor keeps every structurally meaningful marker VERBATIM and removes only classified noise. It is **post-processing on captured in-memory strings** — no shell wrappers, no host binaries, no LLM call, no DB access, no schema change.

**The problem it addresses.** Today a heavy command's output is either (a) handed to the model whole (a 150k-char bash output ≈ 37,500 tokens), or (b) blind positional front/head-tail truncated. The middle ground — *keep the structure, drop the noise* — is what 1b provides.

### 1.2 Evidence base (MEASURED, corpus-relative)

**Corpus:** 904 command-output files materialised read-only from the git-resident trees at `origin/latest` (`bc5465541`) — the R4 Phase-1a evidence set (306 files) + `.agents/tester/RESULTS/raw/` (627 files) + the other `.agents/*/RESULTS/` sets. **Total 904 files / 60,496,311 B / 16,561,025 tok `o200k_base` / 16,780,163 tok `cl100k_base`.** The remaining 3,817 files in those trees (66.7 MB) are structured reports/JSON/manifests, **not** captured command output.

**Family ranking by token volume (`o200k_base`):**

| family | files | tok `o200k_base` | share | lines | median tok | max tok | worst-case file |
|---|---|---|---|---|---|---|---|
| **pytest_collect** | 84 | **6,451,756** | **39.0 %** | 259,478 | 908 | 773,813 | `collect.fmwt.txt` (3,411,196 B) |
| **ls_find** | 172 | **3,942,657** | **23.8 %** | 78,915 | 477 | 2,534,585 | `R4_G8_mylane_inventory.txt` (7,821,045 B) |
| **git_diff** | 88 | **2,852,625** | **17.2 %** | 189,378 | 6,960 | 522,210 | `.agents__tester__PACKS.md.diff` (1,791,556 B) |
| **grep** | 87 | **2,751,515** | **16.6 %** | 81,352 | 3,627 | 996,179 | `classified-all.tsv` (2,062,577 B) |
| **pytest** | 472 | **560,941** | **3.4 %** | 27,798 | 408 | 20,169 | a 2026-11-28 scheduled-fire-supervisor post-merge run |
| ls | 1 | 1,531 | 0.0 % | 57 | 1,531 | 1,531 | `dest_listing.txt` |

(`cl100k_base`: pytest_collect 6,366,637 / 37.9 % · ls_find 4,288,254 / 25.6 % · git_diff 2,846,307 / 17.0 % · grep 2,721,135 / 16.2 % · pytest 556,192 / 3.3 % · ls 1,638.)

**The corpus contains real failures — it is not all-pass.** Failure inventory (files carrying each class): **62** files with `=== FAILURES ===`, **158** with `short test summary info`, **174** with `^FAILED `, **22** with a traceback, **5** with `fatal:`/`error:`. (The traceback class is pattern-variant-sensitive: the canonical `Traceback (most recent call last):` header appears in **23** corpus files; the packet's 22 used its own header variant. The class is unambiguously non-empty either way.)

**Measured per-family anatomy (904-file ranking corpus) and the MEASURED saving on the COMMITTED corpus (62 entries, tiktoken 0.12.0, both bases).** The anatomy column is measured over the 904-file ranking corpus (§1.2 table); the saving column is measured over the **committed 62-entry corpus** (§6.1) by the shipped compactor — it is **MEASURED, not estimated**:

| family | dominant anatomy (904-file ranking corpus) | **MEASURED saving (committed 62-entry corpus)** |
|---|---|---|
| pytest | non-per-test lines **77.8 %**, per-test id/`PASSED` lines **16.7 %**, failure lines **4.1 %**, headers 1.3 % | **3.33 % `o200k` / 3.37 % `cl100k`** (99,343 → 96,034 / 98,604 → 95,283) — the plan's ~60–85 % estimate is **NOT MET on this corpus** (§8 `f9`) |
| pytest_collect | node IDs **100 %** | **59.27 % `o200k` / 59.34 % `cl100k`** (94,051 → 38,307 / 91,981 → 37,395) |
| git_diff | `del` payload **88.5 %**, `add` 6.2 %, context-beyond-3/hunk **2.5 %**, headers 1.0 % | **3.96 % `o200k` / 3.91 % `cl100k`** (55,209 → 53,022 / 55,501 → 53,331) — the `del` payload IS the diff's content and is not dropped |
| grep | match lines `path:line:content` **95.8 %** | **0.00 % / 0.00 %** (168,667 → 168,667) — the matches-per-file cap ships **default OFF**, so **no match line is dropped**; the plan's ~4 % assumed a cap |
| ls | listing | **0.00 %** (1,531 → 1,531) — **NO MEASURED BASIS** (an inventory report, not `ls` output) |
| ls_find | listing entries **99.99 %** | **0.00 %** (13,107 → 13,107) — **NO MEASURED BASIS**; a **CORPUS GAP**, not a rule defect |
| **TOTAL** | — | **14.18 % `o200k` / 14.07 % `cl100k`** (431,942 → 370,702 / 427,149 → 367,072) — the **+54 tok before-side delta** from the re-scrub does **not** move any per-family figure at 2 dp |

**`global_on` compacts 31 of the 62 entries; the other 31 are byte-identical no-ops (no marker).** **No worst case grew.** All figures are **CORPUS-RELATIVE** (§1.5) — there is **no fleet-level headline**.

### 1.3 Family SCOPE (4 families)

| # | family | in scope? | rule |
|---|---|---|---|
| 1 | **pytest** (session output) | **YES** | pass-collapse + failure-block preservation (§2.1) |
| 1a | **pytest `--collect-only`** | **YES — a DISTINCT RULE** (R1) | node-list replacement by a per-file count summary + an actionable hint (§2.2) |
| 2 | **git diff** | **YES** | header/hunk/context-budget rule (§2.3) — savings ≈ 3 %, still ships for legibility + the line cap |
| 3 | **grep** | **YES** | match-cap + error/count preservation (§2.4) |
| 4 | **ls / find** | **YES** | dir-prefix collapse + error/`total` preservation (§2.5) — NO measured saving claim |
| — | **git status / git log** | **OUT** | **UNMEASURED — ZERO corpus files.** No rule is specified; the Phase-1 Task-1 heuristic text for them is **not** carried into 1b. |
| — | anything outside the top 4 | **OUT** | 1b ships no rule for it; the tail net still applies (Phase 0, unchanged) |

### 1.4 EXPLICITLY OUT

- **git status / git log** — UNMEASURED (zero corpus files) ⇒ no rule, no savings claim.
- **The prod-export option** — **NOT TAKEN** (§8, falsification `f5`). The registered prod connection uses role `ensemble_prod_ro`, which **cannot read app tables**; a prod export would require the daemon's own `ensemble` credential, readable from `/proc/<daemon-pid>/environ` — a **credential-handling event** with **3 prior leak incidents** recorded against exactly this class of probing. The numbers in this plan are therefore **CORPUS-RELATIVE BY CONSTRUCTION**.
- **Any production code change in the plan-writing lane.** This file is a plan; the production edits are §7's tasks, owned by the developer lane.

### 1.5 🟡 THE CORPUS-RELATIVE CAVEAT (PROMINENT, ON PURPOSE)

**Every savings figure in this plan is CORPUS-RELATIVE — a test-runner corpus, NOT a fleet-relative measurement.** The corpus is dominated by test-harness bookkeeping (pytest `--collect-only` 39 %, inventory reports 24 %) rather than by raw tool output. It is a valid sample of *what this project's testers run*, not a production-representative sample of *what agents run*.

**This is the same trap as 1a's synthetic 4.4k figure** (a single-blueprint harness fixture booked as a headline). Do not present any number here as a fleet-level claim. The Phase-1b numbers are **per-family, corpus-relative** and are labelled as such everywhere they appear.

**Restatement of the initiative's original 65–85 % estimate (`architecture-recommendation.md:34`, `plan-overview.md:259`, `investigation.md:135`):** **PARTLY SUPPORTED** for the pytest family (60–85 %, measured anatomy supports it) and **REFUTED** for git (measured ≈ 3 % — the `del` payload is 88.5 % of git-diff tokens and IS the change itself). The band is **PARTLY SUPPORTED (pytest) / REFUTED (git)** — see §8.

## 2. THE MUST-SURVIVE CONTRACT (mechanical invariant, per family)

**The invariant (one sentence):** the compacted output MUST contain, **VERBATIM**, every marker named in the family's row below — a marker that is present in the input MUST be present in the output, byte-identical, at least once. This is a **mechanical** property, checkable by a script (§6.4), not prose.

| family | MUST-SURVIVE markers (all VERBATIM) |
|---|---|
| **pytest** | the `=== FAILURES ===` header (62 corpus files); the per-failure `_ Test…` name line; the `file:line: in test_…` location line; the **exact assertion line** (`assert …` / `E   AssertionError: …`); every `FAILED <nodeid>` line in the short summary (174 corpus files); the **final counts line** (`N failed, M passed, … skipped/warnings`); the `short test summary info` banner (158 corpus files); `Traceback (most recent call last):` + the exception line; the warnings summary block; **and the bash tool's own `EXIT CODE:` line** (§2.6) |
| **pytest `--collect-only`** | the **header**; the **final collected-count line**; **ANY collection ERROR block + its traceback + the error summary** VERBATIM (a collection error IS failure signal). The node-id list MAY be replaced by a per-file count summary + an actionable hint (§3.2) |
| **git diff** | `diff --git a/… b/…` headers; `index <sha>..<sha> <mode>`; hunk headers `@@ -a,b +c,d @@`; `--- a/` / `+++ b/`; `new file mode` / `deleted file mode` / `rename from` / `rename to`; every `fatal:` / `error:` / `warning:` line (5 corpus files). **The `del` / `add` payload is the diff's CONTENT — it must NOT be dropped** (88.5 % of the family's tokens) |
| **grep** | the match lines `path:line:content` are **PRESERVED VERBATIM — in 1b NO match line is dropped** (the matches-per-file cap mechanism ships but is **default OFF**, so its value is unmeasured ⇒ measured in B2); PLUS `Binary file <path> matches`; `grep: <path>: No such file or directory`; `Permission denied`; any match-count summary |
| **ls / find** | `No such file or directory`; `Permission denied`; `ls: …` / `find: …` error lines; the `total <N>` count line (real values: `total 80`, `total 80352`) |
| **ALL families (universal)** | **the bash tool's own `EXIT CODE: {returncode}` line** (`daemon/tools/bash.py:1798`) — **a non-zero exit code MUST ALWAYS survive**, in every family, without exception. **⚠️ See §11 T1: an unterminated captured block must never run to EOF over this line** (the blocker, fixed by dropping ONLY header-terminated blocks) |

**Droppable, by family (the complement of the MUST-SURVIVE set):**
- **pytest:** the `platform linux …` / `plugins: …` / `rootdir:` / `configfile:` / `asyncio: mode=…` / `timeout: 30.0s` banner; per-test `PASSED` lines; captured-log blocks containing no assertion; progress dots.
- **pytest `--collect-only`:** the node-id list itself (replaced by a summary + hint — never silently dropped, always announced by the marker + hint).
- **git diff:** context lines beyond 3 per hunk (2.5 % of the family's tokens) — the only large droppable class.
- **grep:** matches beyond a per-file cap — **NOT dropped in 1b** (cap mechanism ships, default OFF; value unmeasured ⇒ measured in B2).
- **ls / find:** redundant directory-prefix repetition (no measured saving claim).

**Never-droppable, universally:** the exit status; the command's own stdout/stderr **structure**; anything the family table above names.

## 3. THE MARKER (compaction happened — and the actionable hint)

### 3.1 The marker line

Every compacted output carries **exactly one** marker line, formatted exactly:

```
compacted: N lines -> M
```

where `N` = the input line count and `M` = the output line count. The marker states that **compaction happened** — its absence means the output was not compacted (raw), so the reader can never mistake a compacted body for a raw one.

**Marker placement — the marker is LAST (NORMATIVE).** This §3.1/§3.3 statement wins over §3.2's **illustrative** block, which shows the marker above the collection summary + hint for readability. The implementation ships `MARKER_AT_END = True`; **a one-line flip (`MARKER_AT_END`) exists if the ordering is ever wanted.**

### 3.2 The actionable hint (the `--collect-only` rule only)

The node-id listing is replaced by **a per-file count summary PLUS an actionable hint naming the cheap filtered query**. The hint is a **pointer** — legitimate here, unlike 1a's tool-less roles (a tool-less role cannot follow a pointer; an agent running pytest CAN run a filtered query):

```
compacted: 543 lines -> 12
collected: 543 node ids across 12 files (largest: tests/unit/test_x.py — 88 ids)
hint: re-run with a filter to get only the ids you need, e.g.
      pytest --collect-only -q -k "<substring>" <path>
```

**The block above is ILLUSTRATIVE ONLY** — the normative marker placement is **marker LAST** (§3.1); the summary + hint precede it.

**Rules for the collection rule:** the header survives; the final collected-count line survives; **any collection ERROR block + its traceback + the error summary survive VERBATIM**; the node-id list is replaced (never silently dropped — the marker + the summary + the hint say so).

### 3.3 Losslessness rules

- The **tail is LOSSLESS** — the compactor NEVER front-slices. (Phase 0's anti-front-slice rule; the tail net is separate and unconditional — §5.)
- The marker line is appended **at the END** of the compacted body, so the head of the output still reads as the command's own output.
- **NEVER silently drop the payload the command was run to obtain** — if a family's payload cannot be represented (e.g. a `--collect-only` node list the agent asked for), the replacement states what was replaced and how to get it (the hint). A silent drop is REJECT-grade.
- **`never_worse` is STRICT (leader ruling):** an output is returned **WITH** a marker **only if it is STRICTLY shorter** than its input; otherwise **the input comes back byte-identical with NO marker**. Rationale: **no output ever grows**, and there is **no marker tax on no-op calls**. (This is what makes 31 of the 62 committed entries byte-identical no-ops with no marker.)

## 4. THE KILL SWITCHES (both states verified)

| switch | kind | default | semantics |
|---|---|---|---|
| `ENSEMBLE_OUTPUT_COMPACTOR` | **global boolean** | **ON** | `0` ⇒ the compactor is bypassed entirely; the output is the raw captured string + Phase 0's `compact_bash_output` (ANSI strip / cosmetic legs) + the unconditional tail net. |
| `ENSEMBLE_OUTPUT_COMPACTOR_FAMILIES` | **PER-FAMILY disable — list-valued** | *(empty ⇒ no family disabled)* | A comma-separated list of family names to DISABLE, e.g. `pytest_collect,git_diff`. Parsed by a **small dedicated parser**, NOT by `env_flag_enabled` (a boolean helper cannot express a list). |

**The matches-per-file cap is a PARAMETER, not a switch, and its default is unlimited/OFF ⇒ in 1b no grep match line is dropped.** The **only** 1b switches are the global boolean + the per-family disable list above. **Any non-default cap value may be enabled only with measured evidence + leader ratification.**

**Implementation discipline:**
- The global switch uses the **shared helper** `daemon/_env_flag.py` → `env_flag_enabled("ENSEMBLE_OUTPUT_COMPACTOR")` with the **DEFAULT policy** (`disable_values = {"0","false","no","off"}`, absent/unknown ⇒ ON). **Do NOT add a 20th env-flag copy** — the Phase-0/1a census found **19 constants / 20 readers** already; a new boolean copy is a regression of that consolidation.
- The per-family switch uses a **list-valued parser** (a small `frozenset` split on `,`, whitespace-stripped, case-insensitive, unknown names ignored with one WARN). It is a **different kind** of switch ⇒ it is **not** an `env_flag_enabled` boolean and must not be forced into that shape.
- **Both states are verified** by the acceptance criteria (§7 AC4): every corpus file is compacted under each switch state and the MUST-SURVIVE invariant is asserted in BOTH states.

## 5. THE ORDER (R4) + THE SEAM WIRING POINTS

### 5.1 The ORDER — domain compaction runs BEFORE `_tail_truncate` (R4, binding)

```
capture → DOMAIN COMPACTOR (keeps all structure, drops only classified noise)
        → _tail_truncate  (the UNCONDITIONAL final safety net)
        → ToolMessage
```

**Why, with the receipt:**
1. **`_tail_truncate`'s head+tail net is a BLIND POSITIONAL cut.** It keeps head 15k + tail 12k **chars** of a 150,000-char output ⇒ **~82 % of the output is dropped positionally**. The pytest `=== FAILURES ===` block sits **MID-output** (after the banner/progress, before the summary) ⇒ for any large run the net swallows it entirely — a direct violation of `plan-overview.md:175` ("the LLM must retain access to test summaries, failure counts, and exit status").
2. **The order costs NO extra memory.** The bash tool already holds the **full** output string in RAM at `daemon/tools/bash.py:1799` (the joined `stdout` + `stderr` + `EXIT CODE:` string) ⇒ a domain compactor operating on `content` needs at most one working copy of a string already resident. Same for `proc_logs`: `body` is fully resident at `daemon/tools/proc_tools.py:2761` before truncation at `:2772`.
3. **`_tail_truncate` STAYS the unconditional final safety net.** Its head+tail behaviour is Phase 0's deliberate anti-front-slice rule. After domain compaction the string is usually far under the 27k-char threshold, so the net rarely fires ⇒ no structural loss in the common case, and a hard positional guarantee in the pathological case.

**Plan/arch/evidence agree** — `plan-overview.md:136` already mandates that the compactor *wraps* `_tail_truncate` (the net is a step inside `compact()`), and `architecture-recommendation.md` §3 already diagrams that shape. Only the arch's stale line refs needed re-pinning (corrected below).

### 5.2 The SEAM WIRING POINTS (CORRECTED at the lane tip `bc5465541`)

The commissioned brief's seam numbers for `proc_tools.py` were each 2 lines stale; the corrected values are below. (The stale values are deliberately NOT restated here — cite this section.)

**`daemon/tools/bash.py`**
| what | line |
|---|---|
| capture — stdout bytes read from the temp file | **`:1787`** |
| `EXIT CODE: {proc.returncode}` appended to `output_parts` | **`:1798`** |
| `content = "\n\n".join(output_parts)` (the full output string is resident here) | **`:1799`** |
| the **compaction application point** — `content = compact_bash_output(content)` | **`:1825`** |

**`daemon/tools/proc_tools.py`**
| what | line |
|---|---|
| per-call line cap — `n = min(n, proc_logs_line_cap())` | **`:2748`** |
| capture — `body = await manager._get_recent_lines(info, n)` (the full body is resident here) | **`:2761`** |
| the **truncation application point** — `body = tail_truncate(body, max_lines=None)` | **`:2772`** |

**`daemon/tools/_tail_truncate.py`**
| what | line |
|---|---|
| `tail_truncate` definition (`head_chars=15000`, `tail_chars=12000`, `max_lines=2000`) | **`:111`** |
| truncation markers | **`:60`** / **`:61`** |

**`proc_logs` has no command ⇒ conservative CONTENT detection.** The `proc_logs` seam has only the captured body — no argv — so family detection there runs a **deliberately conservative content fallback**: when nothing is recognised, the body is returned **unchanged, never guessed**. (The `bash` seam has the command and uses command-keyed detection.)

**Wiring shape (1b):** insert the **domain** compactor call BETWEEN the capture and the tail net — i.e. at `bash.py` between `:1799` and `:1825`, and at `proc_tools.py` between `:2761` and `:2772`. `_tail_truncate` remains the last step. Phase 0's `compact_bash_output` (cosmetic legs only) is **unchanged** and still runs.

## 6. THE CORPUS CONTRACT + MEASUREMENT PROTOCOL

### 6.1 The corpus is GIT-RESIDENT ONLY

The committable corpus draws **only** from the git-resident `.agents/**` trees at `origin/latest`. **The `data/evidence` set (1,344 files / 49.7 MB) is install-root state and is NOT in git** ⇒ it is **ranking evidence only, NEVER committed.** (This resolves the packet's §8.3: a committable corpus can only draw from the git-resident trees unless install-root state is copied in deliberately — **not done**.)

**Committed corpus (R3, FINAL RE-PIN to the committed blobs): 62 git-resident entries / 1,665,432 B / 431,942 tok `o200k_base` / 427,149 tok `cl100k_base`**

| family | files | bytes | tok `o200k_base` | tok `cl100k_base` |
|---|---|---|---|---|
| grep | 11 | 598,357 | 168,667 | 166,512 |
| pytest | 17 | 399,961 | 99,343 | 98,604 |
| pytest_collect | 9 | 399,914 | 94,051 | 91,981 |
| git_diff | 12 | 202,201 | 55,243 | 55,535 |
| ls_find | 12 | 61,407 | 13,107 | 12,879 |
| ls | 1 | 3,592 | 1,531 | 1,638 |
| **TOTAL** | **62** | **1,665,432** | **431,942** | **427,149** |

**Re-scrub delta:** the re-scrub **restored 8 must-survive lines** ⇒ **+163 B / +54 tok** vs the **superseded earlier-stored** figures (1,665,269 B / 431,888 `o200k` / 427,099 `cl100k`). The `selection` block is unchanged.

**WHY the table changed — the OLD table (55 files / 2,064,596 B / 572,229 tok `o200k_base`) is SUPERSEDED** (receipt: the committed manifest's `plan_table_deviation` block): that table was computed over ALL corpus sources including the **install-root `data/evidence` set** — **5 of its 55 files, 43.8 % of its bytes** — which this very section forbids committing. Those 5 files were **dropped** and **git-resident files re-selected**, so the byte/token totals differ and **AC1 must be re-pinned** (which this is).

**PINNED metadata (digests recomputed from the committed blobs at HEAD `b3dff4684`, prefix…suffix matched):** manifest `tests/benchmarks/fixtures/output_compactor/manifest.json` sha256 `17f273bab7932c59d2970b45347bcd96091ec078fa14093d225fd58c8835d646` (60,208 B); `tests/benchmarks/fixtures/output_compactor/README.md` sha256 `a95dd28b6c8541f613673a7fc9e213b38d2953a99733971bfdaca96448d39156` (9,487 B) ⇒ **64 tracked files / 1,735,127 B** under `tests/benchmarks/fixtures/output_compactor/`. **Receipt pins (recomputed, both 0 host paths):** `phase1b_baseline_tokens.json` sha256 `9eb80692693132f293e4e4d7d0fc9693d078a927a2ff5d14c57bbc88b7ff4f2e` (15,696 B, commit `ed1ebeb4e`); `phase1b_current_tokens.json` sha256 `6e02600c78eb44018baa3758adc796fffc4c4d65f592d848d11418161be06929` (42,150 B, commit `d09bcac86`). **phase0 receipts** (`faa029a1…e748`, `54ca0c07…bbec`) and **1a receipts** (`6fee5a7e…20a0`, `c507e99e…06ab`, `96c605fd…9145`) are **UNTOUCHED** (verified).

**COUNTS RECONCILIATION — the committed manifest carries TWO blocks, and both are now labelled precisely (this resolves last round's flag):**
- **`selection` block** = the **PRE-scrub git-resident source blobs**: **62 files / 1,667,093 B / 433,181 tok `o200k_base` / 428,297 tok `cl100k_base`** — asserted by the corpus README §"How to reproduce" step 2 (README `:67`).
- **`stored` block (STORED)** = the **POST-scrub committed bytes**: **62 files / 1,665,432 B / 431,942 tok `o200k_base` / 427,149 tok `cl100k_base`** — the table above (the re-scrub restored 8 must-survive lines: +163 B / +54 tok).
- **The delta between them is entirely scrubbing** (README `:47` "Stored vs selection delta (scrub / truncation)").

**The §6.1 table above is the STORED block.** The table-deviation receipt itself lives in the corpus README `:9` (the plan-§6.1-table deviation block). Both figures are labelled wherever this section cites them; nothing is pinned in this round (the developer's fix round re-pins the receipts).

**Location:** under `tests/benchmarks/fixtures/` — the 1a fixture+corpus precedent (`tests/benchmarks/fixtures/blueprints/`, `tests/benchmarks/fixtures/task_texts/`).

### 6.2 Selection rule (deterministic, re-runnable)

1. **Failure-bearing files FIRST** — regex over the file content: `FAILURES|Traceback|short test summary info|^FAILED |^fatal:|^error:|Binary file .* matches`.
2. Then by **token volume** (descending).
3. **≤ 12 files per family** (the `ls` family has only 1 available).
4. A **per-family byte budget** caps the selection.
5. **Worst-case exemplars are stored TRUNCATED-WITH-MARKER** — the corpus's largest members (a 2.5M-token inventory report, a 3.4 MB node-id dump) cannot be committed at full size.
   **HONEST DEVIATION (leader ruling): truncation was satisfied only VACUOUSLY — and that is correct, do NOT truncate artificially.** **0/62 required truncation; the largest corpus file is 368,602 B (selection; 368,336 B stored) vs the threshold 1,000,000 B** (corpus README: "Truncation (§6.2 rule 5) was **not triggered** …"). Rule 5 stays on the books as a guard, not an expectation.
   **Per-family byte budgets, for the record:** `{pytest:400000, pytest_collect:400000, git_diff:600000, grep:600000, ls_find:600000, ls:50000}`.
   **The 12-file fill cap applies ONLY to the volume-fill pass** — the failure-bearing pass is byte-capped only, which is why **pytest has 17** files.

### 6.3 SCRUB (before anything is written into the tree)

**Scrub happens BEFORE the write — redaction-after is mitigation, not a fix.**

| class | treatment |
|---|---|
| IPv4 | **scrub** — 27 occurrences in the R4 set, 250 in `raw/` |
| credential URL (`scheme://user:pass@`) | **scrub** — 50 in the R4 set, 11 in `raw/` |
| secret assignment (keyword + `[:=]` + value) | **scrub** — 3 in the R4 set |
| `host:port` | **scrub** — 4 in `raw/` |
| absolute host path, UUID | already clean (verified by the packet's independent scan) |
| hex ≥ 32, base64 ≥ 32 non-path | **DO NOT blanket-redact** — mostly **false positives** (sha256 manifest lines, long node ids, long paths); blanket redaction would **destroy the git-blob SHAs the diff family depends on**. Triage individually. |

**The corpus STAYS IN THE TREE, scrubbed, and self-describing** (Emperor's corpus ruling, 1a precedent): the fixture header records the **scrub set + the date + why it stays** ("scrubbed, vocabulary retained as the measurement signal"). Rationale: an out-of-tree corpus makes the suite **non-reproducible on a plain clone** — the exact defect class the reviewer blocked on in 1a.

**C6 LESSON — scrub patterns must be value-shaped AND context-aware** (source `file:line` refs and type annotations are NOT ports/secrets); **the scrub builder is committed alongside the corpus** so the corpus is re-derivable and auditable. **Evidence:** the port heuristic matched a SOURCE reference (`condition_waiting.pyx:241` → `<port>`) and the secret heuristic matched a TYPE ANNOTATION (`token: str) -> bool:` → `<secret>`), damaging must-survive fixture lines; **the fix adds source extensions to the exemption and requires an actual assignment for the secret pattern**. Over-redaction is the mirror image of under-injection: it destroys must-survive fixture lines and then makes M4 vacuous.

### 6.4 Measurement protocol (the acceptance instrument)

| # | measurement | instrument |
|---|---|---|
| M1 | **Per-family savings on the REAL corpus** — `o200k_base` **and** `cl100k_base`, estimator named (**tiktoken 0.12.0**) | the harness over the committed 62-entry corpus, per family: before tokens / after tokens / % saved |
| M2 | **The WORST CASE per family** (the largest committed file per family) — reported, never averaged away | per-family worst-case before/after |
| M3 | **The behavioural deltas** — the exact set of lines removed and the exact set kept, per file | a diff report per file (kept lines ⊆ input, verbatim) |
| M4 | **The mechanical failure-visibility check** — for EVERY file, assert EVERY must-survive marker of §2 survives | a per-file assertion over the compacted output: every marker present in the input is present VERBATIM in the output. **This is the acceptance instrument** — exactly as 1a's fallback counter was. A violation is a RED. |
| M5 | **Both switch states** — the global switch ON and OFF, and the per-family disable for each family | the same per-file assertions in both states |
| M6 | **Marker correctness** — `compacted := changed` (the marker appears **iff** the output was compacted); exactly one `compacted: N lines -> M` line per compacted output, `N`/`M` matching the actual counts; under the STRICT `never_worse` rule a byte-identical output carries **no marker** | a per-file assertion |

**M4 is the acceptance instrument.** A compactor that saves tokens but fails M4 is REJECT-grade, regardless of the saving.

## 7. TASK LIST, ACCEPTANCE CRITERIA, OUT OF SCOPE, FOLLOW-UPS

### 7.1 Task list (single-ownership per edit; ordering is load-bearing)

| # | task | owns (edit-level) | acceptance |
|---|---|---|---|
| **B1** | **Corpus build (test-only)** — materialise the git-resident corpus, apply the §6.2 selection rule, scrub per §6.3, commit under `tests/benchmarks/fixtures/` with a self-describing header | `tests/benchmarks/fixtures/output_compactor/**` (new) | AC1, AC2 |
| **B2** | **Harness extension (test-only)** — per-family compaction measurement over the committed corpus, both tokenizers, per-file before/after, worst case, the behavioural-delta report, and the **M4 marker assertions** | `tests/benchmarks/measure_output_tokens.py` (new); the existing harness is **NOT** rewritten | AC2, AC3, AC4, AC5 |
| **B3** | **Baseline run** → commit the pre-compaction receipt | new file `.agents/shared/planning/token-cost-optimization/phase1b_baseline_tokens.json` | AC2, AC3 |
| **B4** | **Production change — the compactor** — `daemon/tools/_output_compactor.py`: command detection, the 4 family rules + the `--collect-only` rule, the `compacted: N lines -> M` marker, the collection hint, the per-family switch parser, the `never_worse` post-condition | `daemon/tools/_output_compactor.py` (new) | AC3, AC4, AC5, AC6 |
| **B5** | **Wiring** — insert the domain compactor BETWEEN capture and the tail net, at both seams (§5.2); the global switch via `daemon/_env_flag.py` | `daemon/tools/bash.py` (sequential edit: between `:1799` and `:1825`); `daemon/tools/proc_tools.py` (sequential edit: between `:2761` and `:2772`) | AC3, AC4, AC7 |
| **B6** | **Unit tests** — the per-family rules, the marker, the hint, the switch parser, the switch states, and the **M4 marker assertions over the committed corpus** | new `tests/unit/test_output_compactor.py` | AC3, AC4, AC5, AC6, AC7 |
| **B7** | **Current run** → commit the post-compaction receipt | new file `.agents/shared/planning/token-cost-optimization/phase1b_current_tokens.json` | AC2, AC3, AC5 |
| **B8** | **Gates** — reviewer + tidier + tester; the reviewer verifies the M4 assertions and the seam placement; the tester re-runs the corpus gate | no production edit | AC8 |

**Ordering is load-bearing:** **B1 → B3 (baseline) precede B4 (any production change)**; **B2 precedes B4** (the measurement instrument must exist before the thing it measures); **B4 precedes B7**. Phase 0's `daemon/tools/_tail_truncate.py` is **sequential over / wrapped, never deleted** — its head+tail behaviour is the unconditional final net (§5.1).

### 7.2 Acceptance criteria (mechanically checkable)

- **AC1** — The committed corpus matches the §6.1 table exactly (**62 git-resident entries / 1,665,432 B / 431,942 tok `o200k_base` / 427,149 tok `cl100k_base`**) and the metadata pins match (§6.1: manifest + README ⇒ **64 tracked files / 1,735,127 B**); the baseline + current receipt digests match (§6.1, commits `ed1ebeb4e` / `d09bcac86`); every file is git-resident, and the scrub classes of §6.3 are 0 hits in the committed corpus (verified by the harness, not by prose). **Truncation deviation (honest, leader-ratified): 0/62 required truncation; the largest corpus file is 368,602 B (selection; 368,336 B stored) vs the threshold 1,000,000 B** (§6.2 rule 5). The `selection` block (62 / 1,667,093 B / 433,181 `o200k_base` / 428,297 `cl100k_base`) reconciles to the `stored` block by scrubbing alone.
- **AC2** — The harness emits per-family before/after token counts in **both** `cl100k_base` and `o200k_base`, the estimator named (tiktoken 0.12.0), plus the per-family **worst case** and the **behavioural-delta** report; the baseline receipt is committed and **immutable** (a normal run never overwrites it — the 1a R2 output-path precedent applies).
- **AC3** — **M4 — the failure-visibility check:** for **every** file in the committed corpus, **every** §2 must-survive marker present in the input is present **VERBATIM** in the compacted output. **0 violations.** A violation is RED.
- **AC4** — **Both switch states verified:** with `ENSEMBLE_OUTPUT_COMPACTOR=0` the output is the raw captured string (no `compacted:` marker, every input line present) — this raw-presence leg stays **switch-keyed**; with the per-family disable set to each family in turn, that family's output is uncompacted and the other families are compacted — and the AC3 assertions hold in every state.
- **AC5** — The marker is **exactly** `compacted: N lines -> M`, **one per compacted output**, with `N`/`M` matching the actual counts, and it appears **iff** the output was compacted (`compacted := changed`): under the STRICT `never_worse` rule an output that is not strictly shorter comes back byte-identical with **no marker**; the `--collect-only` output additionally carries the per-file count summary + the actionable filtered-query hint (§3.2), and the collection rule **keeps** the header, the final collected-count line, and any collection ERROR block + traceback + error summary.
- **AC6** — **The exit code survives in every family and every state:** `EXIT CODE: {returncode}` is present VERBATIM in the compacted output, and a **non-zero** exit code is never dropped.
- **AC7** — **The ORDER holds:** the domain compactor runs **before** `_tail_truncate` at both seams (§5.2) — asserted by a test that pins the call order, and by a fixture whose pytest `=== FAILURES ===` block sits **mid-output** and still survives a >150k-char input (the positional-cut regression case).
- **AC8** — **Gates green:** the compactor is a **no-op when disabled**; the **tail is never front-sliced** by the domain compactor; the per-family savings are reported **per family** with the **corpus-relative** caveat attached to every report; the 65–85 % band is restated per family (§8, §1.5); and the §2 must-survive set is asserted over the whole committed corpus.

### 7.3 Out of scope for 1b

- git status / git log rules (UNMEASURED, zero corpus files) — §1.3.
- The prod-export option (credential-handling event) — §1.4, §8 `f5`.
- Message-level token-count memoization, historical ToolMessage compaction, blueprint identity/audience, and the `daemon/compaction.py` front-slice upgrade — those are **Phase 1 Tasks 3–6 and 8** (`plan-overview.md:137-142`), **not** 1b.
- Any change to `_tail_truncate`'s head+tail behaviour, to `compact_bash_output`'s cosmetic legs, or to the ANSI strip.
- Any LLM call, DB access, schema change, or new dependency in the compactor.

### 7.4 Follow-ups (NOT fixed in 1b)

1. **A production-representative corpus — the prod-export was NOT TAKEN.** `ensemble_prod_ro` **cannot read app tables**; the daemon's own credential would have to come from `/proc/<pid>/environ` = a **credential-handling event** with **3 prior leak incidents** recorded against exactly this class of probing ⇒ the option was not taken. **Consequence: all 1b figures are CORPUS-RELATIVE by construction, and the PRODUCTION bash distribution is UNMEASURED.** A later validation pass may use a **scrubbed, byte-budgeted** sample of production bash output; the credential path is the blocker (§1.4) and needs its own owner ruling.
2. **grep matches-per-file cap** — the only real grep lever (matches are 95.8 % of the family's tokens); the cap's value is unmeasured ⇒ **ship the mechanism, default OFF (no match line dropped in 1b)** — the measured grep saving is therefore **0.00 %**, because **no cap is active in 1b**; B2 measures it; **any default requires measured evidence + leader ratification**.
3. **git-diff context budget** — 2.5 % of the family; the rule ships for legibility, not for tokens. Re-measure if the corpus ever contains real diffs rather than inventory reports.
4. **ls/find dir-prefix collapse — a CORPUS GAP, not a rule defect.** NO measured basis (measured 0.00 %): the family's volume is a markdown inventory report, not raw `ls`/`find` output. **Raw `ls`/`find` outputs are needed before any rule can be measured**; instrument before claiming any saving.
5. **A `git status` / `git log` corpus** — zero files today; the rules stay unshipped until a corpus exists.
6. **The `--collect-only` hint's query form** — the hint names a filtered query; the exact cheapest form depends on the pytest version and the project's conftest ⇒ re-derive rather than freeze.
7. **Reversibility** — Phase 1's "show full output" flag (raw-output retrieval) is **not** in 1b; the LRU raw-output cache in the arch diagram is likewise deferred. Until then, the kill switch is the only reversal path.
8. **`daemon/_env_flag.py` census** — 1b adds **no** boolean env-flag copy (§4). If a future phase needs one, it uses the helper; the census (19 constants / 20 readers) stays as the tracking baseline.
9. **The pre-strict docstring sentence in `compact()`** — the function docstring still carries the pre-strict `never_worse` wording; **cosmetic and now unreachable** under the STRICT rule (§3.3). Correct it when the docstring is next touched.
10. **Carried 1a items** — the PACKS.md registration (owned by the TESTER), `G5_truth_table_driver.py:25`, and the Tier-1 NET-NEW tester leg are carried in from Phase 1a and are not re-owned by 1b.


### 7.5 Final carried items and residuals (tidier iteration 002 = CLEAN; P5/P6)

**TIDIER ITERATION 002 = CLEAN.** Carried items:

- **5 MEDIUM:** (1) duplicated seam guard → **one shared helper**; (2) the **speculative result-unwrap** in the harness; (3) the scrub builder's "never writes outside" — **ADJUDICATED DOCSTRING-ONLY, not enforced** (tester commit `138a3dc86`, RESULTS §15: `tests/benchmarks/build_output_corpus.py:13-14` claims it, but `:149` `os.path.join(CORPUS, entry["file"])` → `:153` `open(out, "wb")` has NO normpath / absolute / `..` guard — an escaping name would be WRITTEN, not rejected; safe only by construction: fixed root `:32` + internal manifest names `:133`; 0 tests cover it; **follow-up fix**: normpath + reject absolute/`..` before `open`, plus a test); (4) the **1,487-line harness's size rationale**; (5) the **dead `_Args` class**.
- **LOWS:** bare `* 2`, blank lines, unused import, ~10 private pins, `assert` as a guard, unclosed handles, dead store, `.txt.txt` doubling.
- **REVIEWER's 2 🟢:** (1) **no caplog test pins the seam-guard WARNING** — the sole signal on the uncompacted path; (2) **`_keep_pytest_collect` lacks explicit FAILURES/FAILED predicates** — protected positionally, verified **7/7**.

**RESIDUALS (recorded verbatim):**
- All 1b figures are **CORPUS-RELATIVE** — the **production bash distribution is unmeasured** (the prod export was not taken).
- **grep / ls / ls_find have NO compacting representative in the corpus** ⇒ their **per-family disable check is VACUOUS**.
- The **65–85 % band is PARTLY SUPPORTED (pytest family) / REFUTED (git)**; **ls/find = corpus gap**; **git status/log = no rule (unmeasured)**.
- The **pre-existing D1 concurrency-pack defect**.
- The **`ENSEMBLE_BASH_TRACKING_ID` harness artefact** (QUARANTINE row 159).
- **proc_logs 26/36 is R7 by design.**
- **dev `tests/` carry synthetic `host:port` literals as legitimate test vectors.**

## 8. FALSIFICATION TABLE (the commission's claims)

| # | claim | verdict | receipt |
|---|---|---|---|
| **f1** | **The top families are pytest / git diff-status-log / ls-find / grep** | **PARTLY REFUTED — the #1 family is `pytest --collect-only`** (84 files / 6,451,756 tok / **39.0 %** of the corpus, 259,478 lines, **ZERO failure signal**), and it has **no rule** in the Phase-1 Task-1 heuristic list. `git status` + `git log` have **ZERO corpus files** ⇒ **UNMEASURED**. `ls_find`'s volume (23.8 %) is dominated by a **markdown inventory report** (the single largest file is 64 % of the family), **not** `ls` output. | §2 family ranking (packet §2); §1.2 table |
| **f2** | **The compactor saves 65–85 %** | **PARTLY SUPPORTED (pytest) / REFUTED (git)** — as an ESTIMATE this was supported by the anatomy (77.8 % non-per-test + 16.7 % per-test vs 4.1 % failure lines) and refuted for git (the `del` payload is **88.5 %** of the family's tokens and **IS the change itself**). **MEASURED on the committed corpus the picture is sharper — see `f9`:** pytest **3.33 %** (the 60–85 % band NOT MET), git **3.96 %** (65–85 % refuted), grep **0.00 %** (the cap ships default OFF ⇒ **no cap is active in 1b** ⇒ no match line is dropped; the ~4 % estimate assumed a cap), ls/ls_find **0.00 %** with **NO MEASURED BASIS**. **All figures are CORPUS-RELATIVE** (§1.5). | §1.2 measured table; §1.5; `f9` |
| **f3** | **The capture seam is shared by `bash.py` and `proc_tools.py`** | **CONFIRMED** — bash captures at `daemon/tools/bash.py:1787` (stdout read), joins the full output at `:1799` (the `EXIT CODE:` append is `:1798`), and applies compaction at `:1825`; proc captures at `daemon/tools/proc_tools.py:2761`, truncates at `:2772`, caps at `:2748`. **The commissioned brief's proc_tools numbers were each 2 lines stale** — the corrected values are in §5.2. | §5.2 |
| **f4** | **The tail net can run first (or the order is free)** | **REFUTED — the ORDER is load-bearing (R4):** `_tail_truncate`'s head+tail net drops ~82 % of a 150k-char output **positionally**, and the pytest `=== FAILURES ===` block sits **mid-output** ⇒ the net swallows it ⇒ violates `plan-overview.md:175`. The order costs **no extra memory** (the full string is already resident at `:1799` / `:2761`). | §5.1 |
| **f5** | **A production export would give fleet-representative numbers** | **NOT TAKEN (and not taken here)** — the registered prod role `ensemble_prod_ro` **cannot read app tables**; a prod export needs the daemon's own `ensemble` credential from `/proc/<daemon-pid>/environ` — a **credential-handling event** with **3 prior leak incidents** from this class of probing. **Therefore the 1b numbers are CORPUS-RELATIVE BY CONSTRUCTION** and are labelled as such. | §1.4; packet §6 |
| **f6** | **The corpus can draw on the largest available output source** | **PARTLY REFUTED** — the largest source (`data/evidence`, 1,344 files / 49.7 MB) is **install-root state, NOT in git** ⇒ **ranking evidence only, NEVER committed**. The committed corpus is **git-resident only**: **62 git-resident entries / 1,665,432 B / 431,942 tok `o200k_base` / 427,149 tok `cl100k_base`** (+ manifest + README ⇒ 64 tracked files / 1,735,127 B). | §6.1 |
| **f7** | **A blanket hex/base64 scrub is the safe scrub** | **REFUTED** — the hex/base64 hits are mostly **false positives** (sha256 manifest lines, long node ids, long paths), and blanket redaction would **destroy the git-blob SHAs the diff family depends on**. Scrub IPv4 / credential-URLs / secret-assignments / `host:port`; triage hex/base64 individually. | §6.3 |
| **f9** | **The plan's pytest band (60–85 %) will hold** | **REFUTED — NOT MET on this corpus: 3.33 % `o200k` / 3.37 % `cl100k`** (99,343 → 96,034 / 98,604 → 95,283). **Why:** the corpus's pytest entries are **markdown gate receipts + long traceback/timeout dumps** (of the 17: 1 markdown gate receipt, 12 long `.full`/traceback dumps, the rest oversized session logs) — not the compact pass/session output the band was estimated from — and **§3.3 forbids silently dropping the traceback echo**, so the rule **correctly refused to chase the band by dropping it**. The same reasoning refutes the git headline (**3.96 %** measured; 65–85 % refuted). **ls / ls_find have NO MEASURED BASIS (0.00 %) — a CORPUS GAP (inventory reports, not raw `ls`/`find` output), NOT a rule defect.** The measured TOTAL is **14.18 % `o200k` / 14.07 % `cl100k`** (431,942 → 370,702 / 427,149 → 367,072); `global_on` compacts **31/62**, the other 31 are byte-identical no-ops (no marker), and **no worst case grew**. | §1.2 measured table; the committed `phase1b_current_tokens.json` (M1 block) |
| **f8** | **The 1a plan needs rewriting for 1b** | **REFUTED** — `phase1a-plan.md` is **MERGED and PINNED** (sha256 `cb6c79af9af08da60664cf91ce35a612f04ad6bc2471f92007bd4a8e6f3e7707`): 1b **CITES** it and **never rewrites** it. The shared-helper discipline it established (the `daemon/_env_flag.py` policy-as-data helper) is **inherited** by 1b's global switch (§4). | §0; §4 |

## 9. Leader rulings carried into this plan (2026-11-30)

- **R1 — `pytest --collect-only` IS IN SCOPE as a DISTINCT rule.** Its rule keeps the header, the final collected-count line, and ANY collection ERROR block + traceback + error summary VERBATIM; the node-id list may be replaced by a per-file count summary PLUS an actionable filtered-query hint (a pointer is legitimate here); the marker must say compaction happened; the payload must never be silently dropped. → §1.3 (rule 1a), §2, §3.2.
- **R2 — Restate savings PER FAMILY and mark the rest honestly** (these were the ESTIMATES of the planning round; the MEASURED outcome on the committed corpus is `f9` — pytest **3.33 %**, git **3.96 %**, grep **0.00 %**, ls/ls_find **0.00 %**, TOTAL **14.18 %**). pytest ~60–85 % · pytest_collect ~100 % of the node-list payload (≈ 39 % of corpus tokens) · git_diff ~3 % ONLY (the `del` payload must not be dropped) · grep ~4 % without a per-file cap · ls/find NO MEASURED BASIS · git status/log UNMEASURED. State PROMINENTLY that these are **CORPUS-RELATIVE, not fleet-relative** (the 1a synthetic-4.4k trap). The 65–85 % plan figure is **PARTLY SUPPORTED (pytest) / REFUTED (git)**. → §1.2, §1.5, §8 `f2`.
- **R3 — The committed corpus is GIT-RESIDENT ONLY** (RE-PINNED: **62 git-resident entries / 1,665,432 B / 431,942 tok `o200k_base` / 427,149 tok `cl100k_base`** + manifest + README ⇒ 64 tracked files / 1,735,127 B — §6.1; the earlier table is SUPERSEDED); selection = failure-bearing first, then by token volume, ≤ 12 files/family, per-family byte budget; worst-case exemplars truncated-with-marker; corpus under `tests/benchmarks/fixtures/`; scrub IPv4 / credential-URLs / secret-assignments and do **not** blanket-redact hex/base64; the corpus STAYS in the tree, scrubbed, self-describing. → §6.1–§6.3.
- **R5 (leader, 2026-11-30) — marker LAST:** §3.1's normative placement wins over §3.2's illustrative block; the implementation ships `MARKER_AT_END = True` and **a one-line flip (`MARKER_AT_END`) exists if the ordering is ever wanted**. → §3.1, §3.2, §3.3.
- **R6 (leader, 2026-11-30) — `never_worse` is STRICT:** an output is returned **WITH** a marker **only if strictly shorter** than its input; otherwise the input comes back **byte-identical with NO marker** ⇒ no output ever grows and no-op calls carry no marker tax. The harness M6 is amended to **`compacted := changed`**; its AC4 raw-presence leg stays **switch-keyed**. → §3.3, §6.4 (M6), §7.2 (AC4/AC5).
- **R7 (leader, 2026-11-30) — `proc_logs` has no command ⇒ conservative CONTENT detection:** an unrecognised body is returned **unchanged, never guessed**. → §5.2.
- **R8 (leader, 2026-11-30) — the test lane ran IN PARALLEL with the production lane, against the FROZEN contract:** the two lanes were not serialised; the test lane asserted the frozen §2/§3 contract while the production lane implemented it. → §6.4, §7.2.
- **R4 — ORDER: the domain compactor runs BEFORE `_tail_truncate`** (blind positional cut; the pytest FAILURES block is mid-output; the order costs no extra memory; the net stays the unconditional final safety net). → §5.1.

## 10. T6 VERDICT BINDING + Reviewer PASS receipts (exit evidence)

**T6 VERDICT BINDING (final):** the verdict is bound to the CODE tip **`d09bcac86`** with **ZERO DRIFT**; the tester commit **`b3dff4684`** is **tester-lane only** (no code/test/fixture drift). Receipts are RECORDED here, not re-pinned.

### 10.1 T6 gate receipts (bound to `d09bcac86`)

- **G1 — Tier-1 dual-side:** BASE = HEAD = `889a75075a90c88aff71adce4ac8c15bea16ec0eac91d3a0c29283856f0b7d4e` (cmp rc=0) — **the same string as every Phase-0/1a round** ⇒ **NET-NEW = ∅, BASE-only = ∅**; 540/540 both legs, 534P/5F/1S, 5 reds quarantined, 0 un-quarantined; the 1b suites **44/44 + 20/20** (absent at BASE); **Tier 1** (0/6 core seams touched).
- **G2 — golden:** 11/11 both legs ×2 (fingerprints + file sha unchanged).
- **G3 — FC9:** growth **0 tok / 0.0000 %** on all 4 roles.
- **G4 — truth tables:** global delegates to the shared `env_flag_enabled`; per-family exact-match / warn-once; **OFF byte-identical 186/186** (= 62 files × 3 call shapes), **0 markers**.
- **G5 — CROSS-LANE:** 1a per-cell shas **MATCH**; 4 column digests **MATCH**; `phase1a_*` / `phase0_*` receipts **byte-identical**; Phase-0 truth table **108/108 vs 108/108**; `context_messages.py` / `_blueprint_scope.py` **ZERO diff**.
- **G6 — must-survive:** **186 renders, 9,180 marker assertions, 0 violations**; **0 grew**; **88 compacted / 98 no-op** (over the 3 call shapes); marker **iff** + **LAST** + counts exact; **kill-run 3 tests GREEN + mutation-proved** (neutralising `end < total` at `:580` drops `EXIT CODE: 1` → RED; restore → GREEN); aliases ok; **collect-only ERROR block verbatim**; CRLF no-op byte-identical over **3,000 adversarial cases**.
- **G7 — plain clone:** 44/44 + 20/20; **ORDER mutation** (swap `bash.py:1850`) → RED → restore → GREEN.
- **G8 — sweep:** **0 real hits in 8 classes over 68 committed paths** (8 regex FPs = doc vocabulary; exempt hex 186 / base64 989); **over-redaction GONE**; re-derivation changed=0.
- **G10 — both bases**; guard stamp ok; **baseline compactor-INDEPENDENT** (code path + a stubbed `compact` leave the figures unchanged — the module is transitively imported at package load, so the "no import" claim holds for the **HARNESS PATH only**); current == fresh run ×2.
- **G11 — corpus-relative bands:** pytest_collect **59.27** / git_diff **3.96** / pytest **3.33** / grep **0** / ls **0** / ls_find **0** / **TOTAL 14.18 `o200k`** (cl100k **59.34 / 3.91 / 3.37 / 0 / 14.07**); count deltas vs the developer **0**; **no worst case grew**.
- **G9 — packs registered** (44 + 20 + companions; the 1a row is intact).

### 10.2 Reviewer cycle 2 = APPROVED (0 blocking / 0 major / 2 minor)

**Both blockers closed with named tests; savings unchanged** — **31 compacted / 31 no-op / 0 grew / 0 missing markers** (over the 62-file baseline run); the **compacted-id set is identical to cycle 1**; the QW6-capped window **501 in / 501 out**.

- **ORDER at both seams, with binding comments** — the reviewer cites `bash.py:1841→1845` and `proc_tools.py:2787→2788` **as reported for the fix tip**; at the lane tip `13768f94e` the ORDER comments + calls sit at **`bash.py:1828-1830`** and **`proc_tools.py:2781-2783`** (the fix tip moved them). The comment "the DOMAIN compactor runs BEFORE the tail net (R4)" is present at both seams.
- **Switches via the SHARED `env_flag_enabled`** — the global truth table matches the fleet policy; the per-family switch is exact-match with warn-once unknown families (`_WARNED_UNKNOWN_FAMILIES`).
- **OFF byte-identical over all 62 files × 3 call shapes** — `ENSEMBLE_OUTPUT_COMPACTOR=0` returns the raw captured string.
- **Must-survive: 62/62 mechanical + 10 by hand, 0 missing.**
- **Adversarial `--collect-only` inputs preserved** — `test_collect.py` / `-k collect` / `--co` / mixed-body all preserve FAILURES.
- **`never_worse`: 0 outputs grew; 31 no-ops byte-identical** (STRICT rule, §3.3).
- **Marker LAST** (`MARKER_AT_END = True`) — the normative placement (§3.1) over the §3.2 illustrative block.
- **< 2 ms on every largest file, 3× identical** (the perf budget).
- **Corpus scrub: 0 IPv4 / cred-URL / AKIA / PEM / UUID**; **install-root prohibition PROVEN** — 62/62 `selection_bytes` equal the git blob size at base, and 0/1,344 install-root files are byte-identical.
- **Commit order `a760e07d5 -> fdf1216a6`**; **phase0/1a receipts untouched**; the per-family table reports **two decimals**; **12/12 worst cases ≤ 1.0**; **33/33 unit tests**.

**CROSS-LANE NOTE (leader-accepted):** the 1a harness (`measure_tokens.py`) gained **ONE documented, intentional behaviour change** via the `_harness_common.py` relocation — stale-prefix derivation now **FAILS CLOSED** (`StalePrefixDerivationError` → exit 8) instead of silently returning `()` and running unfenced; **the 1a receipts are 0-diff**; the leader **accepts it as a deliberate tightening of the 1a harness**.

## 11. Traps to carry

| # | trap |
|---|---|
| **T1** | ⚠️ **THE BLOCKER (C5):** the captured-block drop never consulted the keep-rules ⇒ a captured section that is the **LAST** section (a run killed mid-report — exit 137; a QW6-capped `proc_logs` window ending inside it) ran to EOF and **SWALLOWED the bash tool's `EXIT CODE:` line** (reproduced: `EXIT CODE: 137 in output: False`). **The fix drops ONLY header-terminated blocks (zero savings lost).** TRAP TEXT, verbatim: **"an unterminated captured block must never run to EOF over a failure-signal line — drop only header-terminated blocks."** This trap is tied to the §2 universal must-survive row: **`bash.py`'s `EXIT CODE:` line must ALWAYS survive.** |
| **T2** | **Over-redaction is the mirror image of under-injection** (§6.3 C6): a value-shaped-but-context-blind scrub destroys must-survive fixture lines and makes M4 vacuous. Scrub patterns must be value-shaped AND context-aware; the scrub builder is committed. |
| **T3** | **ANSI stripping is NOT the 1b global switch** (C1): it is `_tail_truncate`'s Phase 0 (QW2) behaviour behind `ENSEMBLE_BASH_COMPACT`. Never fold the two switches together in prose. |
| **T4** | **`selection` ≠ `stored`** (C2): selection = PRE-scrub git-resident source blobs; stored = POST-scrub committed bytes. Label which block any figure comes from, or the counts look inconsistent. |
