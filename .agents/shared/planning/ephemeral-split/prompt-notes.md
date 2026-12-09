# prompt-notes — ephemeral-split

> **Inventory of agent prompt/skill files that will LATER need a one-line note (Phase 3, R7 step 3). DO NOT EDIT THEM NOW.** Wave 1 forbids prompt edits; these notes are drafted here as prompt-version drafts per the project blueprint's prompt-versioning lane. Revision 4 — review cycle 1 fold: the CG-3 ownership split is stated in the header; the ONE ceremony's edit list is explicit (3 items); the roster is corrected; every row carries a FINAL copy-pasteable one-liner.
>
> **Source citations verified at HEAD `6e27995e`** (research-findings D9; decisions.md §3 Phase C + §2B–§2L; design.md §7.1 step 3; inventory.md §A.1–§A.6 + the canonical class list; architecture-recommendation.md §1–§13; plan-review.md M7). If a line number drifts between now and Phase 3, re-verify the cited file before applying the note — the paraphrase column is the anchor, not the line number.

**Planning dir:** `.agents/shared/planning/ephemeral-split/`
**Owning phase:** Phase 3 (prompt/doc one-line notes + guideline)
**Edit lane:** prompt-versioning (DB-versioned, human-session-only approval) — EXCEPT rows 7, 16 (a runbook and `.gitignore`: direct file edits, not prompt artifacts) and row 31 (a gap record for the architect).

---

## CG-3 — what this lane delivers vs what the prompt-versioning lane lands (leader-ruled)

**THIS LANE DELIVERS (four artefacts):**
1. **The regex widening** — BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`tests/unit/tools/test_prompt_section_reference_integrity.py:255`) and `CROSS_AGENT_PATH_RE` (`:239` — the test at `:609` exercises it), widened BEFORE any prompt names `.ephemeral/`.
2. **The guideline text** — `docs/guidelines/guideline-ephemeral-split.md` (source: `guideline-plan.md`).
3. **The prompt-notes TEXT** — all 33 one-liners below, exact and copy-pasteable. This file is the **draft register**, not an edit.
4. **ONE ceremony REQUEST** — the edit list is exactly **three items**, addressed by **ANCHOR TEXT** (line numbers drift; the anchor text cannot) and applied **BOTTOM-UP** so earlier edits never shift later targets (order: Step 3 → G2 → the insertion):
   - **(1) `agents/giter/workflow.md` — Step 3** — the line reading **"Step 3: git pull origin latest"** → rewrite to `git fetch origin latest && git merge --no-ff origin/latest` (per M7(a)) — row 32; *(today at `:188`)*
   - **(2) `agents/giter/workflow.md` — Close Gate G2 CLEAN** — the line reading **"commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`)"** → the new G2 wording — row 4; *(today at `:102`)*
   - **(3) `agents/giter/workflow.md` — the pre-merge credential obligation** — INSERTED at the quiescence slot, anchored on the line reading **"ORDER: quiescence … happens BEFORE the merge"** — run the pack `test/packs/credential_literal_scan_test.sh` in the lane tree BEFORE `merge --no-ff` — row 33; *(today at `:96` — an insertion, so it goes last)*

**THE PROMPT-VERSIONING LANE APPLIES (not this lane):** the `agents/**` edits themselves, the **baseline regeneration**, the **seal re-pin**, and the **DB approval** — the sealed tree refuses agent writes at `daemon/tools/filesystem.py:1985`/`:2466` via `daemon/tools/prompt_artifacts.py`. Registration patch (b) — the policy-doc row — is **NOT** in the ceremony; it rides the Emperor's budget bump (`[EMPEROR-DECISION]` #1).

**Consequence:** until the ceremony lands, the ceremony leg is a **VISIBLE-SKIP**, not a silent pass.

## Roster — who writes through which seam (corrected, F2)

- **26 agents** hold `write_file`/`edit_file` — they are covered by the filesystem router.
- **13 are bash-only writers** (file tools DENIED, `bash` allowed): aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper.
- **3 deny bash as well** and therefore have **no file-write path at all** through the standard tools: maintenancer, project-manager, skill-keeper.
- Rows below that describe a writer (8 — developer; 24, 26 — approver) describe **bash-only** writers; their notes carry the bash-lane signals (`[ephemeral-reconciled]`), not just the filesystem one.

## How these edits are made (read this first)

These are **prompt artifacts**. Per the project blueprint, runtime file writes to `agents/<name>/<artifact>` are REFUSED by `daemon/tools/prompt_artifacts.py` `check_write` at two `daemon/tools/filesystem.py` sites (`:1985` write_file, `:2466` edit_file) — the filesystem tool's own refusal guard protects the versioned prompt artifacts under `agents/<name>/*.md`. So each one-line note below is a **prompt-version draft per agent**, not a file edit: it goes through the DB prompt-versioning lane (contract `agent-prompt-versioning`, human-session-only approval), with seal re-pin + baseline regen riding that lane. No agent may write `agents/<name>/<artifact>` directly; the ari front-door report duty edits a PROMPT ARTIFACT (DB-versioned, human-session-only approval lane).

Concretely, for each entry: the note text is submitted as a prompt-version draft for the owning agent, approved in a human session, then sealed and re-pinned (baseline regen). The `agents/` tree itself is never edited by a worker in wave 1 or by any automated path.

### The ONE sealed-prompt ceremony (leader L7)

`agents/giter/workflow.md` is a **SEALED, BASELINED prompt artifact**: `agents/.prompt-artifacts.sha256` + the `SEALED_SHA_BASELINES` dict (`tests/test_chart_image_delivery_e2e.py:1425`). Editing it therefore requires the house **baseline regeneration + seal re-pin ceremony**. The single prompt-version covers **BOTH** the G2-line rewrite (row 4) **AND** the Step-3 `pull` rewrite (row 32) **AND** the pre-merge credential obligation (row 33) — **ONE baseline regeneration + ONE seal re-pin**, not three.

- **Generator invocation (quoted in `design.md` §7.7):** `python3 scripts/protection/generate_prompt_artifact_baseline.py` (regenerate; writes `agents/.prompt-artifacts.sha256`); verify with `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree <dir>` (exit 0 = clean/absent, 1 = drift).
- **Seal location:** the `SEALED_SHA_BASELINES` dict in `tests/test_chart_image_delivery_e2e.py:1425` — content-sha256 (not commit sha) of each sealed file; the giter workflow file's row must be re-pinned to the new content sha256.
- **Owning phase:** Phase 3 (prompt/doc updates), as a sub-step of the one-line notes. The prompt amendment is a **prompt-versioning change** (human-session-only approval lane), not a code commit.
- **If the seal mechanism cannot be located at implementation time:** STOP and escalate — do not edit the prompt artifact without the ceremony.

### The ordering constraint (R3' arm #3) — applies to EVERY note in this table (Phase-3 binding)

`tests/unit/tools/test_prompt_section_reference_integrity.py:239` (`CROSS_AGENT_PATH_RE`) and the test at `:609` must BOTH be widened **before** any prompt names `.ephemeral/...` — the integrity check at `:255-273` FAILS on any prompt naming `.ephemeral/...`, so the split's own documentation would turn it RED. The regex extension lands in Phase 3 **before** any note here is applied. Every proposed note below names `.ephemeral/` deliberately, and the ordering is binding on the whole table.

## Minimal-note principle (R7 step 3 is minimal by design)

The redirect preserves path habits (R1): agents keep writing `.agents/tester/RESULTS/...` and the router rehomes it. Therefore the notes **explain the redirect**; they do NOT ask agents to change paths, and they do NOT re-teach the classification rule. Each note is one line. Anything longer is a prompt rewrite, which is out of scope (wave 1 forbids prompt edits beyond one-line notes; Phase 3 forbids prompt bloat). The redirect is invisible to path habits but not invisible to output — the `[ephemeral] ... → ...` result line (filesystem tools) and the `[ephemeral-reconciled] ... → ...` line (bash) are the agent-visible signals; a note only has to name the signal.

---

## Prompt/skill inventory — the FINAL one-liners owed

Table columns: `file:line` (verified at HEAD `6e27995e`) | current convention (short paraphrase) | **FINAL one-liner note text (copy-pasteable)** | owning phase | edit lane.

| # | file:line | current convention (short paraphrase) | FINAL one-liner note text | owning phase | edit lane |
|---|---|---|---|---|---|
| 1 | `agents/tester/rule.md:16` | direct-write scope is `.agents/tester/` + `.agents/shared/` only | "Writes to ephemeral-class paths under `.agents/` are redirected by the ephemeral router to the mirrored `.ephemeral/` path; the tool result carries `[ephemeral] <orig> → <mirrored>` (class + manifest version) — the committed path is not the on-disk destination." | Phase 3 | prompt-versioning |
| 2 | `agents/tester/rule.md:21` | `.agents/tester/rules/` is user-owned and read-only | "`.agents/tester/rules/` is durable and untouched by the redirect (unmatched ⇒ durable); only manifest-classified ephemeral shapes are redirected." | Phase 3 | prompt-versioning |
| 3 | `agents/tester/workflow.md:37` | PACKS.md + LESSONS documented before/after a run | "PACKS.md, LESSONS/ and the dated report are DURABLE; pack bulk output (`raw/`, `assets/`, `evidence/`, `<dated-run-dir>/`) goes to `.ephemeral/tester/RESULTS/<run>/` and the dated report LINKS to it — a path router cannot split a file, so never inline bulk in the report." | Phase 3 | prompt-versioning |
| 4 | `agents/giter/workflow.md:102` | Close Gate G2 commits `.agents/tester/RESULTS/*` as repo-worthy evidence — **THE decisive policy line** | "commit evidence that belongs in the repo (durable dated verdict `.md`, LESSONS, PACKS.md, planning `*.md`); bulk output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it; on a gate refusal RELOCATE with `mv` to the named mirror — never `rm` evidence."<br>**GATE-WIRING AMENDMENT (same prompt version, second clause):** the commit-intent guard is authoritative at COMMIT and refuses NEW/MODIFIED ephemeral-shaped files under `.agents/` (naming path + class + destination); `stage.sh` (exit 78) is authoritative at RELEASE; the Close Gate re-runs the same check for defence in depth. | Phase 3 | prompt-versioning **+ the ONE sealed-baseline ceremony** |
| 5 | `agents/giter/workflow.md:78-95` | worktree mode — one worktree per committing task | "A worktree carries its own `.agents/` and therefore its own `.ephemeral/` (per-checkout); removing the worktree at Close Gate loses its `.ephemeral/` content — do not rely on a lane's ephemeral artifacts surviving removal." | Phase 3 | prompt-versioning |
| 6 | `agents/giter/workflow.md:113-117` | stage-tree lifecycle (release lane) — the detached staging worktree belongs to the release lane and is closed by the ceremony lane | "The release-lane stage tree is a REPOSITORY root of its own (a worktree root — the same `git rev-parse --show-toplevel` sense as the design's §2.2): its `.ephemeral/` is never staged (only the anchored `/.ephemeral/` leaf is ignored) and dies with the tree — do not treat its ephemeral content as a deliverable." | Phase 3 | prompt-versioning |
| 7 | `docs/runbooks/upgrade-drills.md:36` | DR-0 record at `.agents/tester/RESULTS/<date>-<slug>.md`, "RESULTS-only" write scope | "The DR-0 record stays at `.agents/tester/RESULTS/<date>-<slug>.md` — the direct dated report IS the durable receipt class; drill bulk goes to the run dir under `.ephemeral/tester/RESULTS/<run>/` and the report links to it, so 'RESULTS-only' now means durable shapes only." | Phase 3 | direct edit to the runbook (not a prompt artifact) |
| 8 | `agents/developer/workflow.md:44-48` | committing work runs in worktrees; the developer never commits | "Your executors inherit `wt_path` and write under that worktree's `.agents/`; ephemeral-class writes are redirected to that worktree's `.ephemeral/` (filesystem tools report `[ephemeral]`, bash reports `[ephemeral-reconciled]`) — you still never commit." | Phase 3 | prompt-versioning |
| 9 | `agents/planner/workflow.md:95` | no prior `.agents/shared/planning/` artifact references the area | "Planning artifacts under `.agents/shared/planning/` are DURABLE in v1 (the whole tree is served by `/views/planning` and is never redirected); only the non-planning ephemeral shapes are redirected — `tester/RESULTS` bulk, `tester/EVIDENCE/`, harness `raw/`+`out/`, `coder/RESULTS/`, `devops/RESULTS/`, `worker/probes/`, `shared/working/`, `shared/handoff/`, `shared/ensemble-reviews/`, `reviewer/memory.md`, `*.log`, `*.junit.xml`, `coverage*`." | Phase 3 | prompt-versioning |
| 10 | `agents/planner/skills-template/plan-creation.md:20` | output location specified as `.agents/shared/planning/<feature-name>/` | "Output stays at `.agents/shared/planning/<feature-name>/` — planning artifacts are DURABLE (the served planning tree is never redirected), so plan evidence there stays committed in v1; the router does not relocate it." | Phase 3 | prompt-versioning (skill file — versioned with the agent) |
| 11 | `agents/planner/skills-template/plan-creation.md:38` | output to `.agents/shared/planning/<feature-name>/` | "Output to `.agents/shared/planning/<feature-name>/` — durable; the ephemeral router does not relocate planning artifacts." | Phase 3 | prompt-versioning (skill file) |
| 12 | `agents/tester/skills-template/test-pack-execution.md:14` | check if test packs exist (look for `test/packs/`; PACKS.md documents them) | "Pack registration lives under `tests/packs/` (tracked); pack bulk output written under `.agents/tester/RESULTS/` is redirected to `.ephemeral/tester/RESULTS/<run>/` — register the pack, not its bulk output." | Phase 3 | prompt-versioning (skill file) |
| 13 | `agents/tester/skills-template/test-pack-execution.md:27` | PACKS.md valid — pack path exists and is registered | "`PACKS.md` is durable (`.agents/tester/PACKS.md`); pack bulk output is ephemeral — a pack's registration is committed, its run output is not." | Phase 3 | prompt-versioning (skill file) |
| 14 | `agents/tester/skills-template/test-pack-execution.md:66` | mutation-proof idiom — a gate that never went RED is not a gate | "Seed the canary under `.agents/tester/RESULTS/`, assert the gate goes RED naming path + class, then remove that one canary (scoped delete, never `rm -rf`); the verdict itself is the durable dated report and the bulk lives in the run dir it links to." | Phase 3 | prompt-versioning (skill file) |
| 15 | `agents/doc-writer/workflow.md:16` | write Markdown deliverable via `write_file` | "A deliverable under `.agents/...` is redirected only if its path matches an ephemeral class; planning and docs deliverables are durable — the `[ephemeral]` result line tells you which tree received the bytes." | Phase 3 | prompt-versioning |
| 16 | `.gitignore:68` | `test-results/*` ignored (legacy repo-root RESULTS path) | "OUT OF SCOPE (A4): the legacy repo-root `RESULTS/` (3 committed files, 2026-06) stays where it is — no history rewrite, no moves; the new rule is the anchored `/.ephemeral/` leaf only, and `.gitignore:95-96`'s tight-leaf ruling is honored." | Phase 3 | direct edit to `.gitignore` (code/config lane, not prompt-versioning) |
| 17 | `agents/tester/rule.md:83` | document and report ensure.md status — pass/fail per requirement + contradiction notices, in RESULTS/ and the final report | "Put the ensure-validation status in the DATED REPORT (`.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`, durable); bulk probe output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it." | Phase 3 | prompt-versioning |
| 18 | `agents/tester/rule.md:93` | maintain PACKS.md / LESSONS/ / COVERAGE.md — **COVERAGE.md is named but ABSENT from the tree** | "Coverage OUTPUT (per-run coverage artifacts) is ephemeral and lands under `.ephemeral/`; the durable coverage artifact is COVERAGE.md — which does not exist in the tree yet (creating it is a separate decision, not a side effect of the redirect)." | Phase 3 | prompt-versioning |
| 19 | `agents/tester/rule.md:119` | maintain README.md, PACKS.md, MOCK_TESTS.md, QUARANTINE.md, LESSONS/, COVERAGE.md, RESULTS/ with dated reports | "Of that list, `RESULTS/` splits BY SHAPE: the direct dated report `<YYYY-MM-DD>-<slug>.md` is durable and stays committed; `raw/`, `assets/`, `evidence/` and `<dated-run-dir>/` are ephemeral and are redirected to `.ephemeral/tester/RESULTS/<run>/`. The other named docs are durable." | Phase 3 | prompt-versioning |
| 20 | `agents/tester/rule.md:121` | naming: UPPERCASE.md for standard docs; date historical reports `RESULTS/YYYY-MM-DD-*.md` | "Keep the `RESULTS/YYYY-MM-DD-*.md` naming — the dated report is the durable receipt; name bulk artefacts so they land under a dated run dir or `raw/`/`assets/`/`evidence/` (ephemeral) and link them from the report." | Phase 3 | prompt-versioning |
| 21 | `agents/tester/workflow.md:331` | update the dated ensure-validation report under `.agents/tester/RESULTS/` | "The ensure-validation report is a DURABLE direct dated report — it stays under `.agents/tester/RESULTS/`; attach bulk under `.ephemeral/tester/RESULTS/<run>/` and link it; do not inline bulk into the report." | Phase 3 | prompt-versioning |
| 22 | `agents/tester/workflow.md:673` | report template — "**Report**: [link to RESULTS/ file]" | "Link to the durable dated report; the linked bulk lives in the run dir under `.ephemeral/tester/RESULTS/<run>/` — a report that inlines bulk instead of linking is a prompt-discipline violation." | Phase 3 | prompt-versioning |
| 23 | `agents/tester/workflow.md:724` | "write comprehensive test report to `.agents/tester/RESULTS/[date]-[test-name].md`" | "Keep writing the comprehensive report to `.agents/tester/RESULTS/[date]-[test-name].md` — it is durable; put the comprehensive RUN OUTPUT in `.ephemeral/tester/RESULTS/<run>/` and link it from the report (a path router cannot split a file)." | Phase 3 | prompt-versioning |
| 24 | `agents/approver/rule.md:13` | write scope is `.agents/approver/` (active.md, tracking files, memory files) | "`.agents/approver/` is a DURABLE class — your tracking files and memory files stay committed; if you write through bash, ephemeral-class output is relocated to `.ephemeral/` and reported as `[ephemeral-reconciled]`." | Phase 3 | prompt-versioning |
| 25 | `agents/approver/rule.md:42`/`:43` | update tracking on EVERY verdict; do NOT delete the tracking file — it is historical record | "Tracking updates are durable verdicts — they stay committed and are never redirected; write them to the tracked path, and know that the commit-intent guard refuses a commit that carries ephemeral-shaped files." | Phase 3 | prompt-versioning |
| 26 | `agents/approver/tools_note.md:46` | `filesystem` and `bash` tools — held but used sparingly, only for reading/writing `.agents/approver/active.md` and tracking files | "Both tools are subject to the split: `write_file`/`edit_file` on an ephemeral-class path is redirected to `.ephemeral/` (`[ephemeral]` line); a bash write of an ephemeral-class file is relocated and reported as `[ephemeral-reconciled]`." | Phase 3 | prompt-versioning |
| 27 | `agents/sonic-tester/rule.md:39` | the second copy of the RESULTS convention — `<worktree>/.agents/tester/RESULTS/sonic-<task-id>-results.md` | "The sonic dated report (`sonic-<task-id>-results.md`) is a DURABLE direct report — it stays committed; its bulk belongs in `.ephemeral/tester/RESULTS/<run>/`, linked from the report." | Phase 3 | prompt-versioning |
| 28 | `agents/coder/soul.md:75` | the tool surface listing `read_file` / `write_file` / `edit_file` | "`write_file`/`edit_file` on an ephemeral-class path is redirected to the mirrored `.ephemeral/` path and the `[ephemeral]` result line names the real destination; source code is outside the vocabulary (durable)." | Phase 3 | prompt-versioning |
| 29 | `agents/coder/soul.md:124` + `agents/coder/workflow.md:65` | "do the core by hand (`edit_file`/`write_file`)" — the coder's scope is source code | "Coder scope is SOURCE CODE (durable); `.agents/coder/RESULTS/**` is an ephemeral class that exists in the tree without a prompt instruction — do not write coder result documents there; put run output under `.ephemeral/coder/RESULTS/` or report it in your final message." | Phase 3 | prompt-versioning |
| 30 | `agents/reviewer/rule.md:73` | write scope is review memory (`.agents/reviewer/memories/`) — **that path is ABSENT from the tree**; `reviewer/RESULTS` exists with no prompt | "`.agents/reviewer/memories/` is ABSENT from the tree today and `.agents/reviewer/memory.md` is ephemeral; `.agents/reviewer/RESULTS/<YYYY-MM-DD>-<slug>.md` is the DURABLE dated report and reviewer bulk belongs under `.ephemeral/reviewer/`." | Phase 3 | prompt-versioning |
| 31 | *(no prompt site today)* planning-evidence subdirs | the bulk-output rule for `shared/planning/<feature>/{evidence,pixels,screenshots,*-evidence,…}` — **no prompt instructs these today** | "CONVENTION GAP (recorded, not a note): no agent prompt today instructs where plan evidence goes; in v1 the whole `shared/planning/` tree is DURABLE (served by `/views/planning`, never redirected), so plan evidence stays committed — only the non-planning ephemeral shapes are redirected. Which agent writes plan evidence is the architect's call — flagged rather than invented." | Phase 3 (architect) | gap record — not a prompt edit |
| 32 | `agents/giter/workflow.md:188` | **Step 3 of the landing sequence — `git pull origin latest` (update latest)** | "Step 3 is `git fetch origin latest && git merge --no-ff origin/latest` — NOT `git pull`: the commit-intent guard REFUSES `git pull` in a checkout carrying a project `.agents/`/`.ephemeral/` root (a pull is a fetch+merge with an unknowable pre-state; the fetch gives the range check a deterministic `refs/remotes/origin/latest`)." | Phase 3 | prompt-versioning **+ the ONE sealed-baseline ceremony** |
| 33 | `agents/giter/workflow.md:96` | **Quiescence invariant BEFORE merge — the tree must be CLEAN; the merge is the commit point** | "At the quiescence slot — worktree CLEAN, before `merge --no-ff` — run the credential pack in the lane tree: `test/packs/credential_literal_scan_test.sh`; the pre-merge credential obligation is part of the same prompt version as the G2 line and the Step-3 rewrite." | Phase 3 | prompt-versioning **+ the ONE sealed-baseline ceremony** |

### Convention gaps surfaced by the inventory (recorded, not invented)

| Gap | Evidence | Disposition |
|---|---|---|
| `COVERAGE.md` is named in `agents/tester/rule.md:93` but **ABSENT** from the tree | inventory.md §A.1 | Row 18 states the split; creating the durable coverage artifact is a separate decision. |
| `.agents/reviewer/memories/` is named in `agents/reviewer/rule.md:73` but **ABSENT**; `.agents/reviewer/RESULTS` exists with **no** prompt instruction | inventory.md §A.3 | Row 30 states the split; the path question goes to the architect. |
| `.agents/coder/RESULTS/**` exists (77 files / ≈1.0 MiB) although the coder's scope is source code | inventory.md §A.3 | Row 29 forbids writing it and points at `.ephemeral/coder/RESULTS/`. |
| `tester/EVIDENCE/`, `tester/harness/`, planning-evidence subdirs — ephemeral shapes with **no instruction** anywhere | inventory.md §A.6 #5 | Row 31 records the gap for the architect; the manifest classes make them ephemeral regardless (except the planning subtree, which is durable in v1 per M4). |
| The legacy repo-root `RESULTS/` (3 committed files, 2026-06) | inventory.md §A.5 / decisions.md OQ-4 | **OUT OF SCOPE** (A4) — row 16 records it; no history rewrite, no moves. |

### Count

**33 rows** — 16 carried from revision 1 (rows 1–16), **15 new** in revision 2 (rows 17–31), and **2 new in this revision** (rows 32, 33 — the ceremony's `:188` Step-3 rewrite and the `:96` pre-merge credential obligation). Of the 33: **30 are prompt/skill notes**, **2 are direct file edits** (rows 7 runbook, 16 `.gitignore`), **1 is a gap record** (row 31). Every prompt/skill row now carries a FINAL, copy-pasteable one-liner. **3 rows ride the ONE ceremony** (rows 4, 32, 33 — all in `agents/giter/workflow.md`, one baseline regeneration + one seal re-pin). Rows 9–11 carry the corrected class reading (planning DURABLE; non-planning ephemeral shapes ephemeral).

## Marker migration (this revision)

| Retired marker | Replaced by | Where the replacement is stated |
|---|---|---|
| `[PENDING-BASELINE-CEREMONY]` | the ONE ceremony (three edit items: `:102`, `:188`, the pre-merge credential obligation) + the stop-condition "if the seal mechanism cannot be located, STOP and escalate" | header (CG-3 split), the ceremony subsection, rows 4/32/33 |
| `[PENDING-CLASSIFICATION]` | durable-by-default (fail-safe); the six first-manifest-review candidates ship as `durable` with `pending: true`; no marker | rows 9–11, row 31; the guideline's fenced block |
| `[PENDING-ARCHITECTURE-VERDICT]` | RULED (settled-index rule, merge-family range check, `.ephemeral` hard rule, four seams, shadow-by-newer, contextual allowlist + mirror sub-budget, measure-only interlock) | the guideline's §4 rules (j)–(v) |

**Live markers in these two files:** `[EMPEROR-DECISION]` (the `ephemeral-dir` byte budget; the A3 write-time-refusal question) and `[PENDING-SIBLING-CONFIRM]` (S1–S7, where cited).

## Fold deltas vs revision 1 (leader fold, 2026-12-05)

| Revision 1 said | Now | Why |
|---|---|---|
| Receipts go to `.agents/tester/receipts/` (rows 3, 4, 7, 14) | **NO new receipt path class** — the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`; `RESULTS/` splits BY SHAPE | A6 (design.md §1.6) — a path router cannot split a file, so the prompt rule ("bulk → the run dir; the report links to it") is the mechanism |
| Bash is an accepted-risk escape hatch | Bash is IN SCOPE: tripwire + post-call reconciler, `[ephemeral-reconciled]` reported; the commit guard is the last line | R1' / B2 (design.md §2.8–§2.9) |
| One manifest layer at `.agents/shared/ephemeral-manifest.yaml` | **TWO layers** — daemon-shipped default + per-project override (project wins); UNMATCHED → DURABLE | R2' / B1 (design.md §1.1–§1.2) |
| `agents/giter/workflow.md:113-117` = "chained cleanup after merge" | That range is the **stage-tree lifecycle (release lane)** section; the chained cleanup is `:97` | re-verified at HEAD — the paraphrase column is the anchor, not the line number |
| Planning-evidence sub-class: a pending marker | **DURABLE** — the whole `shared/planning/**` tree is served by `/views/planning` and is never redirected in v1 (M4) | M4 (leader-ruled; design.md §1.7 M4 correction) |

## Fold deltas vs revision 2 (architect fold, 2026-12-05)

| Revision 2 said | Now | Why |
|---|---|---|
| 16 bash-only writers | **13 bash-only writers** + **3 with NO write path at all** (maintenancer, project-manager, skill-keeper) | architecture-recommendation.md F2 (every `agents/<name>/meta.json` allow/deny list parsed) |
| Two sealed-prompt ceremonies | **ONE ceremony** covering all three edit items | leader L7 |
| `read_file` shadows by PRESENCE | Shadows by **NEWER** (`st_mtime_ns`); tie ⇒ mirror + `shadow_tie` log | architecture-recommendation.md §7 (supersedes design.md §2.6.1 / D-6) |
| Flat `.ephemeral` allowlist | Contextual (sibling of `.agents`) + mirror sub-budget | architecture-recommendation.md §7 |

## Fold deltas vs revision 3 (review cycle 1, 2026-12-05)

| Revision 3 said | Now | Why |
|---|---|---|
| The CG-3 ownership split was implied, not stated | The header states the split explicitly: this lane delivers the regex widening + the guideline text + the prompt-notes TEXT + ONE ceremony REQUEST; the prompt-versioning lane applies the `agents/**` edits, the baseline regeneration, the seal re-pin and the DB approval | leader-ruled (decisions.md §2L.6) |
| The ceremony's edit list was `agents/giter/workflow.md:102` + the pre-merge credential obligation (2 items) | **THREE items** — `:102` (G2), `:188` (Step 3 `git pull` → fetch+merge), and the pre-merge credential obligation at `:96`; all three land in ONE prompt version, ONE baseline regeneration, ONE seal re-pin | M7(a) (decisions.md §2L.4; design.md §3.4 M7 block) |
| Row 4's G2 text was a paraphrase | Row 4's note is the leader's wording verbatim: "commit evidence that belongs in the repo (durable dated verdict `.md`, LESSONS, PACKS.md, planning `*.md`); bulk output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it; on a gate refusal RELOCATE with `mv` to the named mirror — never `rm` evidence." — plus a second, separate gate-wiring clause in the same prompt version | leader ruling (CG-3) |
| Rows 9–11 said planning evidence subdirs are ephemeral | **Planning is DURABLE in v1** (the whole `shared/planning/**` tree is served by `/views/planning` and never redirected); the ephemeral set is the NON-planning shapes, named explicitly in row 9 | M4 (leader-ruled; inventory.md canonical class list) |
| Every row's note was a draft paraphrase | Every prompt/skill row now carries a **FINAL, copy-pasteable one-liner** | leader ruling (CG-3 item 3) |
| No row covered the giter's Step 3 or the quiescence slot | Rows 32 and 33 added (`agents/giter/workflow.md:188` and `:96`) | M7(a) + the ceremony's 3-item edit list |
| No roster statement | Header carries the roster: 26 filesystem writers, 13 bash-only (named), 3 with no write path (named) | F2 (architecture-recommendation.md) |

## Fold deltas vs revision 4 (review cycle 2, 2026-12-05)

| Revision 4 said | Now | Why |
|---|---|---|
| The ceremony's three edit items were addressed by LINE NUMBER (`:102`, `:188`, `:96`) | Addressed by **ANCHOR TEXT** and applied **BOTTOM-UP** (order: Step 3 "git pull origin latest" → G2 CLEAN "commit evidence that belongs in the repo…" → the quiescence-slot insertion "ORDER: quiescence … happens BEFORE the merge"); today's positions `:188`/`:102`/`:96` are noted as secondary, because earlier edits shift later line numbers | O-6 (plan-review.md §"Delta re-review — cycle 1", optional #6) |
| Deliverable 1 named `:609` as a regex | `:609` is the TEST that exercises `CROSS_AGENT_PATH_RE` (`:239`); BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`) are named | O-5 (the reviewer's optional #5; `agentic`'s finding) |

*End of prompt-notes.md — wave 1, plan-creation worker, revision 5 (review cycle 2 fold). ONE file written; no code, no prompt edits, no git operations, no builds or tests.*
