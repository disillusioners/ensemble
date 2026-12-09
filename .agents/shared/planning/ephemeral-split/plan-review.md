# Plan Review — "ephemeral-split" (BIG scope)

**Date:** 2026-12-05 · **Reviewer:** reviewer v2 (controller) · **Mode:** 🔴 Deep-Review — governor council, `plan-review` skill
**Target:** `.agents/shared/planning/ephemeral-split/` — 9 docs (~4,900L), UNTRACKED, in worktree `/home/nea/ensemble-src-wt-ephemeral-split` (branch `feature/ephemeral-split`, HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71` = origin/latest)
**Council:** governor `5f696041-d2c6-48a8-a559-d05ca6ed1ce8` (`review-council-ephemeral-split`); councilors `agentic` (86 tool messages) and `coding` (73+); 2 rounds; read-only (`bash`/`read_file` only — no write/edit tools, no children, no git observed)

---

## VERDICT: 🔴 CRITICAL GAPS

Withhold sign-off until the must-fix list below lands in the docs. Every item is a **doc edit — no redesign**; both councilors judge the architecture sound and the core mechanisms buildable.

**Council label disagreement, surfaced:** `agentic` → CRITICAL GAPS (7). `coding` → APPROVED-WITH-NOTES — but after cross-check `coding` itself confirmed CG-2 and CG-6 as new critical gaps and agreed CG-1/CG-5 are real; its label did not move with its findings. On substance the council converged: **six items both confirm as must-fix**, plus two the governor ruled must-fix (M6, M7). The reviewer concurs with CRITICAL GAPS.

**One line:** the plan is evidence-rich and buildable, but plan-overview T2.1 puts the router in the wrong place, Phase 5 as sequenced turns the strict executor-family census red and breaks the plan's own "net-new reds = 0" bar, outcome (c) is overclaimed (all three real historical exposures sit in durable-class files the split leaves in git), and the `/views/planning` screenshot redirect has no recorded decision.

---

## Open questions needing a LEADER ruling

| Item | Question | Recommendation |
|---|---|---|
| **[EMPEROR-DECISION]** | `ephemeral-dir` byte budget | Keep 0 / measure-only; ask for a number only after the janitor can measure (OI-11: `census_read_is_complete` False ⇒ whole pass exit-3 NO-OP ⇒ nothing measured ⇒ acceptance (f) unmeetable) |
| **[EMPEROR-DECISION, NEW]** | A3 write-time credential refusal | Keep deferred, but tell the Emperor plainly that the split alone does not stop the incident class (M3) |
| **[PENDING-SIBLING-CONFIRM] S1** | Registration verdict blocks reclaim | Verify the verdict by read in a fixture before Phase 5; override is inert under measure-only (`disk_reclaim_eligibility.py:1694-1697`) |
| S2 | Liveness scope | Accept (unmarked ⇒ never reclaimed) |
| S3 | Oldest-first | Accept; document that `select_by_bytes` skips non-fitting entries (`:1586-1591`, `:1609`) |
| S4 | Append to `disk-events.json` | Accept |
| S5 | No census reader | Measure proceeds with ownership UNKNOWN; exit 3 only for apply |
| S6 | Exit 3 | Accept |
| S7 | In-place edit, `byte_budget` stays 0 | Accept; land with the module (M2) |
| **NEW — Phase-3 prompt-edit lane/owner (CG-3)** | Who edits `agents/**` | This lane delivers regex + guideline + notes TEXT + one ceremony request; `agents/**` edits in the prompt-versioning lane; BC-2 visible-skip until the ceremony lands |
| **NEW — `git pull` / merge-family operands (M7)** | Giter's sealed Step 3 is refused as written | Refuse `pull` with the fix line `git fetch origin latest && git merge --no-ff origin/latest`, folded into the ONE ceremony |
| **NEW — settled-index rule scope (SE-2)** | Daemon-wide vs pathspec-scoped | Accept daemon-wide in writing, or scope to `-A` / `.` / literal pathspecs |
| **NEW — served `pixels/` + `screenshots/` (M4)** | `/views/planning` 404 after redirect | Reclassify durable in manifest v1 (smallest fix) |
| **NEW — registration patch (b) applier** | Who lands the `executability` kwarg fix | Route with the ceremony or a later prompt version; non-blocking |
| **NEW — release slot** | v0.32.26 / v0.32.27 taken | Resolve at push time (≥ v0.32.28) |
| Q-A (architect) | Bash scanner reuse | Extract `_scan_segments` into a shared module |
| Q-B (leader) | Executor-family merge conflict | Combine both sets, re-pin once |
| Q-C (architect) | Checkout without `.agents/` | Fail-closed refuse, redirect no-op |
| Q-D (architect) | Walk-root union | Defer to v1.1 |
| Q-I (architect) | Scoped grep stale anchoring | Out of scope; pre-existing hazard (POK `skill-scope-01-anchor-is-stale-tree`) |

---

## Findings — Critical gaps (must-fix before the approver signs)

| # | Agree | Doc § | Gap | Evidence read (file:line) | Fix |
|---|---|---|---|---|---|
| **M1** Router placement | ✅ both | plan-overview.md:33, :112 (T2.1) vs guideline-plan.md:28, design §2.3 | Overview says "implement the router in `_resolve_within_workdir`" — a resolver shared with reads, no read/write discriminator; absolute glob/grep roots bypass it | `daemon/tools/filesystem.py:909-959` (resolver); write_file `:1978`, edit_file `:2458`, read_file `:1440`, list_directory `:1349`; glob `:1537` / grep `:2190` via `_resolve_search_root` `:979` (abs bypass `:1026-1027`); scoped branch `:935`; precedent `daemon/tools/prompt_artifacts.py:18-19` ("a resolver-INTERNAL guard would fire on reads"); `check_write` `:1985`/`:2466` | Rewrite T2.1: post-resolve hooks at the two write call sites (`:1978→:1985`, `:2458→:2466`); the resolver stays resolution/boundary only. design §2.3 placement is the correct one — the overview contradicts it |
| **M2** Executor-family sequencing | ✅ both | plan-overview Phase 5 T5.1/T5.4, Phase 6 exit; test-strategy V-13, §2.11 | T5.1 creates `scripts/maintenance/disk_class_ephemeral.py`; T5.4 defers the executor-family declarations to "merge-second" ⇒ strict census goes RED ⇒ "net-new reds = 0" unattainable | `tests/unit/test_disk_executor_family_declaration.py:103-113`; `scripts/upgrade/executor_family.sh:146-155` | Land (c) + stamp re-pin atomically with T5.1 in-branch. Do **not** scope the test to skip undeclared files (`coding`'s alternative) — that weakens a detector to fit a sequencing defect |
| **M3** Outcome (c) overclaimed | ✅ both | design.md:1087 (closing statement 3); plan-overview.md:11 framing, §2(c) | Router/guard classify PATHS, not VALUES; all three historical exposure files are durable-class under manifest v1 ⇒ the split would have prevented none of them | inventory.md:349 (`tester/RESULTS/<YYYY-MM-DD>-*.md` → durable), :368 (`shared/planning/*/*.md` → durable); design §1.6/§1.7 keep dated result docs committed; §3.4; §6.4 (write-time refusal deferred) | Reword `:1087` + §2(c): the split shrinks the diff and moves bulk out of git; VALUE protection = sweep runners (T4.3) at test/pre-merge/stage only. Tell the Emperor plainly; ask whether A3 enters scope |
| **M4** Dropped live_views finding | ✅ both | inventory §A.5/§D.5; design §1.7 | `shared/planning/*/{pixels,screenshots,…}/**` classified ephemeral, but `/views/planning` serves only the committed tree ⇒ redirected screenshots 404; marked "planner's call" twice, never picked up | `daemon/config.py:5594-5639`; `daemon/services/live_views.py:64-66`, `:1099-1100`, `:1141`; 0 hits for `live_views` in design/decisions/overview/test-strategy | Decide: reclassify served subdirs durable in v1 (smallest), or add an `.ephemeral` fallback root (scope growth), or state the limitation in the guideline |
| **M5** Kill-switch test name | ✅ both | test-strategy.md:230, :422, :436 | `test_no_value_yields_report_only` reads as the struck defect (name appears only in test-strategy; plan-overview.md:21 names no test) | Body asserts the invariant; M-GUARD-3 mutation | Rename at all three sites, e.g. `test_no_value_of_switch_yields_report_only_gate`, docstring "for every value the gate is ENFORCING" |
| **M6** Merge-range pathspec | ⚠️ `agentic` critical / `coding` minor — **ruled must-fix** | design.md:410, guideline-plan.md:107, test-strategy.md:135/:393, architecture-recommendation.md:83 | `-- .agents/` can never return `.ephemeral/**` ⇒ hard rule #25 has no input at the pre-origin point; docs disagree (plan-overview.md:102 has no limiter); the guard's index/untracked legs specify no pathspec and the only enumerations shown are `-- .agents/` (architecture-recommendation.md:117, test-strategy.md:219) | `TestMergeFamilyRangeCheck`: 5 tests, none with a `.ephemeral` path | Drop the limiter (or `-- .agents/ .ephemeral/`); specify the index/untracked legs without it; add `test_merge_range_with_ephemeral_first_segment_is_refused`; allow `D` status. *`coding`'s defense ("gitignored, so tracked files cannot exist in a merge") is exactly the trap the plan's own L2 leg (F5: 40 tracked despite an ignore rule) exists for* |
| **M7** `git pull` + settled-index scope | ⚠️ ruling needed | architect §1.2 hole 9; design §3.4; guideline-plan.md:107 | `pull` IS in the merge-family list (both confirmed) and the giter's sealed Step 3 runs `git pull origin latest` on every landing. Dispute: operand resolvable pre-spawn (`coding`: durable-only range proceeds per T1.4) or unknowable until the pull's own fetch (`agentic`: refused). Separately: the settled-index rule is unconditional and daemon-wide — absent from the §7.2 risk list | `agents/giter/workflow.md:188` (Step 3), `:97`, `:131-132`; 8 `git pull` + 12 `git add -A`/`.` refs across `agents/**/*.md` | Ruling table: refuse `pull` with fix line `git fetch origin latest && git merge --no-ff origin/latest` folded into the ONE ceremony, or pre-resolve against `refs/remotes/…`; state the settled-index scope; leader acknowledges in writing |
| **M8** Classifier module API | ✅ both (spec refinement) | design.md:670-689; plan-overview.md:140-141; test-strategy §2.12 | Parity test **exists** (`coding` retracted "no parity test") but the plan is SILENT on: `repo_root` parameter (REPO_ROOT is module-level, derived from the test file's location), the control test's `tracked_files` monkeypatch retarget, public function names | `tests/unit/test_credential_literal_scan.py:138` (REPO_ROOT), `:164-177` (nine plain tuples), `:545-554` (tracked_files), `:557-588` (scan_tree), `:1311` (control monkeypatch); test-strategy.md:349-355 (parity leg `:351`, import leg `:352`) | Add to design §6: API names + `repo_root` param + retarget instruction; keep TOKEN parts-assembled (`:148`); disclose that the pinned digest (`:156-158`) moves into shipped code |

### Must-add, lower severity (both councilors)

- **`.gitignore` rule committed and on the integration tip before any T2.x** — exit criterion absent (plan-overview.md:105/:99; design.md:372/:747/:794; matrix `:192-195`). Warning-level: an uncommitted rule still ignores in-lane, and the L2 leg catches a tracked `.ephemeral` — but deliverable 7 ("no window where a secret reaches the committed tree") needs the explicit ordering proof.
- **`pending: true`** used at 10+ sites (design.md:135-140, :146, :510, :1053, :1078, :1150, :1263; architecture-recommendation.md:301; inventory.md:249; pinned test-strategy.md:269) but **absent from the §1.5 manifest schema** (design.md:103).
- **Kill-switch empty string** — `coding` reads `""` as garbage (guideline-plan.md:40-54); `agentic` finds no exact-match / strip / empty-string statement in any of the nine docs (design.md:936-940; test-strategy.md:38, :221-233). Add an explicit row.

---

## Disagreement left standing — CG-3 (Phase-3 prompt-edit ownership)

- `agentic`: plan-overview T3.2/T3.3 lists `agents/*` notes + `agents/giter/workflow.md` + `agents/.prompt-artifacts.sha256` as edits **in this lane**; prompt-notes says the tree "is never edited by a worker"; test-strategy leg BC-2 asserts a ceremony record only a human lane can produce (`filesystem.py:1985`/`:2466`; `prompt_artifacts.py:11-19`).
- `coding`: "Disagree with CG-3 as a critical gap. The plan is consistent: Phase 3 applies the drafts via the prompt-versioning lane and the ONE sealed ceremony (T3.3)."
- **Governor judgment (reviewer concurs):** unresolved on the text; the action is identical under both readings — make T3.2/T3.3 state what this lane delivers (regex, guideline, notes TEXT, one ceremony request) vs what lands in the prompt-versioning lane (`agents/**` edits, baseline regen, seal re-pin, DB approval), and move BC-2 to visible-skip until the ceremony lands. No second council round was run; it would not change the recommendation.

---

## Findings — Optional improvements (selected; full lists in the councilor reports)

- plan-overview T5.1 sibling anchors are stale (cites `:1448`, `:983`, `:1091`…; actual `:1653`, `:1122`, `:1230`, `:1383`, `:1394`, `:1552`, `:1586`, `:2040`) → point to decisions §2K.
- Registration patch (a): `executability=NOT_EXECUTABLE,` **duplicates the kwarg** at `disk_class_budget.py:394` (SyntaxError as written); `needs` cites `:391-392` (the row's own guard).
- `write_file(append=True)` has no COW seed rule; seeding via `_atomic_write_bytes` needs `mkdir(parents=True)` on a fresh mirror.
- F-21(b) sha pin goes RED at stage after the Phase-7 merge → pin constructs instead.
- ~16 carried mutation rows undefined; M-ALLOW-1 / M-LCA-1 / M-PROMPT-1 referenced in §7, absent from §4.
- V-13 vs F-17 / note (5) conflict.
- OI-11 `census_read_is_complete` False ⇒ whole pass exit-3 NO-OP ⇒ with no reader nothing is measured ⇒ acceptance (f) unmeetable (see open questions).
- live-marker 9 vs 8 count mismatch; `evidence/*` vs `evidence/**` (74 nested files → unmatched ⇒ durable under `evidence/*`).
- design §3.4 "WARNING" paragraph vs table "REFUSE".
- **`CROSS_AGENT_PATH_RE`** (`test_prompt_section_reference_integrity.py:239`, test `:609`) lacks an operational-path exclusion — widen BOTH regexes before any prompt edit (deliverable gate: regex widened BEFORE any prompt names `.ephemeral/`).
- Kill-switch: state "exactly `0` ⇒ OFF; all else ⇒ ON + ERROR", name the boot read site, say what the tripwire emits at `0`.
- `gen_tool_usage_allowlists.py:12` is a docstring; `--out` is required (`:369`, `:390-392`); the committed snapshot (`stage.sh:506-509`) → EXEMPT.
- Shadow-by-NEWER `st_mtime_ns` tie-break → prefer mirror + `shadow_tie` log.
- Refusal text must say REFUSED + "mv, do NOT rm".
- `byte_budget` governance: pin `== 0` via tripwire until the Emperor rules.
- No single AFTER number → state that limitation in §8.3. *[cite refreshed at closing: the section is now §8.6 — renumbered at the approver-002 fold]*
- Consolidate the 31 prompt notes (R7).

---

## Findings — Scope expansion (flag for acknowledgement)

- **SE-1** Classifier into `daemon/services/` + stage-time sweep in `stage.sh` (+~54 s, new stage failure mode) + giter pre-merge ceremony. Deliverable 6 asks only *whether* the gate scans `.ephemeral/`; the plan elsewhere insists on zero `stage.sh` change.
- **SE-2** Commit-intent guard as daemon-wide git policy (every project / agent, including repos without `.agents/`).
- **SE-3** Read-side + walk engine (shadow by mtime, listing union, contextual hidden-dir rule, `stopped_reason`) — the substrate from the 2026-09-23 16 GB walk incident (`filesystem.py:1191-1197`).
- **SE-4** Janitor / executor growth — within deliverable 5; measure-only keeps the risk low.

## Findings — Scope drops

- Outcome (c) softened without qualifying the statement (M3).
- live_views finding never picked up (M4).
- Deliverable 8's "after" is behavioral, not a number — honest, but unstated as a limitation.

---

## Five feasibility spot-checks (file:line the councilors actually read)

**(1) Bash-seam commit-intent guard — CONDITIONAL (both).**
Pre-spawn seams exist before any commit lands: `daemon/tools/bash.py:1505-1524` (exec `:1506` / shell `:1516`, after env assembly `:1472-1481`); `proc_run` in `daemon/tools/proc_tools.py` (def `:2593`; spawn `:1719-1739` / `:2633-2651`; guard site `:2632-2647`, fail-open today); `service_start` `daemon/tools/service_tools.py:200`, `:257-263` → `service_spawner.py:196-205` (no command guard in that track); `doc_commit_service.py` allowlist `:88-91`, denylist `:98-104`, add `:422`, `commit --only` `:444`, subprocess `:472-480`. Range check works for `merge --no-ff <rev>`; **not** for `pull` (M7); as specified it cannot see `.ephemeral/**` (M6). The scanner to reuse is private (`_systemctl_guard.py:180-196`, `_scan_segments` `:839`, `_scan` `:950`) → Q-A before Phase 1. The settled-index justification holds, but it is unconditional (SE-2).

**(2) `_resolve_within_workdir` hook — overview claim FALSE; design placement FEASIBLE (both).**
`filesystem.py:909-959`; callers `:1978`/`:2458`/`:1440`/`:1349`; glob `:1537` & grep `:2190` via `_resolve_search_root` `:979` (relative-only delegation `:1026-1027`); scoped branch `:935`. design §2.3 hooks verified against `check_write` `:1985`/`:2466`, mkdir `:1991`, lock `:1997`, atomic writers `:1819`/`:1875`.

**(3) Classifier move — FEASIBLE with conditions (both).**
`PINNED_NET_SHAPES` `:164-177` (nine plain tuples); `scan_tree` `:557-588`; `tracked_files` `:545-554`; `REPO_ROOT` `:138` (location-derived → needs a parameter); TOKEN parts `:148`; digest `:156-158` → shipped code (disclose); control monkeypatch `:1311` → retarget; parity test test-strategy.md:349-355 + plan-overview.md:140.

**(4) Janitor reuse + reserved row — FEASIBLE (both).**
`decide_reclaim_eligibility` `disk_reclaim_eligibility.py:1653-1663`; registration blocker `:1694-1697` (any verdict ≠ NOT_REGISTERED blocks — confirms S1's override is needed); D4 `:1699-1700`; unpushed `:1728-1735`; `select_by_bytes` `:1586-1591` (largest-first `:1609`, skips non-fitting); `max_descendant_mtime` `:2040`; `evaluate_liveness` `:1122`; `evaluate_lane_ownership` `:1230`; `census_read_is_complete` `:1383`; `compute_ceiling_budget` `:1552`. `disk_class_budget.py`: `BudgetEntry` `:222` (`executability` `:232`); reserved row `:386-399` (`class_key` `:387`, NOT_EXECUTABLE `:394`); `LANE_OWNED_CLASSES` `:428`; `entry_for` `:437`. No sibling test pins the wording (`test_resource_threshold_response_revision.py:48`, `:258`, `:277`, `:280-298`) → the in-place edit is safe.

**(5) Kill-switch value space — FEASIBLE; no value reaches report-only (both), given exact-match parsing.**
unset ⇒ ON enforcing · `"1"` ⇒ ON · `"0"` ⇒ router + reconciler OFF, gate STILL ENFORCING + ERROR + health `ephemeral_redirect:"off"` · garbage (`yes`, `off`, `false`, `" 0"`, `00`) ⇒ ON + ERROR · `""` — **disputed** (see must-add). The bash `env` overlay is not a channel (`bash.py:1379-1387`). Every degradation row is REFUSE.

---

## Not verified (carried from the plan; no git permitted in this review)

- The 40 tracked `test-results/` files (F5 trap), taken slots v0.32.26/27, the HEAD sha, baseline totals, commit `001aa21e3` — accepted from the plan text.
- `resolve_registration` / `evaluate_lane_ownership` bodies — grep-only, not read.
- PyInstaller packaging / import cost for the moved classifier.
- External CI for the credential pack.
- `daemon/api.py:7175` carries the endpoint, not yet the field.

These are NOT findings; they are the boundary of what this review proved. Any of them may move a severity once checked.

---

## Summary a non-author can act on

The ephemeral-split plan is evidence-rich and its core mechanisms are buildable — a post-resolve router at the two write sites, a fail-closed commit guard with no report-only state, an anchored `/.ephemeral/` rule with a standing `git ls-files` leg, and a measure-only janitor that edits the sibling's reserved row in place — but it is **not ready for the approver**: both councilors confirm that plan-overview T2.1 puts the router in the wrong place (the shared resolver), that Phase 5 as sequenced turns the strict executor-family census red and breaks the plan's own "net-new reds = 0" bar, that outcome (c) is overclaimed because the three real historical exposures all sit in durable-class files the split leaves in git, and that redirecting planning screenshots breaks `/views/planning` with no decision recorded. Fix those four in the docs, rule on `git pull` and the daemon-wide settled-index scope (the giter's sealed Step 3 is refused as written), drop the `-- .agents/` limiter from the merge-range check, rename the kill-switch test, specify the classifier module's `repo_root` parameter, add the commit-before-router exit criterion, and add `pending` to the manifest schema — then run the stale-anchor pointer pass (use decisions §2K) and the optional items as notes. Flag SE-1 to SE-3 for the Emperor's acknowledgement, and tell him plainly that value-level secret protection comes from the credential sweep, not from the split.

---

## Provenance

- Council convened by reviewer v2 via `convene_council_with_skill` (councilor_agent_id `worker`, councilor_skill `plan-review`, max 4 → governor ran 2 councilors, 2 rounds, both `completed`).
- Read-only conduct attested: `bash`/`read_file` only; no write/edit tools; no children spawned; no git.
- Governor filed one nest anomaly (`c7e4b302`): `shared_meta_kv` `set_kv` fails on large result payloads — compact records used. Not a plan finding.
- Review artifact: this file only. No other doc, worktree, stage tree, live install, or prompt was touched.

---

## Delta re-review — cycle 1

**Date:** 2026-12-05 · **Mode:** 🔴 Deep-Review — fresh governor council `4c001aef-f6e0-463d-bb14-aa2b93c6fd0a` (`review-council-ephemeral-split-c1`), councilors `agentic` + `coding`, Round 0 + one targeted Round 1 · **Target:** 10 docs / 5,745L at HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71` (unchanged) · **Standard applied:** the leader's rulings (M4 widened/accepted · M7 ruled · SE-1 partial · SE-3 minimized · kill-switch `""` · registration patches (a)(c) in-branch / (b) rides the Emperor · CG-3 split · code writers 2+2).

### VERDICT: 🔴 CRITICAL GAPS REMAIN — 5 criticals (all text edits, no redesign), 2 notable must-fix, 8 optional

The fold landed the substance — M1, M3, M5, M6 fully; M2's mechanism and M7's `pull` rule verified; M4's trade-off recorded honestly; 17/19 must-add items — but **five implementer-blocking or ruling-violating items survive, and three reconciliation rows certify fixes the text does not carry.**

**Verdict-label disagreement, surfaced:** `agentic` filed "APPROVED-WITH-NOTES — four CRITICAL gaps must close before the approver signs"; `coding` filed "CRITICAL GAPS REMAIN". Substance identical — *not signable as-is*. Governor adopted CRITICAL GAPS REMAIN (`agentic` itself upgraded CG-4 to 🔴 in Round 1; CG-1 is a `SyntaxError` if applied verbatim; CG-3 violates the leader's explicit one-voice condition; CG-5 is the leader's pre-judged must-add). Reviewer concurs.

### Open questions for the orchestrator

- **Q1 — Kill-switch `" 0"` parsing. Your ruling says "exact-match-after-strip"; the docs say it two ways.** `plan-overview.md:119` (T2.6) = exact-match, **no strip**; `design.md:1006` = after-strip **but** lists `" 0"` under garbage ⇒ ON+ERROR — only consistent under no-strip; `test-strategy.md:446`/`:635` same; the cycle-0 feasibility list (`plan-review.md:127`) also lists `" 0"` as garbage. Both councilors independently read no-strip as correct. **Reviewer recommendation: rule NO-STRIP** (exact match on the raw value; "exactly `0` ⇒ OFF; all else ⇒ ON + ERROR") — three independent reads converge, it is the stricter posture for the redirect, a stray space yields ON + ERROR (loud, not silent), and it needs fewer edits (`design.md:1006` + `test-strategy.md:446`/`:635`). **If you hold to after-strip:** cycle 2 instead fixes `plan-overview.md:119` and removes `" 0"` from the garbage lists (`design.md:1006`, `test-strategy.md:446`/`:635`) — and note a stray space then turns the router OFF (gate still enforcing, ERROR raised). Either way: one voice. *The council proceeded with no-strip as the default in its fix list.*

### Per-item verification (doc site + code anchor actually read)

Legend: **A** = `agentic`, **C** = `coding`, **R1** = cross-confirmed by the other councilor in Round 1.

| # | Item | Status | Doc site read | Code anchor read | Note |
|---|---|---|---|---|---|
| 1 | M1 router placement | ✅ VERIFIED (A+C) | `plan-overview.md:114` (T2.1 REWRITTEN: POST-RESOLVE HOOKS `:1978→:1985`, `:2458→:2466`; `_resolve_within_workdir` stays RESOLUTION-ONLY), `:65`, `:392`; `design.md:186`/`:195`/`:293`; `guideline-plan.md:271` | `filesystem.py:909-959` (resolver, no R/W discriminator); `:1978`→`:1985` `_check_prompt_artifact_write`; `:2458`→`:2466`; `prompt_artifacts.py:11-19` | No live doc places the router in the resolver. Remaining hits are retired-quoted: `decisions.md:37`/`:1137`, `research-findings.md:12`, `plan-review.md:50`, `inventory.md:17`/`:167` (inside the byte-intact wanderer block) |
| 2 | M2 executor-family atomicity | ✅ mechanism VERIFIED / ⚠️ 3 stale clauses (A+C, R1) | `plan-overview.md:151` (atomic in-branch), `:156` (T5.4), `:393`; `test-strategy.md:387`/`:451`; `design.md:1421` | `test_disk_executor_family_declaration.py:103-113` (`assert not missing` — census **not weakened**); `executor_family.sh:99-126`, `:141-143` (STRICT, no allow-list), `:146-155` (re-pin travels with the declaration) | Retired merge-order rule survives at `plan-overview.md:156` tail ("lands only after the Phase-7 merge"), `:157` ("staged for merge-second"), `:159` ("NO edits to sibling files"); `decisions.md:1151` stale → N-2 |
| 3 | M3 outcome (c) | ✅ VERIFIED (A+C) | `plan-overview.md:19` ("PATHS, not VALUES… all three exposures durable-class… runners REQUIRED (T4.3)"), `:7`, `:13`; `design.md:747`/`:751`/`:753`/`:1051`/`:1160`; `guideline-plan.md:40`/`:273`; `decisions.md:1232`/`:1235` | n/a (wording) | `[EMPEROR-DECISION]`×2 framed correctly: budget measure-only, ask once measurable (`decisions.md:1232`, `design.md:1051`); A3 "Recommended: stay deferred" (`design.md:753`). Marker count 9 = 2+7 (`decisions.md:927-931`). Residual (A): `design.md:1160` tail still "ephemeral with 6 gray shapes pending" — pre-M4; `design.md:557` already marks it SUPERSEDED → O-4 |
| 4 | M4 served root | ⚠️ PARTIAL — honest ✅ / v1.1 follow-up ABSENT ❌ (A+C) | `design.md:144`/`:146`/`:623`; `guideline-plan.md:38`/`:151`/`:341`; `plan-overview.md:19`/`:114`; `decisions.md:302`/`:656`/`:1153`; `inventory.md:317`/`:370-381` | `daemon/config.py:5594-5661` — `planning` root at **`:5637-5644`**: `project_scoped`, `path=".agents/shared/planning"`, **no `required_rel_subpath`, no `allowed_extensions`** ⇒ whole tree served (contrast gated `designer-artifact :5627`, `video-artifact :5655`) | Follow-up lists checked, silent: `decisions.md:1205`, `design.md:852`/`:1453`, `plan-overview.md:55` (i)–(vii). Only a conditional at `inventory.md:486` → **CG-5** |
| 5 | M5 kill-switch test rename | ✅ VERIFIED (A+C) | `test-strategy.md:263` (`test_no_value_of_switch_yields_report_only_gate`), `:129`, `:503` (M-KILL-1'), `:507` (M-GUARD-3), `:631`/`:635`; `design.md:1036`; `guideline-plan.md:275` | n/a | Old name survives only in retired-quoted rows (`plan-review.md:54`, `decisions.md:1154`, `design.md:1036` = the instruction naming the struck name). Both mutation cells updated |
| 6 | M6 merge-range pathspec | ✅ VERIFIED (A+C), one self-contradictory cell | `design.md:449-456`; `test-strategy.md:57` (V-43), `:130`, `:157` (limiter DROPPED → `-- .agents/ .ephemeral/`), `:158` (`test_merge_range_with_ephemeral_first_segment_is_refused`), `:159` (`D` allowed), `:162` (index/untracked pathspecs explicit), `:495`, `:633`; `guideline-plan.md:140`/`:276` | n/a | Residual: `test-strategy.md:445` carries BOTH the old `-- .agents/` form and the corrected one → O-2. `architecture-recommendation.md:83`/`:117` still show `-- .agents/` — frozen architect file, correctly untouched |
| 7 | M7 `pull` rule + settled-index scope | ✅ `pull` rule VERIFIED / 🔴 scope NOT LANDED in plan-overview (A+C, R1) | `pull` rule: `design.md:458-460`; `decisions.md:1156`/`:1204`/`:1223`; `guideline-plan.md:140`/`:149`; `plan-overview.md:129`/`:132-133`; `prompt-notes.md:19-22`/`:148` ("THREE items"); `test-strategy.md:164-168` (`TestGitPullAndScope`, 4 legs), `:496` | `agents/giter/workflow.md:102` = G2 CLEAN guard ✅ accurate; `:188` = "Step 3: git pull origin latest" ✅; `:96` = quiescence invariant ✅ (pre-merge-obligation slot) | Scope **contradicted** at `plan-overview.md:186` ("daemon-wide in writing"), `:294` (M7 risk row still "outstanding"), `:295` (SE-2 menu offers the rejected option), `:361`, `:367` (Q-C "fail-closed refuse" — opposite of ruled INERT). Ruled text: `design.md:462`/`:851`, `decisions.md:1204`, `guideline-plan.md:150`/`:277`/`:522`, `test-strategy.md:167-168` → **CG-4** |
| 8 | M8 classifier API | ⚠️ PARTIAL (A+C, R1; C revised its R0 "VERIFIED") | Landed: `design.md:466` (instruction: public names, `repo_root` PARAMETER replacing `REPO_ROOT`, retarget `:1311`, TOKEN `:148`, digest `:156-158`); `test-strategy.md:56`/`:132`/`:396-405` (six legs incl. `:399 test_repo_root_is_a_parameter_not_a_module_constant`)/`:452` | `test_credential_literal_scan.py:138` (`REPO_ROOT` module-level), `:148` (`TOKEN = "ensemble_" + "dev"`), `:156-158` (`PINNED_CREDENTIAL_SHA256`), `:545-554`/`:557-588` (use `REPO_ROOT` at `:549`/`:567`), `:1311-1313` control monkeypatch — retarget instruction is exactly right | **NOT landed:** `plan-overview.md:142` (T4.1) names the RETIRED `REPO_ROOT/.ephemeral` rglob, none of the five API items; `:143` (T4.2) none. `guideline-plan.md:278` "T4.1/T4.2 carry the API" — **false** (R1). `design.md` §6 body `:1266-1268` lacks the API; `:466` is an un-executed to-do ⇒ `:1426` "Landed in → §6" false → **N-1 / CG-2** |
| 9a | Must-add list | 17/19 VERIFIED; #5 NOT LANDED; kill-switch parsing PARTIAL | see sub-table | | |
| 9b | Consistency sweep | router ✅ · `pull` rule ✅ · outcome (c) ✅ at head (stale tail `design.md:1160`) · **settled-index 🔴 contradicted** · plan-overview §9 register stale (`:359` CG-3, `:360` M7, `:361` SE-2, `:363` patch (b) all "RULING NEEDED" though ruled in the body; `:367` Q-C opposite) · `decisions.md` §2L is a fold-1 snapshot (stale OPEN `:1151`/`:1152`/`:1154`/`:1156`/`:1157`/`:1167`/`:1174`; `:1197` "CG-3 appears in no planning doc" false; `:1183` "16 LANDED, 3 OPEN" vs its own row 17 RESOLVED; `:1245` "three OPEN M-items" lists six; `:1241` line counts stale) | | **Scope creep vs SE-1..SE-4: none.** SE-2 ✅, SE-3 minimized ✅ (`decisions.md:1205`, `design.md:852`, `plan-overview.md:186` SE-3 clause), SE-4 ✅; patches (a)+(c) in-branch / (b) rides the Emperor ✅; CG-3 split + BC-2 visible-skip ✅; code writers 2+2 ✅. The only divergence is the stage.sh sweep — a **ruling violation (CG-3)**, not creep |

**Must-add sub-table (9a):**

| Sub-item | Status | Evidence |
|---|---|---|
| `.gitignore` committed before T2.x | ✅ | `plan-overview.md:99`/`:107`; `design.md:484` (ordering proof) |
| `pending: true` in §1.5 schema | ✅ | `design.md:103`; class rows `:135-140` |
| Kill-switch `""` ⇒ garbage ⇒ ON+ERROR; boot read site; tripwire-at-0 | ✅ at `design.md:1006` (boot read = process env; tripwire emits at 0), `test-strategy.md:446`/`:635` | ⚠️ exact-match rule stated two ways → **Q1** |
| **Patch (a) text vs `disk_class_budget.py:386-399`** | ❌ **NOT LANDED** | `design.md:663-698`: `:672` still a `+` line `executability=NOT_EXECUTABLE,` while the file already has it at `:394` ⇒ **duplicate kwarg ⇒ SyntaxError**; `needs` `:681-684` cites `:391-392` = the row's own guard (sibling's real precedent `:421-422`). `class_key` / `measured_bytes=None` / `byte_budget=0` / `executability` preserved as context `:665-667` ✅. Prose `:661` landed; the diff did not |
| `_atomic_write_bytes` mkdir + `append=True` COW seed | ✅ | `design.md:218-219`; `plan-overview.md:115` |
| Both regexes widened | ✅ | `test-strategy.md:409`/`:448` name **both** `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`); `design.md:486`; `plan-overview.md:131`. ⚠️ A: `design.md:486`/`guideline-plan.md:285` mislabel `:609` (a test fn) as a regex; T3.1 omits `:239` → O-5 |
| "REFUSED … mv, do NOT rm" | ✅ | `design.md:220`/`:443`; `plan-overview.md:104`; `guideline-plan.md:505` |
| F-21(b) pins constructs | ✅ | `design.md:1040`; `test-strategy.md:532` |
| Mutation rows defined + §7-matched | ✅ | `test-strategy.md:508-510`; `:608` |
| `evidence/*`→`evidence/**`, no other `*`/`**` defect | ✅ | `design.md:114`/`:129`; `inventory.md:299`/`:317`/`:356`/`:378-381`, audit `:470`; remaining single-star planning candidates are explicitly v1.1-only (`:486`) and harmless (subtree durable) |
| Deliverable 8 "no single AFTER number" | ✅ | `design.md:957-959`; `plan-overview.md:24`/`:300`; `guideline-plan.md:168`/`:526`; `test-strategy.md:617` |
| V-13/F-17 · OI-11 · marker 9 · §3.4 REFUSE · `gen_tool_usage_allowlists` + `checkpoint_metrics` EXEMPT · shadow tie · `byte_budget==0` tripwire | ✅ | `test-strategy.md:528`; `design.md:1051`/`:468`/`:694`/`:771-772`; `plan-overview.md:22`/`:116`/`:122`; `decisions.md:927-931`/`:1218`. **Planner's 2+2 count is right** |

### M4 trade-off + follow-up check

- **Honest record: ✅ YES** (both). Stated in ≥4 docs with the code anchor and sourced numbers (749 files / 19.22 MiB — `inventory.md:92`; 1,663 / 48.90 MiB — `:88`); the pixels-only estimate is explicitly corrected ("~2.9 MiB … a sub-line, not the whole cost", `design.md:144`, `inventory.md:499`).
- **v1.1 follow-up (confined `.ephemeral` served root): ❌ ABSENT → MUST-ADD (CG-5).** Every doc says "no `.ephemeral` fallback root **in v1**" but none names the v1.1 path that reclaims the 19.22 MiB.
- **Proposed line** (council-synthesized; add to `plan-overview.md:55`, `design.md:852`, `decisions.md:1205`): *"v1.1: a **confined `.ephemeral` served root** — an `.ephemeral` fallback under the `planning` live_views root, project-scoped, serving only the mirror subtree behind its own passcode lane, never exposing ephemeral content publicly — recovers the 19.22 MiB planning-evidence cost. Deferred in v1 because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral — potentially secret-bearing — content behind the public passcode lane. Owner: ⟨name⟩."* `inventory.md:379`/`:381`/`:486` already carry the conditional — promote it.

### New findings (introduced or left by the fold)

**Critical gaps — cycle 2 must-fix (all dual-sourced after Round 1):**
1. **CG-1 · Patch (a) diff text** — `design.md:672` adds a duplicate `executability=` kwarg (⇒ `SyntaxError` as written); `:681-684` `needs` cites its own guard `disk_class_budget.py:391-392`. *Fix:* show `executability=NOT_EXECUTABLE,` as context, not a `+` line; re-point `needs` to `:421-422`.
2. **CG-2 · False CLOSED certifications** — `guideline-plan.md:280` marks must-add #5 CLOSED citing "`:672`, `:700` carry the corrected diff" (they are the defect and the note); `:284` "no remaining OPEN items" inherits it. Same pattern: `guideline-plan.md:278` ("T4.1/T4.2 carry the API") and `design.md:1426` ("Landed in → §6") are false. *Fix:* flip to OPEN (or re-close only after CG-1 / N-1 land).
3. **CG-3 · SE-1 one-voice broken** — stage.sh credential sweep still wired as a v1 deliverable at `plan-overview.md:144` (T4.3(b)), `:146`, `:148`, `:42`, `:74`, `:292`, `:417`; `design.md:1268`/`:1289`; `guideline-plan.md:147` — against the ruling (`decisions.md:1203`, `design.md:850`, `plan-overview.md:186`/`:398`). `:398` self-certifies "stated CONSISTENTLY" — false. *Fix:* delete T4.3(b) and the `scripts/upgrade/stage.sh` entry everywhere; rewrite to "giter pre-merge leg only; stage-time sweep = NAMED FOLLOW-UP".
4. **CG-4 · SE-2 settled-index scope in execution text** — `plan-overview.md:186` (same paragraph as the post-ruling SE-1 clause — a reader who trusts SE-1 extends trust to SE-2), `:294`, `:295`, `:361`, `:367`. *Fix:* replace all with the ruled M7(b) text (ACTIVE ONLY in project checkouts; INERT elsewhere; UNCONDITIONAL on index content within them); sweep `:359`/`:360`/`:363` to their ruled state.
5. **CG-5 · M4 v1.1 follow-up absent** — see M4 check above.

**Notable — must fix (test-caught, not implementer-blocking):**
- **N-1 · M8 landing** — `plan-overview.md:142` re-specifies the retired `REPO_ROOT`; `design.md` §6 body lacks the API (`:466` to-do un-executed). *Fix:* parameterise T4.1 and name the API facts; execute or re-cite `:466`.
- **N-2 · Phase-5 block** — three retired merge-order clauses at `plan-overview.md:156`/`:157`/`:159`.

**Optional improvements:** O-1 kill-switch parsing two ways (→ Q1) · O-2 `test-strategy.md:445` self-contradictory cell · O-3 `decisions.md` §2L re-stamp · O-4 `design.md:1160` stale M4 tail · O-5 regex-target naming / T3.1 omits `:239` · O-6 ceremony line-shift — address targets by anchor text and order bottom-up `:188→:102→:96` · O-7 `research-findings.md:93` narrow-M4 wording · O-8 pointer hygiene — `design.md:462` → "§7.2 risk list" (scope actually lives in §7.5A `:851`) · class-list drift tripwire `design.md:126` vs `inventory.md:349-395`.

**Scope expansion: none.**

### Integrity (identical from both councilors)

| Check | Result |
|---|---|
| `plan-review.md` md5 (pre-append baseline) | `240639f58a92ab66988544d09699560d` — unchanged through the council pass ✅ (this append changes it by design; new digest reported to the leader) |
| `architecture-recommendation.md` md5 | `0b0addf8ec2335ab7df0e0eba507f581` — unchanged ✅ |
| Wanderer block | `inventory.md` **lines 7–230** (ends `<<<END WANDERER REPORT>>>` at `:230`; declaration at `:279`) — md5 **`75732a930a4fa91ef9a9f0c079ef53d0`** — matches the planner's `75732a93…` ✅ byte-intact |
| Line counts | all ten match the brief exactly (411 · 1,249 · 1,504 · 533 · 514 · 442 · 154 · 155 · 101 · 682 = **5,745**); no file differs |
| Tree | HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71` unchanged; plan dir untracked only |

### Summary a non-author can act on

The fold is real: the router is now a post-resolve hook at the two write sites, the executor-family declaration lands atomically in-branch with the census still strict, outcome (c) says paths-not-values with the sweep runners as the required deliverable, the kill-switch test is renamed everywhere, the merge-range limiter is dropped with the new `.ephemeral`-first-segment test present, and the `git pull` refusal with its fetch+merge fix line is in the one ceremony alongside the pre-merge credential obligation — all verified against live code anchors, with both baseline md5s and the wanderer block byte-intact. What blocks sign-off is five text fixes: stop the patch-(a) diff from adding a second `executability=` kwarg and from citing its own guard; flip the three reconciliation rows that certify non-existent fixes (`guideline-plan.md:280`, `:278`, `design.md:1426`); remove the stage.sh credential sweep from every v1 task, exit-criterion and file-edit list so the plan says "zero stage.sh credential change" in one voice; replace the daemon-wide settled-index posture at `plan-overview.md:186`/`:294`/`:295` (and the stale §9 register) with the ruled "ACTIVE ONLY in project checkouts, INERT elsewhere" text; and add the v1.1 confined-`.ephemeral`-served-root follow-up so the 19.22 MiB is not lost. Then fix T4.1's `REPO_ROOT` wording, sweep the three retired merge-order clauses in Phase 5, settle the kill-switch `" 0"` question (Q1), and re-stamp `decisions.md` §2L — and the set is approvable.

### Provenance

- Council: 2 councilors (`agentic`, `coding`), Round 0 + 1 targeted Round 1, both completed; parent-error flag cleared; manifest removed. Governor filed anomaly `ef069f7f` (minor: manifest store rejected full-length payloads).
- Conduct: neither councilor wrote, edited, deleted, spawned, messaged other instances, or emitted copy-pasteable patches. **Deviation noted:** `agentic` ran read-only `git rev-parse` / `git status --porcelain` in Round 0 despite the explicit no-git fence (honored in Round 1) — filed as a minor nest anomaly by the reviewer.

---

## Delta re-review — cycle 2 (targeted pass)

**Date:** 2026-12-05 · **Mode:** 🔴 Deep-Review — fresh governor council `375c3bfa-b644-408e-90a4-fd47bd29a433` (`review-council-ephemeral-split-c2`), councilors `agentic` + `coding`, Round 0 + one Round-1 factual check; strictly read-only (no writes, no git — fence honored) · **Target:** 10 docs / 5,923L at HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71` · **Standard:** leader's Q1 ruling **NO-STRIP** (exactly `0` ⇒ OFF; `""`, `" 0"`, `0.0`, `false`, `off` ⇒ ON + ERROR) and the item-8 bar "every live-asserting count MUST be 0" · **Reviewer cross-check:** independent mechanical greps over the eight planner docs + direct reads of every residual line and of the N-5 policy doc.

### VERDICT: 🔴 CRITICAL GAPS REMAIN — every cycle-1 item VERIFIED; 5 residual text defects (all one-phrase edits, no redesign)

**Label rationale.** Council label: APPROVED-WITH-NOTES (both councilors). By the brief's own definitions that label requires *non-blocking* notes — yet both councilors state N-1…N-5 must close **before the approver signs**, and the item-8 bar (live-asserting = 0) is unmet on three patterns plus one unstamped row. Under a symmetric one-voice standard the only label that fits is CRITICAL GAPS REMAIN. Substance, stated plainly: **nothing blocks this lane's v1 implementation** — task specs, exit criteria and the pinning test legs are correct everywhere — and a ≤10-minute cycle-3 text pass closes the set. One severity upgrade is mine (N-5), with evidence below.

**Leader-level opens (unchanged, verified):** the two `[EMPEROR-DECISION]` items (`plan-overview.md:330-331`) remain the only leader/Emperor-level opens; `[PENDING-SIBLING-CONFIRM]` ×7 (`:332-338`, each with a stated assumption; mirrored `design.md:1107-1117`); `decisions.md:1237` agrees. **Scope creep: none.**

### Per-item verification (1–7)

| # | Item | Status | Council line read (short quote) | Reviewer re-read | Note |
|---|---|---|---|---|---|
| 1 | CG-1 patch (a) diff | ✅ VERIFIED | `design.md:674` `executability=NOT_EXECUTABLE,` — context line, no `+`; `:685` `needs` → `disk_class_budget.py:421-422`; `class_key`/`measured_bytes=None`/`byte_budget=0`/`executability` all context | Grep `^\s*\+.*executability` over 8 docs = **0** | `-` lines match the file byte-for-byte; `:421-422` re-read as a real unruled-class precedent |
| 2 | CG-2 false CLOSED rows | ✅ VERIFIED | `design.md:1271` "**M8 — Classifier module API (executed; CG-2 CLOSED)**", API in §6 body `:1273-1278`; `guideline-plan.md:279` "**RE-CLOSED in cycle 2 — the earlier certification's 'T4.1/T4.2 carry the API' was FALSE at fold-1 time**"; `:281` same; `plan-overview.md:142` `repo_root` **ARGUMENT**, `:143` API facts | `design.md:1274`/`:1278` read directly — the API is in the body (`repo_root` PARAMETER; `ephemeral_files(repo_root)`; constant retired) | Flipped **with** the premature-certification disclosure, not silently |
| 3 | CG-3 SE-1 one voice | ✅ VERIFIED | `plan-overview.md:144` "The stage-time credential sweep is a **NAMED FOLLOW-UP**"; `design.md:1280` "(b) … = **NAMED FOLLOW-UP, NOT v1**"; `guideline-plan.md:147`; `plan-overview.md:398` "**RE-MADE** here only on the cycle-2 lines this row cites" | `guideline-plan.md:543` read — rule (r) one-voice; "no `scripts/upgrade/stage.sh` entry remains in any credential-sweep context in this file" | All seven cycle-1 sites one-voice. **Qualification:** unstamped historical row `decisions.md:844` (→ N-4) |
| 4 | CG-4 SE-2 scope | ✅ VERIFIED | `plan-overview.md:186`/`:361`/`:367`, `design.md:853`: ACTIVE ONLY in checkouts … INERT elsewhere … UNCONDITIONAL; "The earlier 'daemon-wide' option was REJECTED" | Read `:186`, `:295`, `:367`, `design.md:464`/`:853`, `guideline-plan.md:150`, `test-strategy.md:166`/`:168` — every hit is rejected/retired rationale or a review-record gap column | Reviewer greps: `daemon-wide` 4 raw / **0 live**; `fail-closed refuse` 8 raw / **0 live** |
| 5 | CG-5 M4 v1.1 follow-up | ✅ VERIFIED | `plan-overview.md:55` "(viii) **CG-5 / M4 v1.1: a confined `.ephemeral` served root** … Owner: leader/architect"; `design.md:855`; `decisions.md:1205` ("Landed: design.md:855; plan-overview.md:55 item (viii)") | — | Named v1.1 follow-up with owner — not v1 scope |
| 6 | N-1 / N-2 (cycle-1) | ✅ VERIFIED | `plan-overview.md:142` "T4.1 **N-1 (parameterised)**"; `:157` "land ATOMICALLY WITH the module IN THIS BRANCH … (b) rides the Emperor's budget bump, NOT this lane" | `plan-overview.md:156` read directly — atomic in-branch + (b) rides the Emperor; the three retired merge-order clauses are gone | **But `:156` carries a wrong class pointer for (b) → new N-5** |
| 7 | Q1 NO-STRIP | ✅ VERIFIED at all cited sites — **one live contradiction at an uncited site** | `design.md:1009` "exactly `0` ⇒ … OFF … **EVERY OTHER value — including `""`, `" 0"`, `0.0`, `false`, `off` — ⇒ ON + ERROR** … exact match on the RAW value"; `plan-overview.md:119`; `guideline-plan.md:66`; `test-strategy.md:272` `test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion`; boot read site named (`test-strategy.md:275`, `guideline-plan.md:68`, `design.md:1008`) | `test-strategy.md:272` read directly — matches the ruling character-for-character ("a raw `" 0"` … is **GARBAGE ⇒ ON + ERROR, NOT OFF**"). **`test-strategy.md:453` read directly: "parsing is EXACT-MATCH-AFTER-STRIP (`"0"` ⇒ OFF; every other value ⇒ ON)"** — live, contradicts `:272` and the ruling → **new N-1** |

**Items 1–7: no REGRESSED, no NOT LANDED.** Every cited line carries its fix.

### Item 8 — grep cross-check (eight planner docs; reviewer counts vs council counts)

| Pattern | Reviewer raw | Reviewer live-asserting | Council raw / live | Agree | Live file:line |
|---|---|---|---|---|---|
| `daemon-wide` | 4 | **0** | 4 / 0 | ✅ | — (`design.md:853` rejected; `decisions.md:1156`/`:1204`, `guideline-plan.md:523` review-record / "scoped in behaviour") |
| `fail-closed refuse` (hyphen/space variants) | 8 | **0** | 6 (8) / 0 | ✅ | — (all "would break every other project's commits" rationale or gap columns) |
| `REPO_ROOT` | 17 lines / 25 occ. | **1** | 17 (23) / 1 | ✅ | **`decisions.md:266`** (Phase D, retired form) |
| `executability=NOT_EXECUTABLE,` as a `+` line | 0 | **0** | 0 / 0 | ✅ | — (only occurrence is the context line `design.md:674`) |
| `merge-second` | 7 lines | **1** | 7 / 9 occ. / 1 | ✅ | **`decisions.md:960`** (retired *deferral*; the other 6 are merge-ORDER sense or review-record columns) |
| `after-strip` (case-insensitive) | 4 | **1** | 4 / 1 | ✅ | **`test-strategy.md:453`** (`decisions.md:1166`/`:1275` SUPERSEDED-marked; `test-strategy.md:272` "RETIRED … must not reappear") |
| `scripts/upgrade/stage.sh` as v1 credential-sweep deliverable | 4 by exact path (+1 by bare `stage.sh`) | **0** by exact path / **1 unstamped** | ~70 / 0–1 disputed | ✅ consistent | **`decisions.md:844`** — lists "(b) **stage-time tracked sweep** in `stage.sh`" with no SE-1 stamp (reviewer's exact-path grep misses it: the row writes bare `stage.sh`; `coding` live, `agentic` quasi/historical — both say it needs the stamp) |

**The brief's bar — "every live-asserting count MUST be 0" — is NOT met:** three unambiguous live hits (`test-strategy.md:453`, `decisions.md:960`, `decisions.md:266`) plus one unstamped live-form row (`decisions.md:844`). None sits in a v1 task spec, exit criterion, file-edit list or objective; they are a pack scope cell and fold-1-era decision-log / architect-record rows. Round-1 methodology note: `coding`'s Round-0 greps were case-sensitive (it self-corrected `:453` and a pointer mis-attribution); raw-count differences are methodology only — live counts are unaffected.

### Item 9 — integrity (reviewer-measured before the pass; council-measured at the end; identical)

| Check | Expected | Measured | Verdict |
|---|---|---|---|
| Wanderer block `inventory.md:7-230` md5 | `75732a930a4fa91ef9a9f0c079ef53d0` | match (reviewer `sed -n '7,230p' \| md5sum`; council same) | ✅ |
| `architecture-recommendation.md` md5 | `0b0addf8ec2335ab7df0e0eba507f581` | match | ✅ frozen |
| `plan-review.md` md5 (pre-append) | `91b069b394afc12228e4d9ff9b9f20f3` (246L) | match — untouched by the lane | ✅ (this append changes it by design; new digest reported) |
| Line counts | 1,516 · 1,289 · 689 · 549 · 162 · 442 · 518 · 101 · 246 · 411 = 5,923 | all ten match; total 5,923 | ✅ |
| Scope creep vs rulings (M4 widened · M7 ruled · SE-1 partial · SE-3 minimized · (a)(c) in-branch / (b) rides the Emperor · CG-3 split · writers 2+2) | none | none; CG-5 is a named v1.1 follow-up with owner | ✅ |
| Markers | 2 `[EMPEROR-DECISION]` + 7 `[PENDING-SIBLING-CONFIRM]` | 2 (`plan-overview.md:330-331`) + 7 (`:332-338`, stated assumptions; mirrored `design.md:1107-1117`) = 9; `decisions.md:1237` agrees | ✅ |

### New findings (introduced or left by the cycle-2 fold)

| # | Class | Site | Evidence | Fix |
|---|---|---|---|---|
| **N-5** | 🔴 **Critical gap — wrong instruction in task text** (council 🟡 "not this lane"; reviewer upgrades: it sits in the task table and is the only instruction the Emperor's bump will have) | `plan-overview.md:156` (T5.4 (b)) vs `design.md:704` | `:156` cites "Class 10 (`:202-206`) + table row (`:301`)". **Reviewer's direct read of `agents/ari/skills-template/resource-threshold-response.md` @ HEAD:** `:198` = "### Class 8 — the `.ephemeral/` class name — not-executable"; `:213` = "### Class 10 — leak detection — not-executable"; `:311` = the `ephemeral-dir` table row; `:301` = **blank**. `design.md:704` is correct and carries the renumbering warning. An implementer of (b) would put a byte budget on the leak-detection class and leave `.ephemeral/` at 0 | Re-point T5.4 (b) to `design.md:704`'s anchors: **Class 8 (`:198-203`) + table row (`:311`)**; drop the Class 10 / `:301` citation |
| **N-1** | 🟡 Must-fix text (Q1 one-voice) | `test-strategy.md:453` | Pack scope cell `ephemeral_kill_switch_test`: "parsing is EXACT-MATCH-AFTER-STRIP (`"0"` ⇒ OFF; every other value ⇒ ON)" — contradicts `:272` in the same doc and the ruling; under that label `" 0"` ⇒ OFF, which the ruling forbids. Outcome text in the same cell is already no-strip-consistent; the **label** is stale | Replace with the `guideline-plan.md:66` wording ("exact match on the RAW value; no strip") |
| **N-2** | 🟡 Must-fix text (M2 class) | `decisions.md:960` (§2J.1 A-3 row) | "Phase 5 (janitor module + the 3-file patch left for merge-second)" — the retired deferral; contradicts M2 (`decisions.md:1151`) and T5.4 (`plan-overview.md:156-159`) | Stamp SUPERSEDED by M2 / T5.4 (atomic in-branch) |
| **N-3** | 🟡 Must-fix text (M8 class) | `decisions.md:266` (§3 Phase D) | "Merge the second enumeration (`REPO_ROOT/.ephemeral` rglob) into `scan_tree()` in `tests/unit/test_credential_literal_scan.py`" — retired constant + pre-move target; contradicts M8/T4.1 (`design.md:1278`) | Rewrite to `ephemeral_files(repo_root)` in `daemon/services/credential_literal_scan.py`, merged as the second enumeration per `design.md:1278` |
| **N-4** | 🟡 Must-fix stamp (classification disputed, action identical) | `decisions.md:844` (A-6 architect record) | Lists "(b) **stage-time tracked sweep** in `stage.sh`" as a live component of the integration with no SE-1 supersession stamp; falsifies `plan-overview.md:398`'s "CONSISTENTLY" at this row (`coding`: live; `agentic`: quasi/historical) | Add "[SE-1 PARTIAL (leader): (b) = NAMED FOLLOW-UP, not v1; only stage.sh change = exit-78 leg]" |
| N-6 | 🟢 Pointer hygiene | `decisions.md:1270` → `design.md:1268/:1289` | `:1268` blank; `:1289` = §13 intro; one-runner posture is at `design.md:1280` (+ SE-1 `:852`) | Re-point |
| N-7 | 🟢 Pointer hygiene | `guideline-plan.md:276` → `test-strategy.md:263` (blank; test at `:270`); `:279` → `:398` (different test; named test at `:405`); `decisions.md:1269` → `:278/:280/:284` (re-close rows at `:279/:281`; `:284` blank) | Cycle-2 insertions shifted lines; the fixes are present at the corrected lines | Re-point |
| N-8 | 🟢 Cosmetic | `design.md:468` | "Add to §6 …" to-do header still reads unexecuted though §6 (`:1271-1278`) carries it | Mark executed |
| N-9 | 🟢 Cosmetic | `plan-overview.md:142` vs `design.md:1273` | Public-function-name lists differ (`password_candidates` in `:142`, absent in `:1273`); both factually fine | Align |

**Scope expansion: none. No cycle-2 edit broke a fix site.**

### Summary a non-author can act on

The cycle-2 fold is real: two independent read-only reviewers confirmed every one of the seven targeted cycle-1 items (CG-1…CG-5, N-1/N-2, Q1) landed at the cited lines, checked against live code (`disk_class_budget.py:386-399/:421-422`, the classifier test module, `daemon/config.py:5637-5644`), and the reviewer's own greps and direct line reads agree with theirs on every pattern; the three md5 baselines, all ten line counts (5,923), the no-scope-creep check and the 2-Emperor + 7-sibling marker census are green. What survives is stale text the sweep did not reach: `test-strategy.md:453` still labels the kill-switch parsing "EXACT-MATCH-AFTER-STRIP" (the retired rule, in the pack scope cell); `decisions.md:960` still says the janitor patch is "left for merge-second"; `decisions.md:266` still specifies the retired `REPO_ROOT/.ephemeral` enumeration in the pre-move test module; `decisions.md:844` lists the stage-time sweep without the SE-1 stamp; and — the one that matters most for the Emperor — `plan-overview.md:156` points patch (b) at Class 10 (leak detection, row `:301` blank) when the `.ephemeral/` class is Class 8 (`:198-203`, row `:311`) per the policy doc read directly; `design.md:704` already has it right. None of this blocks the lane's v1 implementation, but the brief's "live = 0" bar is literally unmet and the council's own recommendation is to close these before the approver signs — hence CRITICAL GAPS REMAIN rather than "non-blocking notes". Fix the five cells (plus three drifted pointers and one stale to-do) in a short cycle-3 doc pass; no redesign is needed and the replacement wording already exists in the set.

### Provenance

- Council: 2 councilors, Round 0 + 1 refinement round, both `completed`; no behavioral observations (no writes, no git, no inter-instance actions); two transparent Round-1 self-corrections from `coding`.
- Reviewer cross-check: mechanical `grep -n` over the eight planner docs (no git, no writes), direct reads of `decisions.md:266/:844/:960`, `test-strategy.md:272/:453`, `plan-overview.md:156`, `design.md:704`, and `agents/ari/skills-template/resource-threshold-response.md:198/:213/:301/:311`; md5 of the wanderer block, the architect file and this review file measured before the pass.

---

## Delta re-review — cycle 3 (final)

**Date:** 2026-12-05 · **Mode:** 🔴 Deep-Review — fresh governor council `89f700a1-c0f5-4b3b-b418-5f40b47697da` (`review-council-ephemeral-split-c3`), councilors `agentic` + `coding`, Round 0 + one Round-1 cross-check, strictly read-only (no writes, no git) · **Target:** 10 docs / 6,039L, HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71`, **FROZEN** · **Standard:** Q1 NO-STRIP; item-8 bar live-asserting = 0 · **Reviewer cross-check:** independent greps over the eight planner docs + direct reads of every N-item line, every D-1 site, the two certification cells, the policy doc and the code anchor.

### VERDICT: 🔴 CRITICAL GAPS REMAIN — exactly one (D-1)

**D-1 — the retired "registration patch applied only AFTER the Phase-7 merge" sequencing survives live and unstamped, against leader ruling M2.** Pre-existing from folds 1–2; **not** introduced by cycle 3; not cited in cycles 1–3; invisible to the seven-pattern bar.

| Site (reviewer-verified) | Verbatim |
|---|---|
| `plan-overview.md:230` (heading) → `:236` (bullet) | "**Ordering constraints (binding):**" … "The patch (a)/(b)/(c) is authored in Phase 5 but **applied only AFTER the merge in Phase 7 step 1** (`disk_class_budget.py` did not exist on the design baseline but **IS in our tree now**)." |
| `plan-overview.md:173` (T7.1) | "This merge is **where the Phase-5 (a)/(b)/(c) patch becomes applicable** …" |
| `plan-overview.md:226` (dependency row) | "MERGE-FIRST (Phase 7 step 1) \| PATCH (a)/(b)/(c)" — self-contradicts `:236` inside one table |
| `plan-overview.md:279` (risk cell) | "the patch is authored but **applied only after the merge**" |
| `plan-overview.md:52` (softer) | "the class-key registration … **lands only after we merge** `origin/latest` (we are merge-SECOND)" |
| `design.md:657` (heading) | "### 5.4 The registration patch + merge order (DECIDED: sibling merged FIRST, we are SECOND)" |
| `design.md:659` | "… **41 commits ahead of our base**" (stale; the M2 row says fix to 66) · "Our module + our tests + our docs land in THIS lane **after merging** `origin/latest`" |
| `design.md:661` | "The registration patch — 3 files in the SIBLING'S files, **applied after the merge by content:**" |
| `design.md:710` | "**Merge-order rule (binding, architect §3.7):** (1) merge … (2) apply the patches above; … `disk_class_budget.py` **does NOT exist on our base**" |

**False premise, verified:** `scripts/maintenance/disk_class_budget.py` **exists in the worktree** (33,195 bytes; reserved row `:386-399` — `class_key="ephemeral-dir"`, `byte_budget=0`, `executability=NOT_EXECUTABLE`). `plan-overview.md:236` itself concedes "**IS in our tree now**" in the same sentence; `design.md:659` cites the file at `:386-399 @6e27995e`; only `:710` still says it does not exist.

**Mechanical consequence:** following `:236` leaves T5.1's new executor-family member undeclared until Phase 7 → the strict census (`test_disk_executor_family_declaration.py:103-113`, `assert not missing`) goes RED through Phase 6 → `plan-overview.md` "net-new reds = 0" unattainable; the only remedy (scope the census to skip undeclared files) is **REJECTED** by `decisions.md:1151`.

**Two false certification cells (reviewer-verified):**
- `design.md:1433` (M2 row) "Landed in: **§5.4 (rewritten)**" — §5.4 (`:655-712`) contains **0** occurrences of "atomic"/"in-branch" (reviewer grep; the posture is at `:156`/`:1075`/`:1433` only).
- `decisions.md:1151` "the retired merge-order clauses … **are GONE from plan-overview**" — five lines survive; its pointer `design.md:1417` is **blank** (1 byte, newline).

**Practical note:** an implementer who follows T5.4 (`plan-overview.md:156`) is safe — the strict census is the detector for the wrong path; one who follows `:236` cannot exit Phase 6. **Fix is text-only, ~10 minutes:** stamp/delete the nine lines to the M2/T5.4 atomic in-branch posture, correct the two certification cells (point `:1433` at `:156`/`:1075`; point `:1151` at `design.md:1433`), and retire `:1325`'s stale Bar check. Per the last-cycle instruction this is carried as a named defect, not a fourth fold.

### Items N-1…N-9 — all VERIFIED (reviewer reads)

| Item | Status | Line(s) read (verbatim, short) | Note |
|---|---|---|---|
| N-1 `test-strategy.md:453` | ✅ VERIFIED | "parsing is **exact match on the RAW value — NO-STRIP** (exactly `"0"` ⇒ OFF; every other value incl. `""`, `" 0"`, `0.0`, `false`, `off` ⇒ ON + ERROR)" | `decisions.md:1312` retains the "still" routing text but appends "**[RESOLVED cycle 3 — all four landed by their owners … The present-tense 'still' clauses above describe the pre-fix state …]**" — not live |
| N-2 `decisions.md:960` | ✅ VERIFIED | "Phase 5 (janitor module) **[SUPERSEDED cycle 3 by M2 / T5.4: … ATOMICALLY with the module IN THIS BRANCH; only (b) rides the Emperor's budget bump]**" | Row fixed — but the deferral survives set-wide → D-1 |
| N-3 `decisions.md:266` | ✅ VERIFIED | "Merge the SECOND enumeration — `ephemeral_files(repo_root)` … into `scan_tree(repo_root, …)` in **`daemon/services/credential_literal_scan.py`** … [pre-move form … RETIRED]" | — |
| N-4 `decisions.md:844` | ✅ VERIFIED | "**[SE-1 PARTIAL (leader): (b) = NAMED FOLLOW-UP, not v1; the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg — plan-overview.md:144.]**" | `:144` agrees |
| N-5 `plan-overview.md:156` + `design.md:704` | ✅ VERIFIED | ":156 (b) … **Class 8 (`:198-203`) + table row (`:311`)** — ⚠️ the class was RENUMBERED …"; `:704` same. **Policy doc re-read by reviewer:** `:198` "### Class 8 — the `.ephemeral/` class name — not-executable"; `:213` "### Class 10 — leak detection"; `:301` blank; `:311` the `ephemeral-dir` row | Every element true on disk |
| N-6 `decisions.md:1270` | ✅ VERIFIED | re-pointed to "design **`:1280`** (one-runner) + **`:852`** (SE-1)" | Cosmetic: bracket calls `:1289` the §13 intro; it is blank (heading `:1288`, intro `:1290`) |
| N-7 `guideline-plan.md:279` / `:276` / `decisions.md:1269` | ✅ VERIFIED | `:279` → `test-strategy.md:56`/`:132`/**`:405`** (`test_module_exposes_the_public_function_names`) — right destination; `:276` → `:270`/`:129`; `:1269` → `:279`/`:281`/`:285` | 🟢 stale sub-pointers `:503`/`:507` (true rows `:510`/`:514`) at `guideline-plan.md:276`/`:531` |
| N-8 `design.md:468` | ✅ VERIFIED | "**[EXECUTED — cycle 2, CG-2/N-1; landed at :1271-1278; marked cycle 3]**" | — |
| N-9 `plan-overview.md:142` vs `design.md:1273` | ✅ VERIFIED | Seven names, identical order: `classify`, `find_occurrences`, `scan_text`, `tracked_files`, `scan_tree`, `scan_tree_for_pinned_credentials`, `ephemeral_files` | `password_candidates` (`tests/unit/test_credential_literal_scan.py:894`; pinned at `test-strategy.md:405`) is absent from **both** — D-4 below |
| Residues `decisions.md:1312` / `test-strategy.md:45` / `:1318-1322` | ✅ VERIFIED | `:1312` routing record + RESOLVED stamp; `:45` V-31 one-runner, consistent with SE-1; `:1318-1322` grep table, live 0 | `:1325` Bar check is stale (below) |

**No item NOT LANDED. No REGRESSED.**

### Item 8 — reviewer's own grep counts (eight planner docs)

| Pattern | Raw | **Live-asserting** | Live site | Classification |
|---|---|---|---|---|
| `daemon-wide` | 5 | **0** | — | `design.md:853` rejected · `decisions.md:1156` review-record · `:1204` gap-column · `:1318` self-row · `guideline-plan.md:523` gap-column |
| `fail-closed refuse` (hyphen/space, ci) | 9 | **0** | — | rejection rationale and review-record columns only |
| `REPO_ROOT` | 19 lines | **0** | — | PARAMETER-replaces, RETIRED brackets (`decisions.md:266`), REPLACED-stamped (`:41`), descriptive-of-pre-move (`design.md:720`), records |
| `executability=NOT_EXECUTABLE,` as `+` line | 0 | **0** | — | only occurrence is the context line `design.md:674` |
| `merge-second` (ci) | 11 | **0** | — | merge-ORDER/identity sense, historical/records; **caveat:** `plan-overview.md:52` ("lands only after we merge") reads as a live deferral under the strictest reading — same D-1 family, inside its fix set |
| `after-strip` (ci) | 5 | **0** | — | `decisions.md:1166` SUPERSEDED · `:1275` review finding · `:1312` routing record (RESOLVED-stamped) · `:1322` self-row · `test-strategy.md:272` RETIRED prohibition |
| `scripts/upgrade/stage.sh` (exact) | 23 | **0** as v1 credential-sweep | — | exit-78 leg, pin re-anchor, release step, committed-artifact reads |
| `stage.sh` (bare, all forms) | 96 | **0** as v1 credential-sweep | — | SE-1 ruling/stamp/OUT/FOLLOW-UP, exit-78, tool-usage read, release/pin |

**Bar met: every live-asserting count = 0.** D-1 is invisible to this bar by construction (no pattern token in its live form; `:52` is capitalised `merge-SECOND`).

### Non-blocking findings (carry as notes)

| # | Class | Site | Evidence |
|---|---|---|---|
| D-2/R2 | 🟡 Optional (both) | `plan-overview.md:156` headline, `:43`, `:73`, `:414`; `test-strategy.md:118`, `:458`; `design.md:1298` | "(a)/(b)/(c) landed atomically in-branch" shorthand implies (b) lands in-branch, contradicted by `:156`'s own body ("(b) is NOT in the ceremony"). Correct form: "(a)+(c)". Harm: points this lane at a sealed prompt edit it has no authority to make. |
| D-4/R3 | 🟡 Optional (both) | `plan-overview.md:142`, `design.md:1273` | `password_candidates` (public fn, `tests/unit/test_credential_literal_scan.py:894`; pinned by name at `test-strategy.md:405`) absent from both canonical lists — N-9 was resolved by dropping the name. Loud failure mode (pack pins it), not silent. |
| :1325 | 🟡 Must-fix text | `decisions.md:1325` | "Bar check … The remaining live-asserting hits … `test-strategy.md:453` (N-1) and `plan-overview.md:156` (N-5) — owed by their owners" — both closed; the RESOLVED stamp at `:1312` does not reach `:1325`. |
| D-3/D2 | 🟢 Pointer | `guideline-plan.md:276`, `:531` | cite `test-strategy.md:503`/`:507` for M-KILL-1′ / M-GUARD-3; true rows `:510`/`:514` |
| D-5 | 🟢 Ledger accuracy | `decisions.md:1320`, `:1321`, `:1323` | raw-count slip (8 → 7 lines / 6 excl.); a merge-second hit attributed to `:960` (real hit `:1151`); 26 `stage.sh` mentions measured 28 |
| D-6 | 🟢 Cosmetic | `decisions.md:1270`; `plan-overview.md:156`; `design.md:706`, `:1426` | §13-intro line drift; heredoc `:99-122` (EOF `:126`); `NEW_MEMBERS` `:34-41` (actual `:33-39`); `plan-review.md` cited as 154 lines (now 322) |
| D5(coding) | 🟢 | `decisions.md` §2M vs §2N | labels N-1/N-2 denote different items in the two fold records |
| D7(coding) | 🟢 Pre-existing, out of cycle scope | `design.md:542`, `:555` | "planning sub-class OPEN / EPHEMERAL" wording predates the M4 durable ruling (`inventory.md:317`, `design.md:144`, `:625`) |
| Marker hygiene | 🟢 | `decisions.md:607`, `:614`, `:939-944`; `design.md:1194`/`:1198`/`:1200`, `:1500` | five unstamped cosmetic residuals of other marker classes; all sit under RETIRED/RULED/CLEARED/HISTORICAL/RESOLVED labels |

**Scope expansion: none.**

### Item 9 — integrity

| Check | Result |
|---|---|
| Wanderer block `inventory.md:7-230` md5 | ✅ `75732a930a4fa91ef9a9f0c079ef53d0` (reviewer-measured before the pass; council reproduced) |
| `architecture-recommendation.md` md5 | ✅ `0b0addf8ec2335ab7df0e0eba507f581` |
| `plan-review.md` md5 (pre-append) | ✅ `34125109f7341cc9478f000c787faba4` (322L) — untouched by the lane |
| Line counts | ✅ all ten match; total 6,039 |
| Markers | ✅ exactly 2 `[EMPEROR-DECISION]` (byte budget; A3) + 7 `[PENDING-SIBLING-CONFIRM]` (S1–S7) = 9; no other live leader/Emperor-level opens |
| Scope creep in cycle-3 edits | ✅ none (every touched line matches M4 / M7 / SE-1 / SE-3 / (a)(c)-(b) / CG-3 / writers 2+2) |
| Set state | ✅ frozen; no writes, no git, by either councilor |

### Summary a non-author can act on

Everything the planner's cycle-3 report claims is true: N-1 through N-9 landed at the cited lines (verified by two independent readers and by the reviewer's own reads, including the ari policy doc — `.ephemeral/` is Class 8 at `:198`, leak detection is Class 10 at `:213`, `:301` is blank, the `ephemeral-dir` row is `:311`), all seven grep families are live = 0, and the three md5s, all ten line counts, the 2 + 7 marker census and the no-scope-creep check are green. What the seven-pattern bar structurally cannot see is the one survivor: nine lines across `plan-overview.md` and `design.md` — including a bullet under a heading literally labelled **"Ordering constraints (binding)"** and a design rule that calls itself binding — still instruct that the janitor registration patch waits for the Phase-7 merge, while leader ruling M2 and T5.4 say it lands atomically with the module in-branch; the premise (`disk_class_budget.py` "does NOT exist on our base") is false in the worktree today, one sentence concedes it is stale, `plan-overview.md:226` contradicts `:236` inside one table, and two ledger rows (`design.md:1433`, `decisions.md:1151`) certify in writing that the retirement happened when it did not. An implementer who follows T5.4 is safe — the strict census is the detector for the wrong path; one who follows `:236` cannot exit Phase 6. This is pre-existing from folds 1–2, not a cycle-3 regression; the fix is a text-only stamp/delete of ~9 lines plus two corrected cells (~10 minutes). Per the last-cycle instruction it is carried to the Emperor as a named defect, not a fourth fold. Everything else is 🟡/🟢 hygiene: the "(a)/(b)/(c)" shorthand that should read "(a)+(c)", `password_candidates` missing from both canonical name lists, the stale `:1325` Bar check, and a handful of drifted pointers and self-stamp counts.

### Provenance

- Council: 2 councilors (`agentic`, `coding`), Round 0 + one refinement round; both `completed`; sticky error flag cleared; manifest removed; no behavioral observations (no writes, no git — both attested and the fence held).
- Reviewer cross-check: independent `grep -n` counts over the eight planner docs; direct reads of all nine D-1 sites, `design.md:1433`/`:1417`, `decisions.md:960`/`:266`/`/844`/`:1290-1325`, `test-strategy.md:45`/`:453`, `plan-overview.md:52`/`:156`/`:173`/`:226`/`:230`/`:236`/`:279`, the policy doc `:198`/`:213`/`:301`/`:311`, and the live `scripts/maintenance/disk_class_budget.py:386-399`; md5s measured before the pass.

---

## Union confirmation — approver-001 fold + D-1 addendum

**Date:** 2026-12-05 · **Mode:** 🔴 Deep-Review — fresh governor council `1f765b8e-0a93-49d6-9900-842bb056bb00` (`review-council-ephemeral-split-u`), councilors `coding` (R0+R1) and `agentic` (R0 cut at the 1-hour cap mid-grep, partial; R1 complete), strictly read-only (no writes, no git) · **Target:** 10 docs / 6,210L, HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71`, **FROZEN** · **Standard:** the leader's approver-blocker rulings B1–B4 + the reviewer's D-1/D-2/D-4/hygiene addendum · **Reviewer cross-check:** own greps over the eight planner docs (15 families + the council's two added probes), direct reads of every cited line, own marker census and historical-stamp intersection.

### VERDICT: 🔴 CRITICAL GAPS REMAIN — exactly one (B4 residue); close-and-sign path stated below

> **B4 residue — the stage-time tracked sweep is still enumerated as a live leg of the remedy set, in two unstamped clauses, in the file that forbids it.** `test-strategy.md:119` (T7 cell) and `test-strategy.md:576`.

**Severity, read before reacting:** text-only, **two clauses**, **implementation-neutral** — nothing wires the sweep (no task, exit criterion, test id, mutation id, pack cell, must-pin cell or planned file edit; `plan-overview.md:144`/`:146`/`:148`, `test-strategy.md:45`/`:667`, `design.md:1280`, `decisions.md:869` are all clean).

**Reviewer's own reads of the two clauses:**
- `test-strategy.md:119` — lead clause: "**v1 runners = the giter pre-merge leg + the pytest pack ONLY; the stage-time credential sweep is a NAMED FOLLOW-UP (SE-1)** — **do NOT list it as a v1 runner anywhere in this file**"; then, after a dangling "control;" splice, the tail enumerates "⇒ the giter pre-merge leg (leader L7) + **the stage-time tracked sweep (~54 s; ephemeral enumeration vacuous at stage)** + the named residual; … still a named follow-up". **The cell contradicts itself inside one cell** — the prohibition and the enumeration are one sentence apart (the trailing "still a named follow-up" partially qualifies it; the enumeration is the live text a reader takes).
- `test-strategy.md:576` — "run the credential pack in the lane tree before `merge --no-ff` (the quiescence slot) — ~54 s; **the stage-time tracked sweep is the second net**; the ephemeral enumeration is **vacuous at stage** …" — presented as a second network layer with **no follow-up stamp**; zero inbound references (nothing points at it, so no stamp could reach it).

**Label disagreement, surfaced (label only, not facts):** `coding` → CRITICAL GAPS REMAIN (the gate's bar unmet at a leader-ruled blocker); `agentic` → APPROVED-WITH-NOTES ("no critical gap", implementation lens) but "must-fix text all the same". Reviewer sides with **CRITICAL GAPS REMAIN**: CHECK 2's letter is met (the literal `stage.sh` grep is live-0 because neither clause carries the token), but the *substance* of leader blocker **B4** is contradicted in a token-less form, and the offending cell carries its own prohibition against exactly that enumeration.

**Close-and-sign path (no further review cycle needed):** in the two clauses, either delete the sweep from the enumeration or stamp it "= NAMED FOLLOW-UP, not v1" (and fix the "control;" splice at `:119`); optionally apply the one-token D-2 fix at `guideline-plan.md:273`. **Re-grep with the two added probes — `stage-time tracked sweep` and `second net` — must return live 0.** On that re-check the set is sign-off ready; the set is frozen and the change is textual and machine-verifiable, so it needs no new review cycle.

### Per-item verification

| Item | Status | Line(s) read (short verbatim) | Anchor read | Note |
|---|---|---|---|---|
| **B1** root anchor | ✅ VERIFIED | `design.md:84` "the path **relative to the repository root** — the worktree root returned by `git rev-parse --show-toplevel` (NOT 'checkout root')"; `:182` "**RULE (leader, verbatim intent): the redirect is ACTIVE only when the `.agents` anchor's parent is the REPOSITORY ROOT** … **HOW the router obtains the root:** `git -C <anchor parent> rev-parse --show-toplevel`, run once per process and cached; not-a-git-repo ⇒ no redirect … **NESTED-ANCHOR FAIL-SAFE** (`legacy/.agents` … UNMATCHED ⇒ DURABLE) … v1 LIMITATION"; `:288`/`:387`/`:393`/`:432` keyed to the same root | `test-strategy.md:695` gate leg `test_redirect_is_active_only_for_root_anchor`; `:701` mutation `M-ROOTANCHOR-1` | `plan-overview.md:295` SE-2 row extended **in place**; the marker register did not move (census below) |
| **B2** gate never WARNs | ✅ VERIFIED | `guideline-plan.md:247` "**Router-OFF path (no redirect — the gate still refuses):** … the gate **STILL REFUSES** every ephemeral-class write — **STILL ENFORCING**"; `:243` "the gate STAYS ENFORCING … **There is no downgrade**"; `:127` "NO downgrade: the gate STAYS ENFORCING for every value" | `design.md:291` agrees | No WARN/report-only mode reachable |
| **B3** janitor leg 1 | ✅ VERIFIED | `design.md:635` "Census incomplete ⇒ **MEASURE with ownership UNKNOWN (never a no-op); exit 3 ONLY on `--apply`** … the superseded WHOLE-pass-NO-OP shape is retired"; `:653` measure-pass runner named (hourly maintenance schedule, invocation-agnostic) | `test-strategy.md:458` single shape | 🟢 optional: OI-11 rationale rows (`decisions.md:1175`/`:1212`/`:1232`, `design.md:1054`) still say "the whole pass is a no-op … unmeetable" with no pre-fix stamp; `decisions.md:1350` says the B3 fold un-blocks OI-11 — two live rows disagree on OI-11's present status; `:1175`/`:1212` point at blank `design.md:1047` (rulings block is `:1054`) *[closed at approver-002: those rows now cite `design.md:1054`; OI-11 stamped at `decisions.md:1175`/`:1212`/`:1218` — `:1232` still un-stamped (closing D-7)]* |
| **B4** stage sweep = follow-up | ⚠️ **NOT fully landed** | Statement VERIFIED at `test-strategy.md:667`, `design.md:1301` ("(b) stage-time sweep in `stage.sh` = **NAMED FOLLOW-UP, not v1**"), `decisions.md:869` ("[SE-1 / approver iteration 001: (b) the stage-time sweep in `stage.sh` = NAMED FOLLOW-UP, not v1; v1 runners = the giter pre-merge leg + the pytest pack ONLY.]"), `test-strategy.md:119` lead clause. **NOT LANDED:** `:119` tail + `:576` (quoted above) | `design.md:1280` = clean reference form | Grep-blind: neither clause carries a `stage.sh` token — hence CHECK 2's letter is met while the substance is not |
| **D-1** | ✅ VERIFIED | `plan-overview.md:230` "**Ordering constraints (binding — ATOMIC IN-BRANCH):**"; `:236` "The patch (a)+(c) … lands **ATOMICALLY WITH THE MODULE IN THIS BRANCH** — `disk_class_budget.py` **EXISTS** in our tree … (b) is NOT in this lane — it rides the Emperor's budget bump (Phase 7). Following the after-merge form leaves the exec…"; `design.md:710` "**Sequencing rule (binding — SUPERSEDES the architect §3.7 merge-then-patch order; leader M2)**"; `design.md:657`/`:659`/`:661` atomic in-branch | `plan-review.md` cycle-3 D-1 definition | Cells corrected: `design.md:1433`, `decisions.md:1151` (pointer now `design.md:1433`); Bar check `decisions.md:1325` stamped **[SUPERSEDED cycle 3 + addendum]**; four D-1 phrase families raw = 0 |
| **D-2** "(a)+(c)" | ✅ VERIFIED at the cited sites — one shorthand residual | 18 fixed-form sites incl. the nine (`plan-overview.md:156` "(a)+(c) ATOMICALLY … ((b) is NOT in the ceremony — it rides the Emperor's budget bump)") | — | `guideline-plan.md:273` (M2 CLOSED disposition row) still reads "(a)/(b)/(c) **ATOMICALLY with the module in-branch**" — a one-token imprecision that literally implies (b) lands in-branch. 🟢 optional (it is a review-record disposition row, not a task spec) — one-token fix |
| **D-4** `password_candidates` | ✅ VERIFIED | `plan-overview.md:142` + `design.md:1273` lists identical | `tests/unit/test_credential_literal_scan.py`: `classify :387` → `find_occurrences :476` → `scan_text :492` → `tracked_files :545` → `scan_tree :557` → **`password_candidates :894`** → `scan_tree_for_pinned_credentials :967` | Plan order == source order; `ephemeral_files` correctly marked NEW |
| **Hygiene** | ✅ VERIFIED | `guideline-plan.md:276`/`:531` → `test-strategy.md:510` (M-KILL-1′) / `:514` (M-GUARD-3); `decisions.md:1320`/`:1321`/`:1323` re-measured (live 0); §13 bracket `:1270`; §2M/§2N disambiguated `:1260`/`:1300`; `plan-review.md` cited as 423L and **is** 423L | — | **Marker-stamp revert HELD** — see census below |
| Leader-accepted residuals | ✅ in place | `decisions.md:712`/`:987` keep "per-checkout root determination" as append-only history; "41 commits ahead" only inside the architect-measurement frame (`design.md:1254`, `test-strategy.md:550`) | — | Not flagged (leader-accepted) |

### Reviewer's own grep counts (eight planner docs) — live-asserting 0 everywhere

| Family | Reviewer raw (lines) | **Live-asserting** | Note |
|---|---|---|---|
| `applied only AFTER` · `applied after the merge` · `lands only after` · `does NOT exist on our base` | 0 / 0 / 0 / 0 | **0** | D-1's four phrase families are gone from the set |
| `daemon-wide` · `fail-closed refuse` · `REPO_ROOT` · `executability=NOT_EXECUTABLE,` as `+` line · `merge-second` · `after-strip` | 5 · 7 · 25 · 0 · 11 · 5 | **0** | raw deltas vs the council's counts (19 / 7 / 12) are fold-record/self-row additions, not classification changes; every hit is rejected-rationale / quoted-retired / review-record / count-row |
| `checkout root` | 5 | **0** | `design.md:84` is the negation itself; `design.md:27` quoted-and-reconciled; `decisions.md:712`/`:987` accepted-residual |
| `report-only` (as a switch value) | 51 | **0** | negation / struck quote; the reconciler's REPORT-ONLY is ruled behaviour, not a mode |
| `WARN` (kill-switch context) | 9 | **0** | negations (`guideline-plan.md:127`/`:243`) + legit WARN-once rows + fold records |
| `stage.sh` as v1 credential sweep (exact path / bare) | 23 / 98 | **0 by literal token** | **but 2 token-less live clauses — see B4 residue** |
| `stage-time tracked sweep` / `second net` (council's added probes) | 6 / 5 | **2 live** | `test-strategy.md:119` (tail) and `test-strategy.md:576`; the other hits are the detector sense of "second net" (`design.md:747`, `decisions.md:349`) and the stamped/follow-up records (`design.md:1280`, `decisions.md:844`, `:1308`) |
| janitor leg-1 no-op (census-incomplete ⇒ no-op) | 8 | **0** | OI-11 rationale rows, temporally framed "before then" |

### Integrity and marker census

| Check | Result |
|---|---|
| Wanderer block `inventory.md:7-230` md5 | ✅ `75732a930a4fa91ef9a9f0c079ef53d0` |
| `architecture-recommendation.md` md5 | ✅ `0b0addf8ec2335ab7df0e0eba507f581` |
| `plan-review.md` md5 (423L, untouched by the lane) | ✅ `b905b081a347e04badf9da1885c800c1` (this append changes it by design; new digest reported) |
| Line counts | ✅ all ten match; total 6,210 |
| Live marker census | ✅ exactly **2 `[EMPEROR-DECISION]`** (`plan-overview.md:330` byte budget, `:331` A3 write-time refusal) + **7 `[PENDING-SIBLING-CONFIRM]`** (`:332`–`:338`, S1–S7); registers agree (`decisions.md:931` "9 (2 + 7 + 0)", `test-strategy.md:662`/`:666`–`:668`, `design.md:1500`) |
| Historical stamps ∩ live-marker lines | ✅ **0** — 29 historical stamps (26 in `decisions.md`, 3 in `design.md:1194`/`:1198`/`:1200`); **the four-stamp revert HELD** |
| Scope creep in the two folds | ✅ none (M4 = CG-5 v1.1 confined follow-up; M7 ruled; SE-1 partial; SE-3 minimized; (a)(c) in-branch / (b) Emperor; CG-3 split; writers 2+2) |

### New findings

| # | Class | Site | Evidence | Fix |
|---|---|---|---|---|
| **1** | 🔴 **Critical gap (the one)** | `test-strategy.md:119` tail; `test-strategy.md:576` | stage-time tracked sweep enumerated as a live leg / "the second net", unstamped, against leader blocker B4 and the cell's own prohibition | delete from the enumeration, or stamp "= NAMED FOLLOW-UP, not v1"; fix the "control;" splice at `:119`; re-grep `stage-time tracked sweep` + `second net` → live 0 |
| 2 | 🟢 Optional | `guideline-plan.md:273` | "(a)/(b)/(c) ATOMICALLY with the module in-branch" — literally implies (b) lands in-branch | "(a)+(c)" |
| 3 | 🟢 Optional | `decisions.md:1175`/`:1212`/`:1232`, `:1350`; `design.md:1054` | OI-11 rationale rows un-stamped vs "the B3 fold un-blocks OI-11"; `design.md:1047` pointer blank | stamp the pre-fix state; re-point `:1047` → `:1054` *[CLOSED at approver-002 — pointer fixed; OI-11 stamped except `decisions.md:1232`]* |
| 4 | 🟢 Optional (ledger prose, pre-existing) | `decisions.md:1107`, `:940`, `:1323`; `design.md:1103` vs `:1500` | count drift ("8 (1 + 7)" vs 9; "×1" vs "×2"; "30 excl." vs 29) | align to 9 (2 + 7 + 0) |
| 5 | 🟢 Optional (pre-existing) | `guideline-plan.md:293`; `plan-overview.md:91` | stale line-count citations ("1,490"/"512" vs 1,516/526; "1,261") | refresh |

**Scope expansion: none.**

### Summary for a non-author

Both folds landed: B1 (repository-root anchor with the nested-anchor fail-safe, markers unmoved), B2 (the gate never degrades — no WARN, no report-only), B3 (census-incomplete ⇒ MEASURE with ownership UNKNOWN, never a no-op), B4's ruling text at its four named sites, D-1 (atomic in-branch, explicitly superseding the architect's merge-then-patch, with both false cells corrected and the Bar check stamped), D-2 at every cited site, D-4 (source-ordered lists with `password_candidates` restored), all hygiene items, all three md5s, all ten line counts, the 2 + 7 live-marker census, and the marker-stamp revert — all independently confirmed by two readers and by the reviewer's own greps and reads. One blocker fold is incomplete: the B4 cell at `test-strategy.md:119` states the ruling in its lead clause and then, one sentence later, re-lists the stage-time tracked sweep among the remedy legs, and `test-strategy.md:576` calls it "the second net" with no stamp; both are invisible to the literal `stage.sh` grep. Nothing in tasks, exit criteria, tests or file edits depends on them, so the fix is two clauses — delete or stamp the sweep in both, fix the "control;" splice, and re-grep with `stage-time tracked sweep` + `second net` — and on that re-check returning live 0 the set is sign-off ready, with no further review cycle required. Everything else is 🟢 hygiene: the "(a)/(b)/(c)" shorthand at `guideline-plan.md:273` that should read "(a)+(c)", the un-stamped OI-11 rationale rows and their blank `:1047` pointer, ledger count prose, and two stale line-count citations.

### Provenance

- Council: `coding` (Round 0 + Round 1) and `agentic` (Round 0 cut at the 1-hour hard cap mid-grep — partial, counted as a result; Round 1 complete); both read every cited line; no read-only violations; parent-error flag cleared; manifest removed. Governor filed a minor anomaly: `shared_meta_kv` rejects large manifests with an opaque "metadata operation failed".
- Reviewer cross-check: independent `grep -n` counts over the eight planner docs (15 families + 2 added probes), direct reads of `test-strategy.md:119`/`:576`/`:667`, `design.md:84`/`:182`/`:635`/`:653`/`:710`/`:1280`/`:1301`, `guideline-plan.md:243`/`:247`/`:273`, `decisions.md:869`/`:1151`/`:1325`, `plan-overview.md:230`/`:236`/`:142`, own marker census across all ten docs, and the historical-stamp ∩ live-marker intersection (0).

---

## Closing confirmation — approver-002 fold

**Date:** 2026-12-05 · **Mode:** 🔴 Deep-Review — closing governor council `cf8f8d73-9b9b-41f0-8f5a-45e75d2b8632` (`review-council-ephemeral-split-cl`), councilors `agentic` + `coding` (the only two canonical models in `<allowed_models>` — dedup capped the council at 2), strictly read-only (no writes, no git) · **Target:** 10 docs / 6,452L, HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71`, **FROZEN** · **Standard:** the reviewer's own sign-off condition (both B4 clauses stamped, splice repaired, probes live 0) + a light regression check on the two new rulings A-1 / A-2 · **Reviewer cross-check:** own probe greps, direct reads of every B4 clause, A-1 (ii), the reconciler binding, the two new 🟡s and the D-5 path erratum, own marker-block digest, and the three stale citations in this file refreshed.

### GATE'S FINAL VERDICT: ✅ APPROVED-WITH-NOTES — sign-off condition MET; no critical gap; notes non-blocking and enumerated

**Unanimous** (both councilors APPROVED-WITH-NOTES; no dissent on the verdict). The reviewer concurs: the condition I set at the union pass is met by my own reads and greps, the two new rulings land without contradicting B1/B2/B3, every survivor verifies at its line, the mutation ↔ leg cross-check closes at 0 undefined, and integrity is exact. **The set is sign-off ready on the frozen text.** The notes below are hygiene — none touches a task, exit criterion, ruling, test id or file-edit list. Recommended fold order if the set is touched once more: D-5 → D-1 → D-2 → the hygiene sweep.

### The sign-off condition (reviewer-defined) — MET

| Sub-condition | Status | Reviewer's read |
|---|---|---|
| `test-strategy.md:119` tail — sweep removed from the enumeration / stamped | ✅ | "Negative control: **at HEAD the ONLY runner is the pack (~54 s) — nothing in the release lane runs it** ⇒ the v1 addition is the giter pre-merge leg (leader L7) ONLY, plus the named residual; the stage-time sweep is a NAMED FOLLOW-UP (SE-1); the write-time refusal's precondition (module move) is MET — still a named follow-up" — lead clause "do NOT list it as a v1 runner anywhere in this file." now consistent with its tail |
| "control;" splice repaired | ✅ | the dangling "control;" is gone; the tail now opens "Negative control:" |
| `test-strategy.md:576` stamped | ✅ | "the stage-time tracked sweep = **NAMED FOLLOW-UP, not v1** (SE-1) — the v1 second net is the giter pre-merge leg; the ephemeral enumeration is **vacuous at stage** … stated as the named residual" |
| `research-findings.md:70` stamped | ✅ | "ONE v1 runner is added (the giter pre-merge leg); the stage-time tracked sweep is a NAMED FOLLOW-UP (SE-1) — not v1" |
| Probes → live 0 | ✅ | reviewer greps over the eight planner docs: `stage-time tracked sweep` 5 raw / **0 live** (`design.md:1280`, `decisions.md:844` SE-1-stamped, `decisions.md:1308` closure record, `test-strategy.md:576`, `research-findings.md:70` — all follow-up form); `second net` 5 raw / **0 live** (four detector-sense — `design.md:747`, `decisions.md:41`/`:349`, `research-findings.md:15` — plus the corrected `test-strategy.md:576`); `stage-time` minus follow-up wording: only the exit-78 leg, the SE-1 ruling row, the git-hook question and retired `[OPEN-STAGE-LEG-SHAPE]` rows |

### Per-item verification

| # | Item | Status | Evidence (reviewer read unless marked) | Note |
|---|---|---|---|---|
| 1 | B4 residue | ✅ **VERIFIED — MET** | the three clauses above | Grep-blind before; now token-visible and stamped |
| 2 | A-1 activation switch | ✅ VERIFIED | `design.md:182` "AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/` (read once per process, cached with the manifest). Absent the ignore line ⇒ NO redirect ⇒ UNMATCHED ⇒ DURABLE (status quo; nothing moves). The ignore line is therefore the per-repository opt-in switch … PROOF: redirect set ≡ ignore-rule set by construction … Follow-up (owner: each project's lane)"; `design.md:322` "The bash reconciler applies the SAME two conditions as the router — root anchor (§2.2 (i)) AND the ignore line (§2.2 (ii)); it is bound explicitly"; `design.md:41`/`:58`/`:387`, `plan-overview.md:295`/`:55`/`:228`/`:231` (council); `test-strategy.md:706` leg `test_redirect_requires_ignore_rule`, `:707` `M-IGNOREGATE-1` (council) | No B1 contradiction (§2.2 is conjunctive); no B2 contradiction (no new env var, no downgrade, no WARN/report-only row); **one new 🟡 — D-1 below** |
| 3 | A-2 event semantics | ✅ VERIFIED | `design.md:651` one kind `run-residue`, append-only (S4), delta semantics (`bytes_total` = DELTA reclaimed this pass; ZERO on measure-only; emit only when delta > 0 — council dual read; reviewer read the events paragraph); `:649` five `as_dict()` keys, no `bytes_per_hour`; `test-strategy.md:710-712` the three legs (council) | Consistent with B3 (measure-only still records; never a no-op) and S4; sibling floor figure exact (council verified `disk_velocity.py` at HEAD) |
| 4 | Survivors B-2/C-5, B-3, B-4, B-5, C-1, C-2, C-6 | ✅ ALL VERIFIED (council ×2) | B-2/C-5: `design.md:772` "EXEMPT (already-ephemeral-by-ignore) … `.gitignore:96`"; `plan-overview.md:126` lacks `gen_tool_usage_allowlists.py` (ONE re-pointed + THREE exempt). B-3: `design.md:1510` cascade to §4.4/§4.5/§4.6/§11.1/§11.2/§12; six `CORRECTED iteration 002` stamps (`design.md:542`/`:555`/`:570`/`:1060`/`:1080`/`:1510` — reviewer grep count 6). B-4: `decisions.md:845` "tie ⇒ read M (mirror) + a `shadow_tie` diagnostic log"; `test-strategy.md:46`/`:320`. B-5: `test-strategy.md:483` → `test_live_lane_subtree_never_reclaimed` (defined `:714`) + `test_ownership_unknown_refuses` (`:372`). C-1: `plan-overview.md:336` "FACTUALLY WRONG but CONSERVATIVE: a census reader exists outside the daemon (`retire_stage_trees.sh:39-42`, `:282-295`)". C-2: `design.md:653` "no in-tree scheduler exists". C-6: 49 ids / 50 rows; `design.md:960` "§8.6 (revised)"; `:1424` "## 15"; `M-ROUTER-3` legs §12.1; `inventory.md:529-531` "§A.5 … is a WRITE site" | No survivor contradicts a prior ruling; §4 ↔ §7 set-diff = ∅ |
| 5 | Reviewer's notes | ✅ VERIFIED | `guideline-plan.md:273` "(a)+(c) ATOMICALLY with the module in-branch"; OI-11 stamps (`decisions.md:1175`/`:1212`/`:1218`, `test-strategy.md:373`, `design.md:1054`/`:1472`); `design.md:1047` now blank and the four rows cite `design.md:1054`; ledger 9 = 2 + 7 (`decisions.md:931`/`:1107`, `test-strategy.md:662`, `design.md:1500`); `guideline-plan.md:293` line-count ledger exact | Residual 🟢: `decisions.md:1232` un-stamped (D-7); stale line-count cites (D-6) |
| 6 | Mutation ↔ leg cross-check | ✅ VERIFIED (council ×2; 4 spot-checks) | 50 rows (48 §4 incl. retired + 2 addenda); 14 gap-closed rows whose leg counts sum to 22; §12.1 defines 22 legs; **0 undefined**; 9 re-pointed. Spot-checks: `M-ROUTER-3` (`:477` → `:729-730`/`:752-753`), `M-JANITOR-1` (`:483` → `:714`/`:372`), `M-IGNOREGATE-1` (`:707` → `:706`), `M-GATE-1` (`:479` → `:454`) | Binding totals correct; 🟢 D-3 (tally sentence), D-4 (addenda not in §7) |
| 7 | Integrity + census | ✅ VERIFIED | see table below | Historical ∩ live = 0; four-stamp revert held |

### Integrity + census

| Check | Result |
|---|---|
| Wanderer block `inventory.md:7-230` md5 | ✅ `75732a930a4fa91ef9a9f0c079ef53d0` (reviewer-measured) |
| `architecture-recommendation.md` md5 | ✅ `0b0addf8ec2335ab7df0e0eba507f581` (reviewer-measured) |
| `plan-review.md` before this pass | ✅ `b9c6fe3bd497f641150d899e174400d1` (503L) — untouched by the lane (reviewer-measured); refreshed below by the citation edits + this append |
| Marker block `plan-overview.md:330-338` md5 | ✅ `43e65b682c5c277e65332bd0a39a01dc` (reviewer-measured) — changed solely for the S4/S5 re-stamp; the other seven rows (`:330`–`:334`, `:337`, `:338`) carry the same marker / S-number / question as the mirrors `decisions.md:927-938`, `test-strategy.md:666-668`, `architecture-recommendation.md` §2.3 (council ×2) |
| Line counts | ✅ all ten match; total 6,452 |
| Census | ✅ 2 `[EMPEROR-DECISION]` + 7 `[PENDING-SIBLING-CONFIRM]` (`plan-overview.md:339` "9 (1+1+7)"; `decisions.md:931` "9 (2 + 7 + 0)"; `test-strategy.md:662`; `design.md:1500`) |
| Historical ∩ live-marker rows | ✅ 0 |
| Scope creep | ✅ none (M4 widened · M7 ruled · SE-1 partial · SE-3 minimized · (a)(c) in-branch / (b) Emperor · CG-3 split · writers now 1 re-pointed + 3 exempt per B-2/C-5) |

### Notes — non-blocking, in recommended fold order

| # | Class | Site | Evidence | Fix |
|---|---|---|---|---|
| **D-5** | 🟡 **most actionable** — unit-file path erratum introduced by the 002 fold | `test-strategy.md:706` | the A-1 gate leg cites `tests/unit/test_ephemeral_router.py`; the pack row `:449`, the B1 leg `:695` and 11 other sites cite `tests/unit/services/test_ephemeral_router.py` (reviewer grep: non-services ×1, services ×13). As written the leg lands outside the path the `ephemeral_router_unit_test` pack enumerates ⇒ a silent coverage gap if copied at implementation | one token → `tests/unit/services/test_ephemeral_router.py` |
| **D-1** | 🟡 | `design.md:403-405` vs `:445` | refusal fix line "write to the mirror path above (the router maps … automatically)"; the manual `mkdir -p … && mv` line is given only "when the redirect is OFF" (the kill-switch). Under A-1, in a checkout **without** the `/.ephemeral/` line the gate still refuses (SE-2 keeps it active with a root `.agents/`, `:853`; classifies "against the manifest", `:420`) but the router will **not** redirect — the primary fix line is false there. Not a blocker for this repo (the ignore line is the first commit, `plan-overview.md:228`/`:231`); the "amend the manifest" alternative remains | one sentence: "when the redirect is inactive for either reason (kill-switch OFF or condition (ii) absent), the fix line is the manual mkdir/mv" |
| **D-2** | 🟡 | `decisions.md:928` (S5 cell) | still carries the pre-C-1 rationale ("no reader exists outside the daemon ⇒ … fail-closed") while `plan-overview.md:336` and `test-strategy.md:668` carry the correction | re-stamp "[S5 rationale corrected — approver 002 C-1]" |
| D-7 | 🟢 | `decisions.md:1232` | one OI-11 row un-stamped | stamp |
| D-3 / D-4 | 🟢 | `test-strategy.md:810`; §7 `:580-624` | §12.3 tally "37 defined / 13 undefined" vs table 35 OK + 14 GAP-CLOSED + 1 RETIRED; `M-ROOTANCHOR-1` / `M-IGNOREGATE-1` never enter §7's receipt list | fix the sentence; add the two addenda to §7 |
| D-6 | 🟢 | ≈12 sites (`plan-overview.md:62`, `inventory.md:507`, `research-findings.md:93`/`:100`, `decisions.md:1126`, `design.md:1426`/`:563`/`:1058`/`:1194`, `plan-overview.md:390`/`:402`, `guideline-plan.md:5`) | stale line-count citations (e.g. "plan-review.md (423 lines)" vs 503; "design.md (1,261 lines)" vs 1,516); the canonical ledger `guideline-plan.md:293` is exact | refresh from the ledger |
| D-8 | 🟢 | `test-strategy.md:391`/`:520` | "bytes_total POSITIVE" is true only because A-2 emits the event exclusively when delta > 0 | wording |
| Cosmetic | 🟢 | `design.md:960`/`:964` | §8 runs §8.4 → §8.6 (revised) → §8.5 — ordering only | reorder |

**Scope expansion: none. No critical gap.**

### Citation refresh in this file (reviewer's own artifact)

The planner routed three citations here that now pointed at renamed/blank targets; refreshed in place: `plan-review.md:92` "§8.3" → noted as **§8.6** (renumbered at approver-002); `:451` and `:490` — the "`design.md:1047` pointer blank" note marked **CLOSED at approver-002** (the rows now cite `design.md:1054`; OI-11 stamped except `decisions.md:1232`). No other text in this file was altered.

### Summary a non-author can act on

The ephemeral-split plan set is **approved** by the review gate. The one thing that blocked closure — two sentences still describing the stage-time credential sweep as a v1 runner — is fixed everywhere it appeared, and the probes that caught it (`stage-time tracked sweep`, `second net`) now return live 0 by the reviewer's own grep. The two new rulings check out: the ephemeral redirect activates only in checkouts whose root `.gitignore` carries `/.ephemeral/` (reconciler bound to both conditions, a gate leg proves a checkout without it keeps today's behaviour, no report-only path), and the janitor reports only bytes actually freed this pass — silent on measurement-only runs — matching the sibling disk-velocity contract. All seven survivor fixes, the 50-row / 22-leg cross-check (0 undefined), all four md5s, all ten line counts and the 2 + 7 census verify exactly as frozen, and two independent reviewers plus the reviewer's own reads agree. What remains is non-blocking: a wrong unit-test path token introduced by the fold (fix before implementation copies it), a refusal fix-line that assumes the router will map the path in a project that hasn't adopted the ignore line (one sentence), one ledger cell lagging its mirrors (one clause), an off-by-one tally sentence, and a dozen stale line-count references. **Proceed to implementation on the frozen text; fold D-5 first if the set is touched once more.**

### Provenance

- Council: 2 councilors (only two canonical models exist in `<allowed_models>`; dedup forbids same-model duplicates — the requested 4 could not be honored without destroying independence); both reports complete, read-only (reads, greps, `md5sum`, `wc` only; no writes, no git, no inter-instance actions); no lingering councilor; parent-error flag cleared; manifest removed.
- Reviewer cross-check: probe greps over the eight planner docs; direct reads of `test-strategy.md:119`/`:576`/`:706`/`:449`/`:695`, `research-findings.md:70`, `design.md:182`/`:322`/`:403-405`/`:420`/`:445`/`:649`/`:651`, `decisions.md:928`, `plan-overview.md:336`; own md5 of the marker block and the three frozen files; three in-place citation refreshes in this file.
