# Phase 3 HANDOFF — prompt-notes + ONE sealed-prompt ceremony REQUEST (ephemeral-split)

**Status:** REQUEST ONLY — NOTHING APPLIED. The `agents/**` tree is SEALED; every edit below is delivered as TEXT for the prompt-versioning lane to apply through the DB prompt-versioning contract (human-session-only approval). This lane did not and will not write `agents/**`.
**From:** the Phase-3 docs lane — branch `feature/ephemeral-split`, guideline commit `c69c1230f` (on top of `9426da430`), 2026-12-07.
**To:** the prompt-versioning lane (applies the edits, the baseline regeneration, the seal re-pin and the DB approval).
**Sources (verbatim text below is quoted from these):** `.agents/shared/planning/ephemeral-split/prompt-notes.md` (rev 5 — rows 1–33, the FINAL one-liners), `.agents/shared/planning/ephemeral-split/t43-giter-premerge-leg-amendment.md` (Phase 4 — the exact pre-merge leg text), `guideline-plan.md` §3 (CG-3 lane split + the 3-item edit list), `design.md` §7.7/§9, `decisions.md` §2L.
**Ordering precondition — SATISFIED on this branch:** the prompt-section-reference-integrity regexes were widened FIRST (Phase 2 T2.7, commit `cb25bb0fa`): `CROSS_AGENT_PATH_RE` (`tests/unit/tools/test_prompt_section_reference_integrity.py:239`, exercised by the test at `:609`) and `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) both carry the `.ephemeral/` arm — BEFORE any prompt named `.ephemeral/`. The notes below may be applied without re-tripping the integrity check.

---

## 0. How to apply (binding mechanics)

1. **Address by ANCHOR TEXT, never by line number** — line numbers drift; the quoted anchor strings cannot. Today's positions in THIS worktree are recorded as secondary evidence: G2 CLEAN at `:102`, Step 3 at `:188`, Quiescence-invariant at `:96`, Chained-cleanup at `:97`, ORDER line at `:100` (the planning docs cited `:96` for the ORDER line at planning HEAD `6e27995e`; it has drifted to `:100` at `9426da430` — the anchor text governs, per the ceremony spec O-6).
2. **Apply BOTTOM-UP** so earlier edits never shift later targets: **(1) the Step-3 rewrite → (2) the G2 rewrite → (3) the pre-merge credential insertion.**
3. All three edits target `agents/giter/workflow.md` and land as **ONE prompt version** (leader L7) — ONE baseline regeneration, ONE seal re-pin, ONE DB approval. Never three separate ceremonies.
4. The sealed tree refuses direct writes: `daemon/tools/prompt_artifacts.py` `check_write` at `daemon/tools/filesystem.py:1985` (write_file) and `:2466` (edit_file). The applying lane goes through the prompt-versioning lane; no agent and no automated path writes `agents/<name>/<artifact>` directly.
5. Registration patch (b) — the policy-doc row — is **NOT** in this ceremony; it rides the Emperor's byte-budget bump (`[EMPEROR-DECISION]` #1).
6. If the seal mechanism cannot be located at application time: **STOP and escalate** — never edit the prompt artifact without the ceremony.

---

## 1. Ceremony Edit 1 — the Step-3 rewrite (M7(a); prompt-notes row 32)

**Target:** `agents/giter/workflow.md` — the landing sequence, the line reading `Step 3: git pull origin latest` (today at `:188`).

**BEFORE (verbatim, today `:188`):**
```
Step 3: git pull origin latest (update latest)
```

**AFTER (verbatim — the command is the plan-mandated form; the `(update latest)` tail is preserved from the current line):**
```
Step 3: git fetch origin latest && git merge --no-ff origin/latest (update latest)
```

**Accompanying note text (row 32, EXACT — rides the same prompt version):**
"Step 3 is `git fetch origin latest && git merge --no-ff origin/latest` — NOT `git pull`: the commit-intent guard REFUSES `git pull` in a checkout carrying a project `.agents/`/`.ephemeral/` root (a pull is a fetch+merge with an unknowable pre-state; the fetch gives the range check a deterministic `refs/remotes/origin/latest`)."

**Rationale (M7(a)):** a pull is a fetch+merge with an unknowable pre-state — the merge-family range check has no deterministic operand to classify. The `fetch` provides `refs/remotes/origin/latest`; the fetch+merge form is already the house landing pattern.

---

## 2. Ceremony Edit 2 — the Close Gate G2 rewrite (THE decisive policy line; prompt-notes row 4)

**Target:** `agents/giter/workflow.md` — Close Gate G2 CLEAN, the line containing `commit evidence that belongs in the repo (e.g. \`.agents/tester/RESULTS/*\`)` (today at `:102`). **Bulk evidence is RELOCATED to the mirror, NEVER `rm`'d.**

**BEFORE (verbatim, today `:102`):**
```
  G2 CLEAN — `git -C <path> status --porcelain` prints nothing. Untracked files were resolved before the merge (quiescence): commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`), discard your own scratch by explicit path; never `git clean`, never `--force`, never a post-merge commit to make this pass. Ignored files such as .venv do not count.
```

**AFTER (splice — the [NEW] segments are row 4's leader-ruled wording + the gate-wiring amendment, inserted at the anchor clause; every other clause of the line is preserved verbatim):**
```
  G2 CLEAN — `git -C <path> status --porcelain` prints nothing. Untracked files were resolved before the merge (quiescence): commit evidence that belongs in the repo (durable dated verdict `.md`, LESSONS, PACKS.md, planning `*.md`); bulk output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it; on a gate refusal RELOCATE with `mv` to the named mirror — never `rm` evidence. [NEW: row-4 wording replaces "(e.g. `.agents/tester/RESULTS/*`)"] The commit-intent guard is authoritative at COMMIT and refuses NEW/MODIFIED ephemeral-shaped files under `.agents/` (naming path + class + destination); `stage.sh` (exit 78) is authoritative at RELEASE; the Close Gate re-runs the same check for defence in depth. [NEW: gate-wiring amendment, second clause of the same prompt version] Own scratch is discarded by explicit path; never `git clean`, never `--force`, never a post-merge commit to make this pass. Ignored files such as .venv do not count.
```

**Plain-text AFTER for copy-paste (the `[NEW: …]` annotations removed):**
```
  G2 CLEAN — `git -C <path> status --porcelain` prints nothing. Untracked files were resolved before the merge (quiescence): commit evidence that belongs in the repo (durable dated verdict `.md`, LESSONS, PACKS.md, planning `*.md`); bulk output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it; on a gate refusal RELOCATE with `mv` to the named mirror — never `rm` evidence. The commit-intent guard is authoritative at COMMIT and refuses NEW/MODIFIED ephemeral-shaped files under `.agents/` (naming path + class + destination); `stage.sh` (exit 78) is authoritative at RELEASE; the Close Gate re-runs the same check for defence in depth. Own scratch is discarded by explicit path; never `git clean`, never `--force`, never a post-merge commit to make this pass. Ignored files such as .venv do not count.
```

**Row 4 register text (EXACT, for the prompt-version record):**
"commit evidence that belongs in the repo (durable dated verdict `.md`, LESSONS, PACKS.md, planning `*.md`); bulk output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it; on a gate refusal RELOCATE with `mv` to the named mirror — never `rm` evidence." — **GATE-WIRING AMENDMENT (same prompt version, second clause):** "the commit-intent guard is authoritative at COMMIT and refuses NEW/MODIFIED ephemeral-shaped files under `.agents/` (naming path + class + destination); `stage.sh` (exit 78) is authoritative at RELEASE; the Close Gate re-runs the same check for defence in depth."

---

## 3. Ceremony Edit 3 — the pre-merge credential obligation (prompt-notes row 33 + Phase-4 T4.3 amendment TEXT)

**Target:** `agents/giter/workflow.md` — the landing-order paragraph, INSERTED at the quiescence slot, immediately BEFORE the `merge --no-ff` verb.

**Anchor reconciliation (read before applying):** the ceremony edit list anchors the insertion on the line reading "ORDER: quiescence … happens BEFORE the merge" — that string resolves TODAY to `:100`, which sits INSIDE the Close Gate block (after the landing sequence — the wrong side of the merge). The Phase-4 amendment (t43) names the physical slot explicitly: "the landing-order paragraph (the 'Chained cleanup AFTER merge' line, currently `:97`) — ONE pre-merge obligation inserted BEFORE the `merge --no-ff` verb". **The reconciled slot satisfies both sources: INSERT as a new paragraph on its own line BETWEEN the "Quiescence invariant BEFORE merge…" line (today `:96`) and the "Chained cleanup AFTER merge…" line (today `:97`)** — i.e. at the quiescence point, immediately before the `merge --no-ff` verb. If the applying lane finds the anchors moved again, re-verify the slot semantically (the leg must run BEFORE any `merge --no-ff`), never positionally.

**BEFORE (verbatim anchor context, today `:96`–`:97`):**
```
Quiescence invariant BEFORE merge: NO merge until the worktree is CLEAN — WIP must be committed / stash-by-sha / discarded first. The merge IS the commit point.
Chained cleanup AFTER merge — ONE atomic sequence, no lingering between steps: merge --no-ff into latest -> push latest + the feature branch (explicit refspecs) -> Close Gate (below) -> remove worktree -> delete branch (upstream-judged -d, see the gate) -> delete_keys wt.claim.<slug> + wt.active.<branch>.<task-id> (one key per call, read-back {}) (branch-scoped only; a detached tree has none). "Continue working" after merge = craft a NEW worktree; NEVER resurrect the old one (stateless continuation).
```

**INSERT between those two lines (EXACT text from `t43-giter-premerge-leg-amendment.md`, Phase 4 — applied verbatim):**
```
**PRE-MERGE CREDENTIAL LEG (fail-closed)** — immediately BEFORE the `merge --no-ff` verb, in the LANE TREE (the worktree being merged, not `latest`), run the credential-literal scan pack:

`cd <lane-worktree> && timeout 900 env PYTHON_BIN=<canonical-venv>/bin/python bash test/packs/credential_literal_scan_test.sh`

(a worktree has no `.venv` ⇒ `PYTHON_BIN` is honoured; the canonical interpreter is the fallback; the pack locates the repo root from its own path). The pack is HERMETIC and read-only — no DB, no daemon, no network, no live secret source (the gate pins DIGESTS, never values).

The leg PASSES only on the pack's own `RESULT: PASS` line. On `RESULT: FAIL` **or** `RESULT: TIMEOUT` (exit 124) **or** any non-zero exit: REFUSE the merge — do not run `merge --no-ff`, do not push; report `pre-merge-credential: path=<path> rc=<rc> verdict=<FAIL|TIMEOUT>` and stop the landing sequence. The merge IS the commit point — a credential that reaches `latest` is unrecallable at the next stage, so this leg does not downgrade to a warning.

Scope (SE-1): this leg is the giter PRE-MERGE runner of the credential sweep — the pytest pack + this leg are the v1 runners, and NOTHING else. The stage-time credential sweep is a NAMED FOLLOW-UP, NOT part of this leg; the ONLY `stage.sh` change in the ephemeral-split lane is the Phase-7 `.ephemeral`-tracked exit-78 leak-gate leg.
```

**Row 33 register text (EXACT):**
"At the quiescence slot — worktree CLEAN, before `merge --no-ff` — run the credential pack in the lane tree: `test/packs/credential_literal_scan_test.sh`; the pre-merge credential obligation is part of the same prompt version as the G2 line and the Step-3 rewrite."

**Fallback (already ruled, restated):** if this ceremony has not landed when the ephemeral-split lane merges, the giter runs the pre-merge credential leg MANUALLY under the leader's dispatch (the script invocation above), and the release brief names the dependency.

---

## 4. The 31 one-line notes (prompt-notes.md rows, EXACT — one line each)

Register = all 33 rows of `prompt-notes.md` minus the 2 rows that are NOT `agents/**` prompt edits (row 7 — a runbook direct edit; row 16 — a `.gitignore` direct edit; both listed in §5 below with their exact text and disposition). Of the 31: rows **4, 32, 33** are the THREE ceremony edits detailed above; the remaining **28** are plain prompt-version one-liners. Every note names `.ephemeral/` deliberately; the integrity-regex precondition is already satisfied on this branch (commit `cb25bb0fa`).

- **Row 1 — `agents/tester/rule.md:16`** (prompt-versioning): "Writes to ephemeral-class paths under `.agents/` are redirected by the ephemeral router to the mirrored `.ephemeral/` path; the tool result carries `[ephemeral] <orig> → <mirrored>` (class + manifest version) — the committed path is not the on-disk destination."
- **Row 2 — `agents/tester/rule.md:21`** (prompt-versioning): "`.agents/tester/rules/` is durable and untouched by the redirect (unmatched ⇒ durable); only manifest-classified ephemeral shapes are redirected."
- **Row 3 — `agents/tester/workflow.md:37`** (prompt-versioning): "PACKS.md, LESSONS/ and the dated report are DURABLE; pack bulk output (`raw/`, `assets/`, `evidence/`, `<dated-run-dir>/`) goes to `.ephemeral/tester/RESULTS/<run>/` and the dated report LINKS to it — a path router cannot split a file, so never inline bulk in the report."
- **Row 4 — `agents/giter/workflow.md:102`** (prompt-versioning **+ the ONE sealed-baseline ceremony**): → **Ceremony Edit 2 above** (the G2 rewrite; the exact register text is quoted there).
- **Row 5 — `agents/giter/workflow.md:78-95`** (prompt-versioning): "A worktree carries its own `.agents/` and therefore its own `.ephemeral/` (per-checkout); removing the worktree at Close Gate loses its `.ephemeral/` content — do not rely on a lane's ephemeral artifacts surviving removal."
- **Row 6 — `agents/giter/workflow.md:113-117`** (prompt-versioning): "The release-lane stage tree is a REPOSITORY root of its own (a worktree root — the same `git rev-parse --show-toplevel` sense as the design's §2.2): its `.ephemeral/` is never staged (only the anchored `/.ephemeral/` leaf is ignored) and dies with the tree — do not treat its ephemeral content as a deliverable."
- **Row 8 — `agents/developer/workflow.md:44-48`** (prompt-versioning): "Your executors inherit `wt_path` and write under that worktree's `.agents/`; ephemeral-class writes are redirected to that worktree's `.ephemeral/` (filesystem tools report `[ephemeral]`, bash reports `[ephemeral-reconciled]`) — you still never commit."
- **Row 9 — `agents/planner/workflow.md:95`** (prompt-versioning): "Planning artifacts under `.agents/shared/planning/` are DURABLE in v1 (the whole tree is served by `/views/planning` and is never redirected); only the non-planning ephemeral shapes are redirected — `tester/RESULTS` bulk, `tester/EVIDENCE/`, harness `raw/`+`out/`, `coder/RESULTS/`, `devops/RESULTS/`, `worker/probes/`, `shared/working/`, `shared/handoff/`, `shared/ensemble-reviews/`, `reviewer/memory.md`, `*.log`, `*.junit.xml`, `coverage*`."
- **Row 10 — `agents/planner/skills-template/plan-creation.md:20`** (prompt-versioning, skill file): "Output stays at `.agents/shared/planning/<feature-name>/` — planning artifacts are DURABLE (the served planning tree is never redirected), so plan evidence there stays committed in v1; the router does not relocate it."
- **Row 11 — `agents/planner/skills-template/plan-creation.md:38`** (prompt-versioning, skill file): "Output to `.agents/shared/planning/<feature-name>/` — durable; the ephemeral router does not relocate planning artifacts."
- **Row 12 — `agents/tester/skills-template/test-pack-execution.md:14`** (prompt-versioning, skill file): "Pack registration lives under `tests/packs/` (tracked); pack bulk output written under `.agents/tester/RESULTS/` is redirected to `.ephemeral/tester/RESULTS/<run>/` — register the pack, not its bulk output."
- **Row 13 — `agents/tester/skills-template/test-pack-execution.md:27`** (prompt-versioning, skill file): "`PACKS.md` is durable (`.agents/tester/PACKS.md`); pack bulk output is ephemeral — a pack's registration is committed, its run output is not."
- **Row 14 — `agents/tester/skills-template/test-pack-execution.md:66`** (prompt-versioning, skill file): "Seed the canary under `.agents/tester/RESULTS/`, assert the gate goes RED naming path + class, then remove that one canary (scoped delete, never `rm -rf`); the verdict itself is the durable dated report and the bulk lives in the run dir it links to."
- **Row 15 — `agents/doc-writer/workflow.md:16`** (prompt-versioning): "A deliverable under `.agents/...` is redirected only if its path matches an ephemeral class; planning and docs deliverables are durable — the `[ephemeral]` result line tells you which tree received the bytes."
- **Row 17 — `agents/tester/rule.md:83`** (prompt-versioning): "Put the ensure-validation status in the DATED REPORT (`.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`, durable); bulk probe output goes to `.ephemeral/tester/RESULTS/<run>/` and the report links to it."
- **Row 18 — `agents/tester/rule.md:93`** (prompt-versioning): "Coverage OUTPUT (per-run coverage artifacts) is ephemeral and lands under `.ephemeral/`; the durable coverage artifact is COVERAGE.md — which does not exist in the tree yet (creating it is a separate decision, not a side effect of the redirect)."
- **Row 19 — `agents/tester/rule.md:119`** (prompt-versioning): "Of that list, `RESULTS/` splits BY SHAPE: the direct dated report `<YYYY-MM-DD>-<slug>.md` is durable and stays committed; `raw/`, `assets/`, `evidence/` and `<dated-run-dir>/` are ephemeral and are redirected to `.ephemeral/tester/RESULTS/<run>/`. The other named docs are durable."
- **Row 20 — `agents/tester/rule.md:121`** (prompt-versioning): "Keep the `RESULTS/YYYY-MM-DD-*.md` naming — the dated report is the durable receipt; name bulk artefacts so they land under a dated run dir or `raw/`/`assets/`/`evidence/` (ephemeral) and link them from the report."
- **Row 21 — `agents/tester/workflow.md:331`** (prompt-versioning): "The ensure-validation report is a DURABLE direct dated report — it stays under `.agents/tester/RESULTS/`; attach bulk under `.ephemeral/tester/RESULTS/<run>/` and link it; do not inline bulk into the report."
- **Row 22 — `agents/tester/workflow.md:673`** (prompt-versioning): "Link to the durable dated report; the linked bulk lives in the run dir under `.ephemeral/tester/RESULTS/<run>/` — a report that inlines bulk instead of linking is a prompt-discipline violation."
- **Row 23 — `agents/tester/workflow.md:724`** (prompt-versioning): "Keep writing the comprehensive report to `.agents/tester/RESULTS/[date]-[test-name].md` — it is durable; put the comprehensive RUN OUTPUT in `.ephemeral/tester/RESULTS/<run>/` and link it from the report (a path router cannot split a file)."
- **Row 24 — `agents/approver/rule.md:13`** (prompt-versioning): "`.agents/approver/` is a DURABLE class — your tracking files and memory files stay committed; if you write through bash, ephemeral-class output is relocated to `.ephemeral/` and reported as `[ephemeral-reconciled]`."
- **Row 25 — `agents/approver/rule.md:42`/`:43`** (prompt-versioning): "Tracking updates are durable verdicts — they stay committed and are never redirected; write them to the tracked path, and know that the commit-intent guard refuses a commit that carries ephemeral-shaped files."
- **Row 26 — `agents/approver/tools_note.md:46`** (prompt-versioning): "Both tools are subject to the split: `write_file`/`edit_file` on an ephemeral-class path is redirected to `.ephemeral/` (`[ephemeral]` line); a bash write of an ephemeral-class file is relocated and reported as `[ephemeral-reconciled]`."
- **Row 27 — `agents/sonic-tester/rule.md:39`** (prompt-versioning): "The sonic dated report (`sonic-<task-id>-results.md`) is a DURABLE direct report — it stays committed; its bulk belongs in `.ephemeral/tester/RESULTS/<run>/`, linked from the report."
- **Row 28 — `agents/coder/soul.md:75`** (prompt-versioning): "`write_file`/`edit_file` on an ephemeral-class path is redirected to the mirrored `.ephemeral/` path and the `[ephemeral]` result line names the real destination; source code is outside the vocabulary (durable)."
- **Row 29 — `agents/coder/soul.md:124` + `agents/coder/workflow.md:65`** (prompt-versioning): "Coder scope is SOURCE CODE (durable); `.agents/coder/RESULTS/**` is an ephemeral class that exists in the tree without a prompt instruction — do not write coder result documents there; put run output under `.ephemeral/coder/RESULTS/` or report it in your final message."
- **Row 30 — `agents/reviewer/rule.md:73`** (prompt-versioning): "`.agents/reviewer/memories/` is ABSENT from the tree today and `.agents/reviewer/memory.md` is ephemeral; `.agents/reviewer/RESULTS/<YYYY-MM-DD>-<slug>.md` is the DURABLE dated report and reviewer bulk belongs under `.ephemeral/reviewer/`."
- **Row 31 — *(no prompt site today)* planning-evidence subdirs** (Phase 3, architect — gap record, not a prompt edit): "CONVENTION GAP (recorded, not a note): no agent prompt today instructs where plan evidence goes; in v1 the whole `shared/planning/` tree is DURABLE (served by `/views/planning`, never redirected), so plan evidence stays committed — only the non-planning ephemeral shapes are redirected. Which agent writes plan evidence is the architect's call — flagged rather than invented."
- **Row 32 — `agents/giter/workflow.md:188`** (prompt-versioning **+ the ONE sealed-baseline ceremony**): → **Ceremony Edit 1 above** (the Step-3 rewrite; the exact register text is quoted there).
- **Row 33 — `agents/giter/workflow.md` quiescence slot** (prompt-versioning **+ the ONE sealed-baseline ceremony**): → **Ceremony Edit 3 above** (the pre-merge credential insertion; the exact register text and the reconciled slot are given there).

---

## 5. Rows EXCLUDED from this handoff's `agents/**` scope (completeness — exact text + disposition)

- **Row 7 — `docs/runbooks/upgrade-drills.md:36`** — NOT an `agents/**` edit; lane: direct edit to the runbook (not a prompt artifact). Exact text: "The DR-0 record stays at `.agents/tester/RESULTS/<date>-<slug>.md` — the direct dated report IS the durable receipt class; drill bulk goes to the run dir under `.ephemeral/tester/RESULTS/<run>/` and the report links to it, so 'RESULTS-only' now means durable shapes only." This handoff neither applies nor schedules it; it remains with its named lane.
- **Row 16 — `.gitignore:68`** — NOT an `agents/**` edit; lane: direct edit to `.gitignore` (code/config lane, not prompt-versioning). Exact text: "OUT OF SCOPE (A4): the legacy repo-root `RESULTS/` (3 committed files, 2026-06) stays where it is — no history rewrite, no moves; the new rule is the anchored `/.ephemeral/` leaf only, and `.gitignore:95-96`'s tight-leaf ruling is honored." The anchored `/.ephemeral/` leaf itself ALREADY landed in this lane (commit `ebf87dde2`); row 16 records the legacy-path disposition only.

---

## 6. ⭐ CEREMONY REQUEST — ONE baseline regeneration + ONE seal re-pin (together-or-HARD-RED)

> **REQUEST to the prompt-versioning lane:** execute ONE sealed-prompt ceremony for `agents/giter/workflow.md` covering **BOTH the G2 rewrite (Ceremony Edit 2) AND the pre-merge credential obligation (Ceremony Edit 3)** — plus the Step-3 `git pull` → `git fetch origin latest && git merge --no-ff origin/latest` rewrite (Ceremony Edit 1), which rides the SAME single prompt version (leader L7: "The single prompt-version covers BOTH the G2-line rewrite (row 4) AND the Step-3 `pull` rewrite (row 32) AND the pre-merge credential obligation (row 33) — ONE baseline regeneration + ONE seal re-pin, not three.").
>
> **Mechanism (exact, per `design.md` §7.7 / t43):**
> 1. Apply the three edits BOTTOM-UP (Edit 1 Step-3 → Edit 2 G2 → Edit 3 insertion) as ONE prompt-version change, approved in a human session (DB approval lane `agent-prompt-versioning`). Address by ANCHOR TEXT; never by line number.
> 2. Regenerate the baseline: `python3 scripts/protection/generate_prompt_artifact_baseline.py` — rewrites `agents/.prompt-artifacts.sha256`.
> 3. Re-pin the seal: update the `agents/giter/workflow.md` row of `SEALED_SHA_BASELINES` (`tests/test_chart_image_delivery_e2e.py:1425`) to the NEW **content-sha256** (content hash, not commit sha) of the edited file.
> 4. **Together-or-HARD-RED:** the manifest row (`agents/.prompt-artifacts.sha256`) and the seal row (`SEALED_SHA_BASELINES`) move TOGETHER in the SAME act — regenerating one without the other (or editing the file without both) leaves the 0-stale gate a **HARD RED** (house rule, design §7.7; t43: "the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED").
> 5. Verify: `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree <dir>` — exit 0 = clean/absent, 1 = drift.
>
> **Stop-condition:** if the seal mechanism cannot be located at application time — STOP and escalate; do not edit the prompt artifact without the ceremony.
> **NOT in this ceremony:** registration patch (b) (the policy-doc row) — it rides the Emperor's byte-budget bump (`[EMPEROR-DECISION]` #1); the `agents/**` notes of §4 above may be applied as their own prompt-version drafts (lane: prompt-versioning) and need no ceremony unless they touch a SEALED, BASELINED file.

---

## 7. Count reconciliation

33 register rows = **3 ceremony rows** (4, 32, 33 — detailed in §1–§3) + **28 plain one-liners** (§4) + **2 non-`agents/**` rows** (7 runbook, 16 `.gitignore` — §5). "The 31 notes" = 33 − 2 non-`agents/**` rows = the 31 prompt-lane notes carried in §4 (3 ceremony + 28 plain).

*End of phase3-prompt-notes-handoff.md — Phase-3 docs lane, 2026-12-07. TEXT ONLY; no `agents/**` edit applied; no version bump, no tag, no stage, no push, no promote.*
