# ephemeral-split — Test Strategy

**Commission:** ephemeral-split — wave 1 (design + plan documents only; no code, no tests run, no prompt edits, no git mutations)
**Worktree:** `/home/nea/ensemble-src-wt-ephemeral-split` (branch `feature/ephemeral-split`, **base `5a4fc688b54dd9adebd01a70de97093083e27fbe` (design baseline), fast-forwarded to `6e27995e2b16e7aa64d0a1132b670d1554301b71` (= `origin/latest` at rebase time; contains the architect's `772d1e8cb`; tip = "docs(sonic): HANDOFF — re-dispatch #1 (v0.32.27)")** — 66 commits ahead of the design baseline)
**Author:** worker via plan-creation (test-strategy planner)
**Date:** 2026-12-05 — **REV 4: architect fold + REVIEW CYCLE 1 fold applied** (plan-review.md, 423 lines — cycle-1/2/3 delta sections included; N-1…N-9 verified, D-1 carried; decisions.md §2L dispositions) (architecture-recommendation.md, 411 lines, READ IN FULL — binding where it rules; leader rulings L1–L7)
**Output:** `.agents/shared/planning/ephemeral-split/test-strategy.md` — ONE file; no file outside the planning dir is owned here.
**Binding sources, in order:** `architecture-recommendation.md` (architect rulings + 26 named holes) → `decisions.md` §2B (leader superseding rulings) + leader rulings L1–L7 → `design.md` REV 2 → `inventory.md` (wanderer report + leader's folded **Manifest class list v1** at :288-345) → `plan-overview.md` / `guideline-plan.md` / `prompt-notes.md`.

> **ANCHOR RULE (binding, leader):** sibling file:line anchors are written `<anchor> @6e27995e` — **re-anchored against OUR HEAD** after the fast-forward (the architect read them at `origin/latest 772d1e8cb`; the sibling files moved again in the 66-commit fast-forward). **Tests pin BEHAVIOUR and name the sibling module/function — never a sibling line number** (the anchors are documentation, not test inputs; §5 F-21 makes a drifting pin fail loud).

---

## 0. Verified facts this strategy is built on

### 0.1 Carry-overs from REV 1/2 (still true at HEAD `5a4fc688b`)

| # | Fact | Where verified |
|---|---|---|
| V-1 | `write_file`: resolve → `_check_prompt_artifact_write` — hook gap = the :1978→:1985 window | `daemon/tools/filesystem.py` :1970–:1991 |
| V-2 | `edit_file` identical shape — resolve :2458, guard immediately after | `daemon/tools/filesystem.py` :2455–:2470 |
| V-3 | `WALK_ALLOWED_HIDDEN_DIRS = frozenset({".agents"})` at :142–:144 + the "KEEP hidden dirs hidden" comment | `daemon/tools/filesystem.py` :138–:144 |
| V-4 | `tests/unit/services/`, `tests/unit/tools/`, `tests/integration/` exist | `ls` |
| V-5 | The credential pack is at **`test/packs/credential_literal_scan_test.sh`** (no "s"), row `credential_literal_scan_test` (PACKS.md:6320-6328), `timeout 900` documented override | `ls test/packs/`, `.agents/tester/PACKS.md` |
| V-6 | `_systemctl_guard.py` documents the 2026-11-18 raw-substring triple outage; scanner private (`_scan_segments` :839, `_scan` :950) | `daemon/tools/_systemctl_guard.py` |
| V-7 | `stage.sh` exit codes 0/1/78; no dry-run machinery | `scripts/upgrade/stage.sh` :110–:114, :194–:207 |
| V-8 | PACKS.md registration-block house format live-verified | `.agents/tester/PACKS.md:1–13` |
| V-9 | `RESULT: PASS\|FAIL\|TIMEOUT` at `test-pack-execution.md:57`; one-pack-per-worker + dual-layer timeout at `rule.md:19` | `grep` |
| V-10 | `tests/shell_continuation_scan.py` — standalone-checker placement precedent | `ls` |
| V-11 | Mutation-matrix pack precedent `tests/packs/preflight_mutation_matrix_test.sh` | `ls tests/packs/` |
| V-12 | No `ephemeral` machinery in `daemon/` yet | `grep -rn` |
| V-13 | **CHANGED at the rebase:** the sibling's disk modules are now **IN our tree** (`scripts/maintenance/disk_class_budget.py` etc. all present at `6e27995e`) — they were ABSENT at the design baseline `5a4fc688b`. The janitor's sibling-facing legs therefore become **enforceable** on this branch (no longer presence-keyed skips), except where a module is genuinely absent. | `ls scripts/maintenance/` at `6e27995e` |

### 0.2 New verifications for REV 3

| # | Fact | Where verified |
|---|---|---|
| V-26 | **F5 — the `test-results/` trap is REAL and already fired.** `.gitignore:68` ignores `test-results/*`, yet **40 files under `test-results/` are TRACKED** (`git ls-files -- test-results \| wc -l` = 40). An ignore rule neither untracks nor prevents a later `-f`. ⇒ L2 (`git ls-files -- .ephemeral` empty) must be a **STANDING leg** (every gate run AND every stage), never a one-time proof (architect F5, T8). | *verified in this worktree* |
| V-27 | **F2 — roster correction: 16 denied ⇒ 13 bash-only + 3 with NO write path.** 13 agents deny `write_file`/`edit_file` but ALLOW `bash` (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper). **3 deny `bash` as well** — `maintenancer`, `project-manager`, `skill-keeper` ⇒ **no file-write path at all** through the standard tools. The mandate's "16 bash-only writers" over-counts by three (architect F2). **REV-1/REV-2's "16" is CORRECTED everywhere in this document.** | architect F2 `[AV]` (parsed every `agents/<name>/meta.json`); my own earlier scan confirmed the 16-denial set |
| V-28 | **Four seams (architect F4).** (a) `bash` — string→shell / list→exec (`daemon/tools/bash.py:1315`, exec :1506, shell :1516, `input`=stdin); (b) **`proc_run`** — background (`daemon/tools/proc_tools.py:1721/:1731`; `asyncio.create_subprocess_exec` verified) whose guard import is **FAIL-OPEN on import error (N9) — must NOT be inherited**; (c) **`service_start`** — detached, daemon-surviving, **no command guard anywhere in that track**; (d) **`doc_commit_service`** — daemon-internal git via `subprocess.run(shell=False)`: `["add","--",*paths]` at :422, `["commit","-m",msg,"--only","--",*paths]` at :444 (both verified) — it **never passes through the bash tool**, so it is invisible to any bash-seam guard; its `DOC_PATH_DENYLIST` :98–:104 lists `.agents/` but NOT `.ephemeral/` (verified). | architect F4 `[AV][C]` + local reads |
| V-29 | **The kill-switch table (architect §5) — D-7 is a DEFECT, §9.2's report-only clause is STRUCK.** absent/`"1"` ⇒ router ON, tripwire ON, reconciler ON, gate **ENFORCING**, one INFO startup line. `"0"` ⇒ router OFF, tripwire **ON (trigger only)**, reconciler OFF, gate **STILL ENFORCING**, **ERROR at startup**, health field `ephemeral_redirect:"off"`, per violation = refusal + journal row + WARNING, fix line = manual `mkdir -p .ephemeral/<rest> && mv …`. Garbage (`yes`,`off`,`false`,` 0`,`00`) ⇒ treated as **ON** + ERROR naming the literal. **No value yields report-only.** Read **ONCE at daemon start from the PROCESS env**; the bash tool-call `env` overlay is NOT a channel — precedent `ENSEMBLE_FENCED_TEST_CONTEXT` ambient-only (`daemon/tools/bash.py:1379-1387`, verified verbatim). | architect §5 `[C]` + local read |
| V-30 | **The reserved class row already EXISTS — re-anchored.** `scripts/maintenance/disk_class_budget.py` carries `class_key="ephemeral-dir"` — `measured_bytes=None`, `byte_budget=0`, `measured_label="UNMEASURED"`, `guard="reserved — class name held for the .ephemeral/ commission…"`, `needs="owned by the .ephemeral/ commission (5f863964)"`, **`executability=NOT_EXECUTABLE`** (a NEW field the architect did not have — see V-30b) — the row now spans `:386-399` (`class_key` at `:387`) **@6e27995e** (the architect's anchor `:333-344` was at `772d1e8cb`). ⇒ **ONE class key, EDITED IN PLACE; never a second key** (`ephemeral-agent-artifacts` ruled out — a second spec). | architect F1/§3.1 `[AV][J]` + verified read-only at `6e27995e` |
| V-30b | **`BudgetEntry` gained an `executability` field at the rebase.** `class BudgetEntry` `:222` @6e27995e now carries `executability: str = NOT_EXECUTABLE` (`:233`), validated in `__post_init__` (`:235-237`); the sibling added `test_drift_tripwire_executability` (`tests/unit/test_disk_class_budget.py:430`) and the revision guard pins `"ephemeral-dir": "not-executable"` (`tests/unit/test_resource_threshold_response_revision.py:48`). **Our registration patch MUST preserve/consider `executability`** — it is a field the architect's diff text predates. | verified read-only at `6e27995e` |
| V-30c | **The policy doc RENUMBERED our class: it is CLASS 8, not Class 10.** `agents/ari/skills-template/resource-threshold-response.md` now reads `### Class 8 — the \`.ephemeral/\` class name — not-executable` (`:198`), Guard `:200`, Unblock `:201` (carries the `.ephemeral/ commission (5f863964)` substring the guard requires), Budget `:202`; **Class 9** = 36 /tmp test clones (`:205`), **Class 10** = leak detection (`:213`); the table row `| \`ephemeral-dir\` | … |` is at `:311`. The architect's patch (b) targeted "Class 10" ⇒ **STALE, must retarget Class 8**. PROTECTED PATHS `:100` and THE TWO EXCEPTIONS `:161` are unchanged. | verified read-only at `6e27995e` |
| V-31 | **The credential sweep's ONLY runner AT HEAD (pre-T4.3) is the pack; the v1 runners are the giter pre-merge leg + the pack (CG-3, T4.3) — the stage-time sweep is a NAMED FOLLOW-UP.** `test/packs/credential_literal_scan_test.sh` (~54 s), registered at PACKS.md:6320-6328. **Nothing in the release lane runs it** — `stage.sh` runs only PyInstaller (:272); the payload excludes `.agents/` (:487). No CI / pre-commit / hook runner exists in tree (`.github/`, `.githooks/`, `.pre-commit-config.yaml`, `core.hooksPath` all absent). | architect §6 `[AV][C]` |
| V-32 | **Shadow by NEWER (architect §7) supersedes shadow-by-PRESENCE** (design §2.6.1 / D-6). M absent ⇒ read C; M present + C absent ⇒ read M; both ⇒ compare `st_mtime_ns` (M newer ⇒ M; C newer ⇒ C; **tie ⇒ read M (mirror) + `shadow_tie` log** (leader ruling; the architect §7 'tie ⇒ C' is SUPERSEDED)). Header variants: `[ephemeral shadow of <committed>]` / `[committed copy is newer than <mirror>; mirror ignored]` / `[mirror and committed copy share an mtime; mirror used — shadow_tie]` (the leader's tie ⇒ MIRROR ruling; the architect §7 "tie ⇒ C" header is SUPERSEDED); no mirror ⇒ header unchanged. `+` marker = "the mirror shadows this entry", appended **LAST** after `/`, `@`, `*`. | architect §7 `[M][AV]` |
| V-33 | **Contextual walk allowlist + REQUIRED mirror sub-budget (architect §7).** `.ephemeral` is traversable ONLY as the **sibling of a `.agents` directory** (`(current/".agents").is_dir()`) ⇒ `<checkout>/.ephemeral` walkable, `<checkout>/src/.ephemeral` NOT; near-misses `.ephemeral-x`/`.ephemerals` pruned (pin test `tests/unit/test_filesystem_walk_guardrails.py:160-197`). A **mirror sub-budget (files + bytes) with `stopped_reason=ephemeral_budget`** is REQUIRED: the walk sorts `dirs[:]` so `.agents` precedes `.ephemeral` by accident, and a repo-root `**/*` glob already exceeds the 10,000-candidate cap (18,110 tracked) — without the sub-budget the mirror moves truncation INTO the committed tree's share. | architect §7 `[M][AV]` |
| V-34 | **The default manifest ships INSIDE the daemon** as `daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION` ⇒ **zero `stage.sh` change, zero executor-family impact**. The DOC-PARITY TRIPWIRE is `tests/unit/test_ephemeral_default_manifest_doc_parity.py` (fenced ```yaml block anchored by `# ephemeral-default-classes-v1` in the shipped guideline). | architect §4 `[M]` |
| V-35 | **The credential classifier MOVES to a daemon module** `daemon/services/credential_literal_scan.py`; the test IMPORTS it (one truth). `.ephemeral/` = merged SECOND enumeration, source-tagged, SEPARATE counters (`ephemeral_files`/`ephemeral_text_files`), scanned FRESH each call; `>1000` stays on the tracked set; ephemeral assertion predicate = "the enumeration RAN" until the router is live; nine-shape control + negative control. | architect §6 `[AV][C]` |
| V-36 | **SLOT HAZARD — two slots are already taken.** `v0.32.26` (the sibling's release, `49411714d`) **and** `v0.32.27` (the sibling's re-dispatch #1 — the tag EXISTS locally at `6e27995e`, and the tree tip is titled "HANDOFF — re-dispatch #1 (v0.32.27)") are TAKEN. **Our slot resolves AT PUSH TIME** via `git ls-remote --tags origin` (never `git fetch --tags`); **never assume either number** — the slot must be ≥ the highest tag that exists at tagging time. The sibling merged FIRST; **we are merge-second** and must merge `origin/latest` BEFORE landing (stage freshness guard L1 requires HEAD == the integration tip). `retire_stage_trees.sh --ceremony-closed` is a **legacy no-op** (`:72-73`, flag accepted-and-dropped at `:113`), NOT a required act. | architect F1/§8 `[AV]` + local tag verification at `6e27995e` |
| V-37 | **Baseline drift (F3).** The brief's numbers reproduce at `bf4bfde6e` (2026-11-14); the TIP numbers at `5a4fc688b` are tree **18,110 / 370.24 MiB**, `.agents/` **7,274 / 179.60 MiB (48.5 %)**, ephemeral-candidate ≈**3,775 / ≈113 MiB (52 % of `.agents/` files, 63 % of bytes)**; 2,224 commits added 1,518 files / ≈36.0 MiB with ZERO deletions. Present both WITH timestamps; never average. The `evidence/ 1,329 / 57.36` and `.log 698 / 22.74` rows are **not reproducible** — report the gap. | architect F3 `[AV][INV]` |
| V-38 | **Manifest content supersedes design §1.5.** `tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (T1, 1,071 files) is **DURABLE**; `tester/RESULTS/<dated-run-dir>/**` (T7, 730 files / 16.49 MiB) is an ephemeral-class bulk shape; **the `shared/planning/**` evidence subdirs (S4) are DURABLE in v1** — the M4 correction (V-39) supersedes design §4.3's interim reading of OQ-3: the whole served planning subtree is DURABLE by construction and NOTHING under it may be redirected. The canonical content is the leader's fold (`inventory.md:288-345`). | architect F3 `[AV][INV]` + the M4 correction (V-39) |
| V-39 | **M4 CORRECTION (review cycle 1): the WHOLE `.agents/shared/planning/` subtree is DURABLE in v1.** The `planning` live_views root is `project_scoped` at `.agents/shared/planning` with **NO `required_rel_subpath` and NO `allowed_extensions`** (`daemon/config.py:5594-5661`; URL shape `/views/planning/<project_shortname>/<rel>` — `daemon/services/live_views.py:60-70`, dispatch `:1099-1100`, `:1141`, `:1205-1208`), so the ENTIRE planning tree is served; with **no `.ephemeral` fallback root in v1**, **nothing under that served root may be redirected** ⇒ `shared/planning/**` is durable. Accepted cost: planning evidence-like subdirs 749 files / 19.22 MiB + plan record `*.md` 1,663 files / 48.90 MiB stay committed. The load-bearing correction inside the class list is **`evidence/*` → `evidence/**`** (74 nested files would otherwise be unmatched ⇒ durable-by-accident). | design.md §1.7 M4 note (the M4 correction supersedes the review's original finding); inventory.md canonical class list |
| V-40 | **The four code writers are ONE re-pointed + THREE exempt (approver iteration 002, R-C5 — supersedes the review cycle 1 correction).** `scripts/gen_tool_usage_allowlists.py:12` is a **DOCSTRING example**, `--out` is **REQUIRED** (`:369`, `:390-392`), and the committed snapshot `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` is **read by `scripts/upgrade/stage.sh:506-509`** and shipped as release payload ⇒ **EXEMPT (durable by necessity)**, NOT re-pointed. The re-point is `install_audit.py:53` (+ `kms_lite_raw_row_migrate.py:63/:89/:233` together); `tool_usage_digest.py:55/:104` is EXEMPT — **ALREADY-EPHEMERAL-BY-IGNORE** (default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` = the leaf `.gitignore:96` ignores; `git check-ignore -v` confirms; 0 tracked under `digests/`; re-pointing it, or removing `.gitignore:96`, ⇒ RED); and `checkpoint_metrics.py:420` (`tool-categories.json`) stays EXEMPT by necessity (missing ⇒ every category folds into the reserved bucket). **ONE re-pointed + THREE exempt** — RE-POINT: install-audit (+ its migration script, together); EXEMPT: `gen_tool_usage_allowlists`, `checkpoint_metrics`, and `tool_usage_digest` (already-ephemeral-by-ignore). | design.md §6.5 + guideline-plan rule (e) + plan-overview T2.9 (the canonical statement, verified on disk) |
| V-41 | **Kill-switch value space RULED — NO-STRIP (leader ruling, review cycle 2 Q1).** The value is compared **exactly, on the RAW string, with NO strip / trim / coercion**: **exactly `"0"` ⇒ OFF** (router + reconciler off; the gate stays **ENFORCING** + an ERROR at startup); **every other value ⇒ ON**, and any value that is not exactly `"0"` and is not a recognised ON value — including **`" 0"`**, `0.0`, `false`, `off`, `""` — is **GARBAGE ⇒ ON + an ERROR naming the literal**. **Three value classes, one table:** (1) absent or `"1"` ⇒ ON, ENFORCING, one INFO line; (2) exactly `"0"` ⇒ router OFF / reconciler OFF / tripwire ON (trigger-only) / gate **ENFORCING** + ERROR; (3) **everything else ⇒ ON + ERROR** (`" 0"` is only consistent as garbage under no-strip). **Boot read site: the daemon-start read from the PROCESS environment** (`bash.py:1379-1387` ambient-only precedent — the bash tool-call `env` overlay is NOT a channel). At `0` the **tripwire stays ON as TRIGGER-only** (it fires the post-call check; it never prevents). The `""` row was disputed in the review — `agentic` found no empty-string statement anywhere; the leader ruled `""` ⇒ garbage ⇒ ON + ERROR. | design.md §9 table + the review's must-add #3/#4 + the leader's NO-STRIP ruling (review cycle 2, Q1) |
| V-42 | **Classifier module API (M8, review cycle 1).** The moved classifier's public names are pinned; the module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`, location-derived) becomes a **`repo_root` PARAMETER**; the nine-shape control's `tracked_files` monkeypatch retargets to the module (`:1311`); the TOKEN stays **parts-assembled** (`:148`); and the **pinned digest SHIPS IN CODE** (`:156-158`) — disclosed in the parity leg's docstring. | design.md §6 (M8 section) + the review's evidence lines |
| V-43 | **Merge-range pathspec + `git pull` + settled-index scope (M6/M7, review cycle 1, RULED).** The merge-family range check **DROPS the `.agents`-only pathspec limiter** (⇒ `-- .agents/ .ephemeral/`): a `.agents`-only pathspec can never return `.ephemeral/**`, so hard rule #25 had no input at the pre-origin point. The index/untracked legs' pathspecs are **specified explicitly**; **`D` status is allowed**; the new test `test_merge_range_with_ephemeral_first_segment_is_refused` must exist. **`git pull` is REFUSED in a checkout carrying a project `.agents/`/`.ephemeral/` root**, fix line `git fetch origin latest && git merge --no-ff origin/latest` (folded into the ONE ceremony — `agents/giter/workflow.md:188` joins `:102`); `git pull` in a checkout WITHOUT such a root is **INERT**. The settled-index check is **UNCONDITIONAL on index content within such checkouts** (not limited to `-A`/`.`/literal pathspecs); **INERT elsewhere** (Q-C resolved). *The review's own point, quoted:* "gitignored, so tracked files cannot exist in a merge" is **exactly the trap the L2 leg exists for** — 40 tracked files under `test-results/` despite `.gitignore:68`. | design.md §3.4 (M6 + M7 sections) + the review's M6/M7 rows |
| V-44 | **The review's remaining must-adds, as ruled.** The test at `tests/unit/tools/test_prompt_section_reference_integrity.py:609` exercises the regex `CROSS_AGENT_PATH_RE` (`:239`) — **BOTH regexes** (`OPERATIONAL_AGENTS_PATHS_RE` at `:255` AND `CROSS_AGENT_PATH_RE` at `:239`) must be widened BEFORE any prompt edit; the leg proves the widening lands BEFORE any prompt names `.ephemeral/` (this joins the regex-first sequencing). The refusal text is **"REFUSED … mv, do NOT rm"** (design §2.3.2). The shadow-by-NEWER **tie prefers the MIRROR and logs `shadow_tie`** (design §2.6.1). **OI-11: MEASURE proceeds with ownership UNKNOWN; exit 3 only for APPLY** (leader S5) — with no census reader the pass must still MEASURE, or the byte-budget acceptance criterion is unmeetable. **`byte_budget == 0` is pinned by a tripwire** until the Emperor rules (the measure-only state cannot silently become armed). **F-21(b) pins CONSTRUCTS, not shas** (a sha pin goes RED at stage after the Phase-7 merge). **[S5 rationale corrected (approver 002 C-1): a census reader DOES exist outside the daemon (`retire_stage_trees.sh`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply` (decisions.md:1350; design.md:635).]** | design.md disposition rows + the review's lower-severity list |
| V-45 | **Live-marker reconciliation (review cycle 1).** The ledger's §2I.2 inventory now reads **`[EMPEROR-DECISION]` ×2 · `[PENDING-SIBLING-CONFIRM]` ×7 · `[PENDING-REBASE]` ×0 (cleared) = 9 live**. The SECOND `[EMPEROR-DECISION]` is NEW: **whether the A3 write-time credential refusal enters scope** ("the split ALONE does not stop the incident class" — all three real historical exposures are durable-class files the split leaves committed). This document's §9 now reads the same 9. | decisions.md §2L.9 |

### 0.3 Supersession ledger (this document's own statements, resolved by the fold)

| REV-2 statement | Now | Resolved by |
|---|---|---|
| A-1: receipts to `.agents/tester/receipts/` | **NO new path class** — the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` | A6 (already applied in REV 2) |
| O-1: stage leg = code-level scan function | **GITER BRIEF** with the exact 10-step sequence; no code test | A5 + architect §8 |
| REV-2 §9.2 coupling: flag `0` ⇒ gate report-only | **STRUCK** — `0` keeps the gate ENFORCING (louder) | architect §5 (T3) |
| REV-2 shadow-by-PRESENCE pins | **shadow by NEWER** (`st_mtime_ns`) | architect §7 (T4) |
| REV-2 "16 bash-only writers" | **13 bash-only + 3 no-write-path** | architect F2 (T9) |
| REV-2 manifest "project-over-daemon" (whole-entry) | **id-keyed, FIELD-WISE overlay**; omission NEVER disables; explicit opt-out only | architect §4 (T5) |
| REV-2 janitor (reclaim-capable, sibling-absent) | **MEASURE-ONLY** (byte_budget==0 interlock), five legs, ONE class key `ephemeral-dir` EDITED IN PLACE | architect §3 (T6) |
| REV-2 credential extension inside the pytest module | **module moves to daemon**; the test imports it (parity test) | architect §6 (T7) |
| REV-2 marker set `[PENDING-ARCHITECTURE-VERDICT]×2`, `[PENDING-CLASSIFICATION]×6`, `[PENDING-INTERFACE-CONFIRM]`, `[PENDING-BASELINE-CEREMONY]` | **RETIRED** — §9 now carries exactly `[EMPEROR-DECISION]×1`, `[PENDING-SIBLING-CONFIRM]×7` — the re-anchor marker is CLEARED (every sibling anchor re-anchored at `6e27995e`, §0.4); the six classification rows now ship `durable` + `pending: true` (leader L4) and appear in a "first manifest review candidates" table | architect §4/§11 + leader L4 |

---

## 0.4 Re-anchor record (HEAD 6e27995e)

The giter's fast-forward **LANDED**: our HEAD is now `6e27995e2b16e7aa64d0a1132b670d1554301b71` (66 commits ahead of the design baseline `5a4fc688b`; contains the architect's `772d1e8cb`; tip = "docs(sonic): HANDOFF — re-dispatch #1 (v0.32.27)"). The sibling files are **in our tree** and **moved again** after the architect's read. **Every sibling anchor below was re-verified read-only at OUR HEAD**, and the re-anchor marker is cleared. The canonical map lives in **decisions.md §2K** (the decisions worker owns it); this record is this document's own compact copy.

| Construct | architect @`772d1e8cb` | **ours @`6e27995e`** |
|---|---|---|
| `disk_class_budget.py` — `EXPECTED_POLICY_VERSION` / `DEFAULT_POLICY_PATH` | :111 / :114 | **:123 / :126** (first mention :72) |
| `disk_class_budget.py` — `NO_OWNERSHIP_CLASSES` / `resolve_ownership` | :152 / :155-166 | **:164 / :167** |
| `disk_class_budget.py` — `class BudgetEntry` / `BUDGET_TABLE` | :178 / :238 | **:222 / :285** (+ **new field** `executability` :233) |
| `disk_class_budget.py` — reserved `ephemeral-dir` row | :333-344 | **:386-399** (`class_key` :387; `executability=NOT_EXECUTABLE` :394) |
| `disk_class_budget.py` — `LANE_OWNED_CLASSES` / `CLASS_KEYS` / `BUDGET_TABLE_BY_KEY` / `entry_for` / `evaluate_class` / `select_for_action` | :371-373 / :374 / :376 / :380 / :425 / :462 | **:428 / :431 / :433 / :437 / :482 / :519** |
| `disk_reclaim_eligibility.py` — `REGISTRATION_*` / `LIVENESS_*` / ownership VALUES / `NOT_APPLICABLE` / `UNPUSHED_PRESENT` / verdicts / `DEFAULT_STALE_AFTER_S` | :194-210 / :212-214 / :238-241 / :271 / :297 / :300-302 / :308 | **:248-264 / :266-268 / :292-295 / :325 / :351 / :384-386 / :392** (vocabulary first mentioned :66-67) |
| `disk_reclaim_eligibility.py` — `resolve_registration` / `evaluate_liveness` / `evaluate_lane_ownership` / `census_read_is_complete` / `lane_ownerships_from_kv_rows` / `evaluate_unpushed_commits` / `compute_ceiling_budget` / `select_by_bytes` | :727 / :983 / :1091 / :1244 / :1255 / :1297 / :1347 / :1381 | **:866 / :1122 / :1230 / :1383 / :1394 / :1436 / :1552 / :1586** (largest-first sort :1609) |
| `disk_reclaim_eligibility.py` — `decide_reclaim_eligibility` / `protected: bool` / `protected:path_is_in_the_protected_set` / `unpushed:<n>_commits` / `max_descendant_mtime` | :1448 / :1456 / :1486-1487 / :1516-1517 / :1814 | **:1653 / :1662 / :1700 / :1731 / :2040** |
| `disk_velocity.py` | :161/:171/:173/:189/:210/:223/:542-564/:567/:797 | **UNCHANGED** (:161/:173/:175/:189/:210/:223/`DiskEvent.as_dict()` :557/:567/:610/:797) |
| `disk_inflight_detector.py` | :535/:589/:612 | **UNCHANGED** (`ENGAGED_INSTANCE_STATES` :535, `DEFAULT_IDLE_GRACE_S` :589, `RECENT_LANE_WINDOW_HOURS` :612) |
| `retire_stage_trees.sh` | ceremony :17, held :45, removal :189, legacy :36-38 | **:17 / :45 / removal print :581 (applied summary :590) / legacy note :72-73 (flag dropped :113)** |
| policy doc — PROTECTED PATHS / Guard / exceptions / commission substring / **our class** / table row | :100 / :165 / :169 / :149 / **Class 10** :202-206 / :301 | **:100 / :157 / :161 / :201 / Class 8 :198 (Guard :200, Unblock :201, Budget :202) / :311** — **our class was RENUMBERED to Class 8; Class 9 = /tmp clones, Class 10 = leak detection** |
| tests — `test_drift_tripwire` / revision-guard pins / `NEW_MEMBERS`+`NON_EXEC_NEW` | :281-323 / :152-183 / :34-41 + :43-47 | **:372 (+ NEW `test_drift_tripwire_executability` :430) / :48 / :33 + :41** |
| `executor_family.sh` heredoc | :99-122 | **:99-126** (entries :116-121) |
| `upgrade_journal.py` / `lib.sh` / `upgrade_tools.py` | :5276 / :105 / :4932 | **SAME lines** (:5276 / :105 / :4932) — but the scripts-pin VALUE moved to `239dce4ff66d55ad8290224174f31633866664ae` (rev == floor) |

**Own-tree anchors that moved (ours, re-verified at `6e27995e`):** `proc_tools.py` guard import `:2633-2651` → **`:2623-…`** (spawn :1721/:1731 unchanged) · `stage.sh` `stage_scripts_pin_advance` call `:1081-1121` → **`:1096-…`** (:78/:203/:506/:558 unchanged; a second `local committed=` at :509) · `test_prompt_section_reference_integrity.py` `:255-273` → **UNCHANGED** (the map expected :257; the definition is still :255, the helper still :273) · `test_lcancheck_family_separation.py` `:967/:969/:1087` → **UNCHANGED** (docstring mentions at :944/:946/:948) · `test_filesystem_walk_guardrails.py` `:160-197` → **UNCHANGED** (`test_allowlist_trio_exact_name_matching` :160, the flat-allowlist pin docstring :166) · `project_skill_source/manifest.py` `:150/:168` → **UNCHANGED** (the `:216` anchor now points at a docstring line) · `giter/workflow.md` `:96` → **`:97-100`** (:102 G2 CLEAN unchanged; the landing steps :188-:194) · `_systemctl_guard.py` `_is_shell_stdin_line` `:1051-1068` → **`:1052-…`** · `api.py` health **`:7174`**.

**Own-tree anchors verified UNCHANGED at `6e27995e`:** `filesystem.py` :909/:142/:1110/:1758/:1819/:1971/:1985/:2466 · `bash.py` :1315/:1379/:1506/:1516 · `doc_commit_service.py` :98/:422/:444 · `_systemctl_guard.py` :180/:839 · credential scan :164/:545/:557/:591/:894 · the four code writers :53/:55/:420/:12 · `context_tools.py` :24 · `.gitignore` :58/:68 · `PACKS.md` credential row :6328.

---

## 1. Acceptance spine

**The acceptance criterion, carried verbatim from the leader:** **"net-new reds = 0"** — after every mutation leg is proven RED→GREEN and every mutation reverted, the lane's full pack sweep shows zero newly-red tests relative to the pre-commission baseline.

**Seams to cover — T1–T10** (each maps to the architect's ruling, the test surface §2, and the pack home §3):

| # | Seam | Architect ruling | What must be pinned | Test surface | Pack home |
|---|---|---|---|---|---|
| **T1** | **commit-intent guard (A-extended + D + C-reduced)** | §1.1–§1.3 | settled-index rule (holes 1/2/6/7); merge-family range check (hole 9); manifest-INDEPENDENT `.ephemeral/**` hard rule (hole 25); FOUR seams (bash string + argv, `proc_run` fail-closed, `service_start` fail-closed, `doc_commit_service` denylist); `-a`/`--only`/pathspec (3/4); cwd/`cd`/`-C`/`--git-dir`/`GIT_*` overlay (10–13); inert-subcommand allowlist + `-c alias.*=` (19); `fast-import`/`commit-tree` refused (21); heredoc + `input` stdin (17); the FAIL-CLOSED semantics table; the refusal TEXT; the giter-clean-tree criterion | `test_git_commit_guard.py` (rewritten) | `ephemeral_commit_guard_test.sh` |
| **T2** | **bash write side (C-reduced)** | §1.4 | tripwire = TRIGGER only (never a preventer); reconciler: NEW untracked ⇒ relocate (`os.replace` under `_canonical_path_lock`) + `[ephemeral-reconciled]`; MODIFIED tracked ⇒ **REPORT-ONLY** with the `cp`→mirror + `git checkout -- <path>` instruction (no auto-restore); idempotent; never touches a durable path; race profile (background writer re-opens ⇒ uncaught until the next gate/stage); cost legs = MEASUREMENT, not pass/fail; leader L6: the `add`-under-`.agents/` trigger is v1, gated by the same tripwire regex, and unmatched commands pay nothing | `test_ephemeral_bash_tripwire.py` + `test_ephemeral_bash_reconciler.py` | `ephemeral_bash_write_side_test.sh` |
| **T3** | **kill-switch semantics** | §5 | the full table; garbage ⇒ ON + ERROR naming the literal; read ONCE from the PROCESS env (the bash `env` overlay CANNOT flip it); **no value yields report-only**; leader L2: break-glass = NONE at runtime (the only lawful reclassification is a reviewed project-manifest override) | `test_ephemeral_kill_switch.py` (NEW) | `ephemeral_kill_switch_test.sh` (NEW) |
| **T4** | **read side + walk** | §7 | shadow by NEWER (4 cases + 3 header variants; the TIE prefers the MIRROR and logs `shadow_tie`); `+` appended LAST; glob/grep v1 = allowlist only (NO walk-root union); contextual `.ephemeral` (sibling-of-`.agents` only; near-misses pruned); REQUIRED mirror sub-budget with `stopped_reason=ephemeral_budget`; COW three amendments (seed at the hook BEFORE `check_write` + before record capture; rollback restores the MIRROR's pre-edit bytes; a durable write over an existing mirror ⇒ read prefers committed) | `test_ephemeral_readthrough.py` (rewritten) + `test_ephemeral_walk_contextual.py` (NEW) | `ephemeral_readthrough_unit_test.sh` |
| **T5** | **manifest overlay + doc parity** | §4 | id-keyed overlay; field-wise inheritance; unknown id ADDS; **omission NEVER disables**; explicit opt-out (`class: durable` re-declaration or `class: disabled` + reason/disabled_by + no other effective pattern re-matches with differing durability); loosening to ephemeral requires `regenerability_test` else fail loud; UNMATCHED ⇒ durable in BOTH layers; version token `manifest=default:<dv>+project:<pv>`; `project_version` major ≥ default's else fail loud; broken project layer ⇒ router routes NOTHING + gate refuses anchored paths LOUDLY (WARN once per root per process + refusal names the manifest path and the parse error); default ships as `DEFAULT_MANIFEST_YAML` in a daemon module (no `stage.sh` change); DOC-PARITY TRIPWIRE (id sets / id→durability maps / version / every id described; mutation-proof) | `test_ephemeral_manifest_overlay.py` (NEW; supersedes `test_ephemeral_manifest_layers.py`) + `test_ephemeral_default_manifest_doc_parity.py` (NEW) | `ephemeral_router_unit_test.sh` (+ parity leg) |
| **T6** | **janitor (measure-only)** | §3 | ONE class key `ephemeral-dir` EDITED IN PLACE (class-key set has exactly one ephemeral key); equal-share `floor(B/n)` + remainder as headroom; age = `max_descendant_mtime`/`st_btime` (mtime fallback recorded; never a bare root mtime); floors ALIASED to sibling constants (6 h / 24 h / keep-3); oldest-first over the `select_by_bytes()` set; EXCESS only; unit = deepest classified leaf; the FIVE legs (ownership UNKNOWN ⇒ refusal; census incomplete ⇒ MEASURE proceeds with ownership UNKNOWN; exit 3 only for APPLY (OI-11); liveness via the owner's engaged states + creator-PID marker; unpushed evaluated for real on the containing checkout; cleanliness = trackedness probe — tracked ⇒ blocker "durable content misfiled", not-ignored ⇒ blocker); registration = LOCAL override under the six S1 conditions, receipt-recorded, never for a registered non-canonical worktree; tap = owner terminal event; pump NEVER reclaims on age/size alone, because an owner is quiet, an untapped unit, a tracked file, any `.agents/` path, writes to git, the `.ephemeral/` ROOT, a percentage target, or a registered non-canonical worktree; root set = canonical checkout + roots outside registered worktrees; `--apply` REFUSES rc=2 while `byte_budget == 0` (leader L3 — MEASURE-ONLY); `--apply` re-checks before each removal (rc=4 became-unsafe); `run-residue` ONLY with the five `DiskEvent.as_dict()` keys, append-a-record via read-modify-write under lock; never byte-append, `bytes_total` positive; exit codes 0/2/3/4/5; the census edits (a)+(c) landed atomically in-branch ((b) is NOT in the ceremony — it rides the Emperor's budget bump) + the byte-parity leg (shell list == daemon mirror) + the STRICT census; the four-file policy bump is `[EMPEROR-DECISION]`-gated (the drift tripwire's skip predicate must NOT silently disable guarding when doc and constant disagree) | `test_disk_class_ephemeral.py` (rewritten) | `ephemeral_janitor_unit_test.sh` |
| **T7** | **credential gate** | §6 | the classifier + `.ephemeral/` enumeration move to `daemon/services/credential_literal_scan.py`; **BEHAVIOR-PRESERVING**: the nine `PINNED_NET_SHAPES` byte-identical (a PARITY test: module shapes == the test's former literal set); the test IMPORTS from the module (one truth); merged SECOND enumeration, source-tagged, SEPARATE counters, scanned FRESH each call; `>1000` stays on the tracked set; ephemeral predicate = "the enumeration RAN"; nine-shape ephemeral control + negative. **v1 runners = the giter pre-merge leg + the pytest pack ONLY; the stage-time credential sweep is a NAMED FOLLOW-UP (SE-1)** — do NOT list it as a v1 runner anywhere in this file. Negative control: **at HEAD the ONLY runner is the pack (~54 s) — nothing in the release lane runs it** ⇒ the v1 addition is the giter pre-merge leg (leader L7) ONLY, plus the named residual; the stage-time sweep is a NAMED FOLLOW-UP (SE-1); the write-time refusal's precondition (module move) is MET — still a named follow-up | `test_credential_literal_scan_module.py` (NEW parity) + the existing sweep legs | existing `test/packs/credential_literal_scan_test.sh` (V-5) |
| **T8** | **standing L2 leg** | F5 | `git ls-files -- .ephemeral` empty is a STANDING leg — every gate run AND every stage; precedent pinned (40 tracked under `test-results/` despite `.gitignore:68`) | `test_ephemeral_leak_gate.py` (standing-L2 leg) | `ephemeral_split_gate_test.sh` (L2 in every run) + the stage brief |
| **T9** | **roster correctness** | F2 | exactly 13 bash-only writers (named) + 3 with NO write path (named) ⇒ the 3 are OUT of the write-side test matrix and IN the roster test (asserted) | roster test in the tripwire file | `ephemeral_bash_write_side_test.sh` |
| **T10** | **release + follow-ups** | §8 | the stage leg stays a GITER BRIEF (no code) with the exact 10-step sequence; MAY / MAY-NOT claim lists; named follow-ups: git hook B → v2 (leader L1), router marker sidecar → v1.1 (leader L5), write-time credential refusal (precondition met by T7) | brief-check leg + claim-list leg | `ephemeral_split_gate_test.sh` (BC legs) |
| **T11** | **review cycle-1 fold** (M4/M5/M6/M7/M8/CG-3 + the promoted must-add list) | decisions §2L | see §1.1 (the item → landing map) | §2 (all files) | §4 (new rows) |

### 1.1 Review cycle-1 fold — the must-fix items and where each lands (decisions.md §2L)

| Review item | Ruling (where it landed) | What the STRATEGY must now cover | Test surface | Mutation row |
|---|---|---|---|---|
| **M5** kill-switch test name | ruled: rename to `test_no_value_of_switch_yields_report_only_gate`, docstring "for every value the gate is ENFORCING" | the renamed test + every cross-reference (§2.4, §4, §7) | §2.4 | M-KILL-1', M-GUARD-3 cells |
| **M6** merge-range pathspec | design §3.4: drop the `.agents`-only pathspec limiter (⇒ `-- .agents/ .ephemeral/`); index/untracked pathspecs explicit; `D` allowed; new test | the limiter-drop legs + the `.ephemeral`-first-segment merge test | §2.1 | **M-MERGE-2** (new) |
| **M7** `git pull` + settled-index scope | design §3.4: refuse `pull` in a project checkout (fix line `git fetch origin latest && git merge --no-ff origin/latest`); inert without a project root; unconditional within | the pull-refusal leg, the inert-outside leg, the unconditional-scope leg | §2.1 | M-MERGE-2, **M-PULL-1** (new) |
| **M8** classifier module API | design §6: public names; `repo_root` PARAMETER; control monkeypatch retarget (`:1311`); TOKEN parts-assembled (`:148`); pinned digest SHIPS IN CODE (disclose) | the parity + import legs restated against the parameterised API | §2.12 | — |
| **CG-3 / BC-2** ceremony ownership | leader ruled: this lane delivers regex + guideline + notes TEXT + ONE ceremony REQUEST; `agents/**` edits land in the prompt-versioning lane | **BC-2 is a VISIBLE-SKIP until the ceremony lands** (the sealed tree refuses agent writes at `filesystem.py:1985`/`:2466` + `prompt_artifacts.py`) — visible-skip, NOT PASS and NOT FAIL | §2.10, §3 (pack block), §6 | — |
| **M4** planning served root | design §1.7 M4 correction: the whole `shared/planning/**` subtree is DURABLE (served root; no `.ephemeral` fallback) | NO planning leg may assert an ephemeral redirect; the six gray rows ship `durable` + `pending: true`; `evidence/**` | §2.9, §2.6 | **M-RESULTS-2** (new) |
| **code writers** | design §6.5 + guideline-plan rule (e) + plan-overview T2.9 + approver 002 R-C5: **ONE re-pointed + THREE exempt** — RE-POINT install-audit (`:53` + `kms_lite_raw_row_migrate.py:63/:89/:233`); EXEMPT `gen_tool_usage_allowlists` (docstring at `:12`, `--out` required at `:369`/`:390-392`, committed snapshot read by `stage.sh:506-509` + shipped as payload), `tool_usage_digest.py:55/:104` (**ALREADY-EPHEMERAL-BY-IGNORE**: default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` ignored by the leaf `.gitignore:96`; re-pointing it, or removing `.gitignore:96`, ⇒ RED), and `checkpoint_metrics.py:420` (durable by necessity) | the EXEMPT leg (the committed snapshot stays committed and is read by the stage leg; the `tool_usage_digest.py` already-ignored invariant: re-pointing it, or removing `.gitignore:96`, ⇒ RED) | §2.13 | **M-WRITER-3** (new) |
| **must-add list** | the review's lower-severity list, promoted | the `""` kill-switch row + the NO-STRIP parsing rule + boot read site + tripwire-at-0; **both regexes named with their lines — `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`), whose test at `:609` is a TEST FUNCTION, not a regex — widened BEFORE any prompt names `.ephemeral/`**; the undefined mutation rows defined; OI-11; F-21(b) constructs; the `byte_budget == 0` tripwire; the exact refusal text; the tie-break; `CROSS_AGENT_PATH_RE`; the live-marker count; deliverable 8's "no single AFTER number" | §2.4, §2.6, §2.7, §2.11, §2.12, §2.13, §4, §5, §7, §8, §9 | see §4 |


---

## 2. Unit test inventory

REV-4 file names and pins below are the CONTRACT; earlier file names are kept unless explicitly superseded (`test_ephemeral_manifest_layers.py` → `test_ephemeral_manifest_overlay.py`, noted). Fixtures: `tmp_path`-rooted fake roots; scratch `git init` repos for every git-dependent leg (§5).

### 2.1 `tests/unit/tools/test_git_commit_guard.py` — the commit-intent guard (REWRITTEN for T1)

Module: `daemon/tools/_git_commit_guard.py` (pure intent) + `daemon/services/ephemeral_leak_gate.py` (I/O). Behaviour pinned; **no sibling line numbers**.

**`TestSettledIndexRule`** (holes 1/2/6/7 — the architect's Defect 1)
- `test_commit_intent_paired_with_index_mutating_verb_is_refused` — one command containing a commit intent AND an index-mutating verb (`add`/`rm`/`mv`/`update-index`/`apply --index`/`reset`/`restore --staged`/`checkout --`) ⇒ REFUSED with the "stage in a separate call" message ("stage in a separate call" is the refusal reason, not a silent allow).
- `test_add_alone_under_agents_is_flagged` — leader L6 (v1): `git add` of an `.agents/` path is an early-feedback trigger, gated by the SAME tripwire regex ⇒ the guard's trigger fires (an unmatched command pays NOTHING — no index check, no timing cost).
- `test_update_index_and_checkout_dash_are_index_mutating` — the remaining verbs of the family.
- `test_force_add_of_ephemeral_literal_is_refused` — hole 7: `git add -f .ephemeral/x` ⇒ refused (intent-refuse on `-f`/`--force` carrying an `.ephemeral/` literal, plus the hard rule).

**`TestMergeFamilyRangeCheck`** (hole 9 — the giter's landing path, the only PRE-origin point)
- `test_merge_no_ff_is_commit_intent` / `test_cherry_pick_revert_rebase_pull_am_are_commit_intent` — the merge-family verbs are treated as commit intent (no `commit` token required).
- `test_merge_range_classified_by_name_status` — the incoming range is classified via `git diff --name-status HEAD...<rev> -- .agents/ .ephemeral/` — **the `.agents`-only pathspec limiter is DROPPED (M6)**: a limiter limited to `.agents/` can never return `.ephemeral/**`, so hard rule #25 had no input at the pre-origin point. A range carrying an ephemeral-class path ⇒ REFUSED.
- `test_merge_range_with_ephemeral_first_segment_is_refused` — **the NEW M6 test**: a merge range containing a path whose FIRST segment is `.ephemeral` ⇒ REFUSED by the manifest-independent hard rule (the case the dropped limiter could not see).
- `test_merge_range_allows_deleted_status` — **`D` status is allowed** in the range classification (a deleted path is not a leak); the refusal set is `A`/`M`/`R`/`C`/`T` only.
- `test_durable_only_merge_range_proceeds` — a range with only durable-class paths ⇒ PROCEEDS (the giter's ordinary landing).
- `test_unresolvable_merge_operand_fails_closed` — an operand that cannot be resolved ⇒ fail-closed (refuse), never allow.
- `test_index_and_untracked_legs_specify_their_pathspecs_explicitly` — the index leg and the untracked leg each name their pathspec (`.agents/` + `.ephemeral/`), so neither silently enumerates the whole tree nor misses the mirror.

**`TestGitPullAndScope`** (M7 — the giter's sealed Step 3, `agents/giter/workflow.md:188`)
- `test_git_pull_is_refused_in_a_project_checkout` — `git pull` in a checkout carrying a project `.agents/` or `.ephemeral/` root ⇒ REFUSED, with the fix line **`git fetch origin latest && git merge --no-ff origin/latest`** (the fetch+merge form the merge-family range check can pre-resolve deterministically).
- `test_git_pull_is_inert_without_a_project_root` — in a checkout WITHOUT a project `.agents/`/`.ephemeral/` root ⇒ **INERT** (no refusal; a fail-closed refuse in unrelated repos would break every other project's commits — Q-C resolved).
- `test_settled_index_check_is_unconditional_within_a_project_checkout` — inside a project checkout the settled-index check does NOT depend on the index content: it is not limited to `-A`/`.`/literal pathspecs (any commit intent paired with an index-mutating verb is refused).
- `test_guard_is_inert_outside_project_checkouts` — the guard is installed with the daemon but ACTIVE ONLY in checkouts with a project `.agents/`/`.ephemeral/` root; in a checkout WITHOUT such a root it is INERT — no refusal, no check (Q-C resolved: the retired fail-closed-refuse posture would have broken every other project's commits).

**`TestEphemeralHardRule`** (hole 25 — the classifier inversion)
- `test_any_ephemeral_first_segment_is_refused_regardless_of_classification` — a staged/forced path whose FIRST segment is `.ephemeral` ⇒ refused even though the manifest classifies `.ephemeral/**` as unmatched⇒durable. (M-HARD-1's GREEN state.)
- `test_hard_rule_is_manifest_independent` — with the manifest absent entirely, the `.ephemeral` hard rule still fires.

**`TestSeams`** (four seams; each unwired ⇒ fail-closed, never fail-open)
- `test_bash_string_form_is_guarded` and `test_bash_argv_form_is_guarded` — BOTH command forms reach the guard (hole 14).
- `test_proc_run_seam_is_fail_closed` — an import error in the guard inside the `proc_run` path must NOT become fail-open (N9 must not be inherited): the seam REFUSES. (M-FAILOPEN-1's GREEN state.)
- `test_service_start_seam_is_guarded_before_spawn` — the guard runs BEFORE the detached spawn; a refusal means no process is started (hole 16).
- `test_doc_commit_denylist_includes_ephemeral` — `DOC_PATH_DENYLIST` (`:98-104`) carries `.ephemeral/` (hole 26 — defense in depth; the daemon-internal `["commit","--only","--",*paths]` path never reaches the bash seam).

**`TestCommitVariants`** (holes 3/4/5/21/24)
- `test_commit_a_classifies_worktree_delta` — `-a`/`--all`/`--include` ⇒ the worktree delta under `.agents/` is classified too.
- `test_commit_only_pathspec_is_classified` — `-o`/`--only`/pathspec paths are classified (hole 4).
- `test_amend_a_classifies_worktree_delta` — `--amend -a`.
- `test_fast_import_and_commit_tree_refused_outright` — plumbing verbs refused (hole 21).
- `test_commit_f_dash_is_message_only` — `-F -` does not change the verdict (hole 24).

**`TestContextResolution`** (holes 10–13)
- `test_git_c_directory_check_runs_in_that_directory` — `git -C <dir> commit` ⇒ the check runs in `<dir>`; a repo outside the project ⇒ refuse unless it has no `.agents/` tree.
- `test_static_cd_tracking` — `cd <dir> && git commit` ⇒ the check runs in `<dir>`; a non-literal target or a `popd` before the intent ⇒ refuse.
- `test_git_dir_work_tree_and_index_file_prefixes` — `--git-dir`/`--work-tree`/`GIT_DIR=`/`GIT_WORK_TREE=`/`GIT_INDEX_FILE=` ⇒ refuse or run under the resolved env (never silently checked in the wrong repo).
- `test_bash_env_overlay_cannot_redirect_the_repo` — the tool-call `env` overlay setting `GIT_*` ⇒ refused (hole 13).

**`TestInertSubcommands`** (hole 19)
- `test_status_log_diff_show_ls_files_pass_without_the_check` — the inert allowlist runs no index check.
- `test_any_other_first_word_runs_the_check` — any other first word ⇒ the check runs.
- `test_c_alias_config_is_parsed` — `git -c alias.x=commit x` ⇒ detected (alias expansion).

**`TestInputForms`** (hole 17)
- `test_heredoc_as_shell_stdin_is_scanned` — `bash <<EOF … git commit … EOF`.
- `test_bash_input_stdin_is_scanned` — the `input` parameter form.

**`TestFailClosedSemantics`** (architect §1.3 table — exact)
- `test_both_manifests_absent_refuses_anchored_commits` — both layers absent/unparseable ⇒ any commit whose delta touches `.agents/`/`.ephemeral/` is REFUSED; a commit with no such path proceeds with a WARNING.
- `test_loader_reads_the_worktree_copy_not_head` — the loader reads the worktree copy (a `HEAD:` read would deadlock the fix commit).
- `test_git_absent_or_not_a_repository_refuses` — "cannot verify index" ⇒ refuse.
- `test_index_check_timeout_refuses` — a hung git (hard cap ≈5 s) ⇒ refuse; a hung git must never hang the tool call.
- `test_classifier_exception_refuses` — an exception in the classifier ⇒ refuse.
- `test_never_fail_open` — structural: no code path returns "allow" when verification could not run.

**`TestRefusalText`** (architect §1.3)
- `test_refusal_names_path_class_version_mirror_and_fix` — the refusal carries path, class, `manifest=default:<dv>+project:<pv>`, the mirror, and the fix; never file content.
- `test_refusal_says_relocate_not_discard` — the message says **do NOT `rm`/discard — relocate with `mv`** (G2 says "discard your own scratch"; without this line evidence is destroyed).
- `test_refusal_text_exact_string` — the refusal begins **"REFUSED"** and carries the **"mv, do NOT rm"** clause verbatim (design §2.3.2 + the review's must-add #9): the assertion is on the exact string, not on a paraphrase.
- `test_refusal_names_the_class_and_the_mirror` — path + class + `manifest=default:<dv>+project:<pv>` + the mirror + the fix; **never file content**.
- `test_fix_line_is_manual_when_redirect_is_off` — with the redirect OFF the fix line is the manual `mkdir -p .ephemeral/<rest> && mv …`.

**`TestGiterCleanTreeCriterion`** (constraint ii; the giter-deadlock leg)
- `test_giter_landing_path_reaches_clean` — the giter's landing sequence (durable-only merge range + durable-only staged set) PROCEEDS ⇒ the giter's tree reaches clean.
- `test_durable_only_staged_set_proceeds` — a staged set with no ephemeral-class path never refuses.

**`TestNoRawSubstring`** — carried from REV 1/2: detection requires an execution position; prose/heredoc mentions never trigger; the `_systemctl_guard` discipline (V-6).

### 2.2 `tests/unit/tools/test_ephemeral_bash_tripwire.py` — the tripwire, TRIGGER-ONLY (T2)

**`TestTriggerSemantics`**
- `test_tripwire_triggers_but_never_prevents` — the tripwire's only output is a TRIGGER for the post-call check; it does NOT refuse the command (architect §1.4).
- `test_unmatched_commands_pay_nothing` — leader L6: a command with no write shape into an ephemeral-class path (and no `.agents` literal) ⇒ no trigger, no index check, no cost (assertable via a spy on the enumerations: zero calls).
- `test_ephemeral_class_shape_triggers` — a write shape into an ephemeral-class `.agents/` path ⇒ trigger.
- `test_agents_literal_triggers` — an `.agents` literal ⇒ trigger (the L6 early-feedback arm).
- `test_read_only_commands_do_not_trigger` / `test_prose_does_not_trigger` / `test_no_raw_substring_matcher` — carried.
- `test_wrappers_peeled` / `test_variable_indirection_resolved` / `test_unresolvable_operand_fails_closed` — carried.

**`TestRoster`** (T9 — the roster correction)
- `test_exactly_thirteen_bash_only_writers` — the roster is exactly the 13 named agents (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper).
- `test_three_agents_have_no_write_path` — maintenancer, project-manager, skill-keeper deny `bash` as well ⇒ **no write path at all**; they are asserted PRESENT in the roster and ABSENT from the write-side test matrix (nothing to cover).

### 2.3 `tests/unit/tools/test_ephemeral_bash_reconciler.py` — the reconciler (T2)

**`TestRelocateArm`** — NEW untracked ephemeral-shaped files under `.agents/`
- `test_new_untracked_file_is_relocated` — relocated into the mirrored `.ephemeral/` path via same-filesystem `os.replace` under `_canonical_path_lock`; the tool result carries `[ephemeral-reconciled] <orig> → <mirror>` (+ class + manifest version).
- `test_relocation_is_idempotent` — a second pass relocates nothing.
- `test_relocation_never_touches_a_durable_path` — a dated verdict `.md` (durable, T1) is never relocated (the leader's class list is the fold).

**`TestReportOnlyArm`** — MODIFIED tracked ephemeral-shaped files
- `test_modified_tracked_file_is_reported_not_restored` — REPORT-ONLY: no auto-restore under a possibly-running writer; the result names the exact `cp <path> <mirror>` + `git checkout -- <path>` instruction.
- `test_modified_tracked_durable_file_is_not_reported` — durable classes are invisible to the reconciler.

**`TestRaceProfile`** (architect §1.4)
- `test_background_writer_reopening_after_return_is_uncaught_until_next_gate` — a path-based re-open AFTER the tool returned creates a NEW file under `.agents/`; the reconciler cannot see it (the tool call already returned) ⇒ the **gate's untracked leg is the backstop**; the test pins the boundary and the backstop relationship, and the docstring states the residual honestly.

**`TestCost`** (measurement, NOT pass/fail)
- `test_cold_cache_cost_is_measured_and_reported` — a MEASUREMENT leg: the two narrow enumerations (the index leg `git diff --cached --name-status -- .agents/ .ephemeral/` 10–20 ms warm; the untracked leg `git ls-files -o --exclude-standard -- .agents/ .ephemeral/` 40–50 ms warm) are timed and REPORTED; the leg PASSES on a successful measurement (no hard threshold in v1 — architect: cold cache is measured in Phase 2). No `git status --porcelain` full scan in the hot path (100–130 ms).

### 2.4 `tests/unit/tools/test_ephemeral_kill_switch.py` — the kill-switch (T3, NEW)

**`TestKillSwitchTable`** — the architect §5 table under the leader's **NO-STRIP** ruling, one leg per cell; **THREE value classes**:

| Class | Values | Router | Reconciler | Tripwire | Gate | Startup |
|---|---|---|---|---|---|---|
| 1 | absent or `"1"` | ON | ON | ON | **ENFORCING** | one INFO line |
| 2 | **exactly `"0"`** | OFF | OFF | ON (trigger-only) | **ENFORCING** | **ERROR** naming `redirect=off, operator acknowledgement, gate=enforcing` |
| 3 | **garbage** — everything else, incl. `" 0"`, `0.0`, `false`, `off`, `""` | ON | ON | ON | **ENFORCING** | **ERROR** naming the literal |

- `test_absent_means_on` — absent ⇒ router ON, tripwire ON, reconciler ON, gate ENFORCING, exactly ONE INFO startup line.
- `test_one_means_on` — `"1"` ⇒ identical to absent.
- `test_zero_turns_router_and_reconciler_off_but_keeps_gate_enforcing` — `"0"` ⇒ router OFF, reconciler OFF, tripwire ON (trigger only), **gate STILL ENFORCING**; startup emits an **ERROR** naming `redirect=off, operator acknowledgement, gate=enforcing`; the health surface carries `ephemeral_redirect:"off"`.
- `test_zero_per_violation_is_refusal_journal_row_and_warning` — refusal + journal row + WARNING (louder, not weaker).
- `test_zero_fix_line_is_manual` — the fix line becomes `mkdir -p .ephemeral/<rest> && mv …`.
- `test_garbage_values_are_treated_as_on_with_an_error_naming_the_literal` — class 3: `yes`, `off`, `false`, `00`, **and `" 0"` (a raw leading-space value)** ⇒ ON + ERROR naming the literal (never silently parsed). Under NO-STRIP `" 0"` is GARBAGE — it is NOT `"0"`.
- `test_no_value_of_switch_yields_report_only_gate` — **RENAMED per review M5** (the old name read as the STRUCK defect): *"for every value the gate is ENFORCING"* — **no** value of the flag makes the gate report-only (M-KILL-1').
- `test_empty_string_is_garbage_and_treated_as_on_with_error` — **the `""` row (review must-add #3, disputed in the review and RULED; NO-STRIP)**: an empty value is **garbage ⇒ treated as ON + an ERROR naming the literal**, never silently parsed as OFF.
- `test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion` — **the NO-STRIP parsing rule (leader ruling, review cycle 2 Q1)**: the RAW value is compared for **exact equality with the two-character string `"0"`** — **no strip, no trim, no coercion, no prefix match, no truthiness, no numeric parsing**. ⇒ exactly `"0"` ⇒ OFF; every other value ⇒ ON, and any non-`"0"` value that is not a recognised ON value is **garbage ⇒ ON + ERROR**. The leg pins the NEGATIVE cases explicitly: a raw `" 0"` (leading space) is **GARBAGE ⇒ ON + ERROR, NOT OFF**; `0.0`, `false`, `off`, `""` ⇒ garbage ⇒ ON + ERROR. (No leg may assert a strip/trim/coercion behaviour — the RETIRED after-strip form must not reappear.)

**`TestReadOnce`**
- `test_flag_is_read_once_at_daemon_start_from_process_env` — **the BOOT READ SITE is named**: the daemon-start read of the **PROCESS environment**; the value is captured at startup and a later process-env change does not take effect without a restart.
- `test_tripwire_at_zero_is_trigger_only` — at `"0"` the **tripwire stays ON as TRIGGER-only**: it still fires the post-call check (it never prevents), while the router and the reconciler are off.
- `test_bash_env_overlay_cannot_flip_the_flag` — the tool-call `env` overlay setting `ENSEMBLE_EPHEMERAL_REDIRECT=0` has NO effect (the `ENSEMBLE_FENCED_TEST_CONTEXT` ambient-only precedent, `bash.py:1379-1387`).
- `test_no_runtime_break_glass_toggle_exists` — leader L2: no runtime toggle exists; the only lawful reclassification is an explicit, reviewed project-manifest override. (Structural pin: the flag is read only at startup, and no settings surface exposes it.)

### 2.5 `tests/unit/services/test_ephemeral_manifest_overlay.py` — the overlay (T5, NEW; supersedes `test_ephemeral_manifest_layers.py`)

**`TestOverlaySemantics`**
- `test_project_entry_with_known_id_replaces_field_wise` — omitted fields INHERIT from the default; present fields replace.
- `test_unknown_id_adds_a_class`.
- `test_omission_never_disables_a_default_class` — a default class not mentioned in the project layer stays in force (M-OVERLAY-1's GREEN state).
- `test_opt_out_is_explicit_durable_redeclaration` — `class: durable` re-declaration of the same id keeps the patterns + audit trail.
- `test_opt_out_disabled_requires_reason_and_disabled_by` — `class: disabled` without `reason:`/`disabled_by:` ⇒ rejected.
- `test_disabled_class_verified_no_other_pattern_rematches_with_differing_durability` — the loader verifies the disable is not a lie.
- `test_loosening_to_ephemeral_requires_regenerability_test` — a project entry loosening a default-durable class to ephemeral without a `regenerability_test` ⇒ FAIL LOUD (M-OVERLAY-2's GREEN state).
- `test_unmatched_is_durable_in_both_layers` — the fail-safe holds across layers (M-DEFAULT-1's GREEN state).

**`TestVersioning`**
- `test_version_token_renders_default_and_project` — every line renders `manifest=default:<dv>+project:<pv>`; `project:none` when the project layer is absent.
- `test_project_version_major_must_not_be_below_default` — lower major ⇒ fail loud.

**`TestBrokenProjectLayer`**
- `test_broken_project_layer_routes_nothing` — the default does NOT rescue routing: the router routes nothing (all durable).
- `test_broken_project_layer_makes_the_gate_refuse_anchored_paths_loudly` — WARN once per root per process + a visible note on affected write results + the refusal names the manifest path and the parse error.

**`TestDefaultShipping`**
- `test_default_manifest_ships_in_the_daemon_module` — `daemon/services/ephemeral_default_manifest.py` exposes `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION` ⇒ **no `stage.sh` change, no new payload file** (assert the release payload requirements are untouched — the router is not an executor-family member).
- `test_both_layers_use_one_parser` — the default is a YAML STRING so both layers share one parser/validator.

### 2.6 `tests/unit/test_ephemeral_default_manifest_doc_parity.py` — doc parity tripwire (T5, NEW)

- `test_doc_block_id_set_equals_manifest_id_set` — the fenced ```yaml block anchored by `# ephemeral-default-classes-v1` in `docs/guidelines/guideline-ephemeral-split.md` has the SAME ids as `DEFAULT_MANIFEST_YAML`.
- `test_id_to_durability_maps_equal`.
- `test_doc_version_equals_default_manifest_version`.
- `test_every_id_has_a_one_line_description`.
- `test_patterns_are_not_restated_in_the_doc` — the doc carries ids + durability, not patterns (patterns are pinned BEHAVIOURALLY by the router's classification tests).
- `test_seeded_doc_row_absent_from_the_manifest_reds` — mutation-proof (M-PARITY-1's GREEN state): a seeded doc row the manifest lacks ⇒ the tripwire REDS naming the id.
- `test_pending_classification_rows_ship_durable_with_pending_true` — leader L4: the six unresolved rows ship `durable` + `pending: true` (NO marker string in the manifest) and appear in the "first manifest review candidates" table.

### 2.7 `tests/unit/tools/test_ephemeral_readthrough.py` — read side (REWRITTEN for T4) + `tests/unit/tools/test_ephemeral_walk_contextual.py` (NEW)

**`test_ephemeral_readthrough.py`**
- `test_mirror_absent_reads_committed` / `test_mirror_present_committed_absent_reads_mirror`.
- `test_both_present_mirror_newer_shadows` — `st_mtime_ns` comparison ⇒ mirror.
- `test_both_present_committed_newer_wins` — the stale-copy hazard resolved (a `git pull`/checkout bumps the committed mtime).
- `test_both_present_tie_prefers_mirror_and_logs_shadow_tie` — **the tie-break (review must-add #18)**: on an `st_mtime_ns` **TIE the MIRROR wins** and the read logs **`shadow_tie`** (the committed copy's mtime may be stale from a `cp -p`-style write).
- `test_header_variants` — three shapes: `[ephemeral shadow of <committed>]` / `[committed copy is newer than <mirror>; mirror ignored]` / `[mirror and committed copy share an mtime; mirror used — shadow_tie]`; no mirror ⇒ the header is unchanged (M-SHADOW-1's GREEN state).
- `test_listing_union_plus_marker_appended_last` — `+` after `/`, `@`, `*`.
- `test_no_walk_root_union_in_v1` — Q-D ruled: glob/grep v1 = allowlist only.

**`test_ephemeral_walk_contextual.py`** (T4)
- `test_ephemeral_walkable_as_sibling_of_agents` — `<checkout>/.ephemeral` walkable; `<checkout>/src/.ephemeral` NOT.
- `test_near_miss_names_stay_pruned` — `.ephemeral-x` / `.ephemerals` pruned (added to the pin test `tests/unit/test_filesystem_walk_guardrails.py:160-197`).
- `test_mirror_sub_budget_bounds_the_walk` — the mirror has its OWN file+byte sub-budget with `stopped_reason=ephemeral_budget`; the committed tree is never starved of the 10,000-candidate cap (M-SUBBUDGET-1's GREEN state).
- `test_walk_bounds_unchanged` — depth 10 / 10,000 files / 1.5 MB per file / 20 s / 10,000 matches per call.

### 2.8 `tests/unit/tools/test_ephemeral_router_write_sites.py` — the FS write sites (extended for T4's COW amendments)

Carried REV-2 legs (ordering before `check_write`, `[ephemeral]` line, mirrored lock, ignored-tree temp file, read-back verify, append, flag-off pass-through) + the COW amendments:
- `test_mirror_is_seeded_at_the_redirect_hook_before_check_write` — seeding happens BEFORE `check_write` AND before record capture (else every edit raises `STALE_CONTENT`); the CAS precondition is preserved.
- `test_rollback_restores_the_mirrors_pre_edit_bytes` — the committed original is never a rollback target.
- `test_durable_write_over_existing_mirror_prefers_committed` — the durable write bumps the committed mtime ⇒ the read rule prefers committed; the orphaned mirror is reclaimed by the janitor (disk cost only).

### 2.9 `tests/unit/services/test_ephemeral_router.py` — classification (extended for T5's content)

Carried: fail-loud manifest conditions, normalization, per-root cache, RouteDecision provenance, prompt-artifacts-out-of-reach, UNMATCHED→DURABLE fail-safe, direct-dated-report durable / bulk shapes ephemeral (A-6), canonical class-list coverage, the six pending rows **visible-skipped** (now sourced from the "first manifest review candidates" table), `test_cannot_split_a_file_documented_limitation`.

**The M4 CORRECTION legs (review cycle 1 — the planning subtree is DURABLE in v1):**
- `test_planning_subtree_is_durable` — EVERY path under `.agents/shared/planning/**` classifies **DURABLE**: the `planning` live_views root is `project_scoped` at `.agents/shared/planning` with **no `required_rel_subpath` and no `allowed_extensions`** (`daemon/config.py:5594-5661`; URL shape `/views/planning/<project_shortname>/<rel>` — `daemon/services/live_views.py:60-70`, dispatch `:1099-1100`, `:1141`, `:1205-1208`), so the WHOLE planning tree is served, and v1 has **no `.ephemeral` fallback root** ⇒ a served artifact may never be redirected. **No planning leg may assert an ephemeral redirect**; the accepted cost (planning evidence-like 749 files / 19.22 MiB + plan record `*.md` 1,663 files / 48.90 MiB) is design §1.7's.
- `test_planning_evidence_glob_is_recursive` — the class pattern is **`evidence/**`**, NOT `evidence/*`: 74 nested files would be unmatched under the single-star form and would fall through to durable-BY-ACCIDENT (the load-bearing glob correction).
- `test_non_planning_ephemeral_shapes_still_redirect` — the diff-shrink shapes are **non-planning** and still ephemeral: tester `EVIDENCE/**`; tester `RESULTS/raw/**` + `RESULTS/assets/**` + `RESULTS/evidence/**` + `RESULTS/<dated-run-dir>/**`; tester `RESULTS/*.{py,txt,png,json,sh}`; coder/devops `RESULTS/**`; harness `raw/` + `out/` + `*.out`.
- `test_six_gray_rows_ship_durable_with_pending_true` — the six unresolved rows ship **durable + `pending: true`** (leader L4; **no marker** in the manifest) and appear in the "first manifest review candidates" table; they are NOT in the ephemeral assertions.

### 2.10 `tests/unit/services/test_ephemeral_leak_gate.py` — the gate policy core + the STANDING L2 leg (T8)

Carried L1–L8 legs + the fail-closed posture legs + the refusal-text legs. ADDED:
- `test_l2_standing_leg_is_evaluated_on_every_run` — L2 (`git ls-files -- .ephemeral` empty) is a STANDING leg, not a one-time proof: the gate run asserts it EVERY time.
- `test_ignore_rule_does_not_untrack_precedent_pinned` — the precedent is pinned as a live fact: `git ls-files -- test-results | wc -l` = 40 despite `.gitignore:68` ⇒ an ignore rule neither untracks nor prevents a later `-f` (V-26). The leg reads the repo state READ-ONLY (no mutation); the assertion is on the RULE, and the count is quoted as the observed precedent in the receipt (the count itself is a moving number — pinned as documentation, not as a hard-coded expectation that would rot).

### 2.11 `tests/unit/test_disk_class_ephemeral.py` — the janitor, REWRITTEN for measure-only (T6)

**`TestSingleClassKey`**
- `test_class_key_set_has_exactly_one_ephemeral_key` — exactly `ephemeral-dir`; never a second key (`ephemeral-agent-artifacts` ruled out).
- `test_reserved_row_is_edited_in_place` — the reserved row's `guard`/`needs`/`provenance` are EDITED (not a new row); `byte_budget` stays `0` until the Emperor rules; the row's `executability=NOT_EXECUTABLE` field (`:394` @6e27995e) is PRESERVED by the edit.
- `test_registration_patch_retargets_policy_doc_class_8` — the policy-doc half of the registration patch targets **Class 8** (`### Class 8 — the \`.ephemeral/\` class name — not-executable`, `:198` @6e27995e), NOT Class 10 (the sibling renumbered; Class 10 is now leak detection) — a patch aimed at Class 10 would edit the WRONG class.
- `test_registration_patch_preserves_the_commission_substring` — the patched doc still carries `.ephemeral/ commission (5f863964)` (`:201`) and does NOT introduce the forbidden phrase the sibling's own guard rejects.

**`TestMeasureOnlyInterlock`** (leader L3)
- `test_apply_refuses_while_byte_budget_is_zero` — `--apply` exits rc=2 (usage) while `byte_budget == 0`; the default run is dry-run/measure-only. (M-INTERLOCK-1's GREEN state.)
- `test_dry_run_reports_measurement_without_removing` — the measured bytes, the per-subtree share, the excess and the candidates are REPORTED; nothing is removed.

**`TestAllocationAndAge`**
- `test_equal_share_floor_division_with_remainder_as_headroom` — `floor(B/n)`; the remainder is class headroom, never allocated; no proportional reallocation.
- `test_age_uses_max_descendant_mtime_or_btime` — never a bare root mtime; the mtime fallback is RECORDED in the receipt.
- `test_floors_are_aliases_of_sibling_constants` — 6 h universal floor / 24 h class threshold / keep-3 scratch count, each an alias of the house constant (behaviour pinned; the sibling constants are named, not line-pinned).

**`TestFiveLegs`**
- `test_ownership_unknown_refuses` — UNKNOWN ⇒ refusal; LIVE ⇒ blocker; a complete census is required for a permissive verdict.
- `test_incomplete_census_makes_the_pass_measure_with_ownership_unknown` — **OI-11 (leader S5)**: with no census reader (`census_read_is_complete` False) the pass MUST still **MEASURE** (ownership **UNKNOWN**; everything else computed) — only **APPLY** exits 3 (census-incomplete ⇒ nothing removed). The earlier shape (exit 3 on every incomplete pass ⇒ nothing measured) made the byte-budget acceptance criterion **unmeetable**; that is corrected here. **[S5 rationale corrected (approver 002 C-1): a census reader DOES exist outside the daemon (`retire_stage_trees.sh`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply` (decisions.md:1350; design.md:635).]**
- `test_apply_exits_3_when_the_census_is_incomplete` — the exit-3 path is the **APPLY path only** (`--apply` ⇒ rc=3, nothing removed); the dry-run/measure path never exits 3.
- `test_measure_only_state_cannot_silently_become_armed` — the **`byte_budget == 0` tripwire (review must-add #8)**: while the class row's `byte_budget` is 0, `--apply` MUST refuse (rc=2); a row that silently became armed (a non-zero budget without the Emperor's ruling) is a FAIL — the tripwire pins `byte_budget == 0` until the ruling lands.
- `test_liveness_uses_owner_engaged_states_and_creator_pid_marker` — the owner's engaged states + the marker; an unmarked unit is never reclaimed.
- `test_unpushed_evaluated_for_real_on_the_containing_checkout` — the UNPUSHED leg runs against the containing checkout's `origin/latest..HEAD`; PRESENT ⇒ blocker, UNKNOWN ⇒ refusal.
- `test_cleanliness_is_a_trackedness_probe` — tracked ⇒ blocker "durable content misfiled"; not-ignored ⇒ blocker.
- `test_registration_local_override_under_the_six_conditions` — the override fires only under all six S1 conditions, is receipt-recorded (raw verdict + reason code + clause), and NEVER for a registered non-canonical worktree.

**`TestTapAndPump`**
- `test_pump_never_reclaims_on_age_or_size_alone` / `test_quiet_owner_is_not_a_terminal_event` / `test_untapped_unit_is_never_reclaimed` / `test_tracked_file_and_agents_paths_are_never_reclaimed` / `test_never_writes_to_git` / `test_never_deletes_the_ephemeral_root` / `test_never_reclaims_to_a_percentage_target` / `test_never_reclaims_a_registered_non_canonical_worktree`.
- `test_root_set_is_canonical_checkout_plus_roots_outside_registered_worktrees`.
- `test_oldest_first_over_the_select_by_bytes_set` — oldest-first removal order over the set the sibling returns; the unit = the deepest classified leaf; EXCESS only.

**`TestApplyRecheck`**
- `test_apply_rechecks_before_each_removal` — a candidate that became unsafe ⇒ rc=4 (became-unsafe) and the pass continues; the removal is refused.

**`TestEvents`** Byte semantics RULED (A-2): `bytes_total` = DELTA reclaimed this pass; 0 on measure-only; `run-residue` only when delta > 0 — legs in §11.
- `test_only_run_residue_event_kind_is_emitted` — exactly one kind (`run-residue`); NO invented kind (M-EVENT-1's GREEN state); NOT `test-leak`.
- `test_event_has_exactly_the_five_disk_event_keys` — `kind`, `bytes_total`, `bytes_per_hour`, `observed_at`, `detail` in the `{"events": [...]}` envelope; append-a-record via read-modify-write under lock; never byte-append; `bytes_total` = the bytes actually reclaimed in THIS pass (delta > 0 only on a real reclaim; 0 on a measure-only pass).

**`TestCensusAndPolicy`**
- `test_executor_family_declaration_edits_a_b_c` — the shell list, the daemon mirror and the test's `NEW_MEMBERS`/`NON_EXEC_NEW` all carry the module (our own unit path needs no declaration). **M2 (review cycle 1): the census edits (a)+(c) land IN-BRANCH, atomically with the module** — (b) is NOT in the ceremony (it rides the Emperor's budget bump) — and nothing is deferred to merge-second (deferring turns the STRICT census RED and breaks the plan's own "net-new reds = 0" bar); the test must NOT be scoped to skip undeclared files (that would weaken a detector to fit a sequencing defect).
- `test_registration_patch_a_preserves_the_row_shape` — the in-place edit changes ONLY `guard`/`needs`/`provenance`: `class_key`, `measured_bytes=None`, `byte_budget=0` and **`executability`** are preserved, and `needs` must not cite the row's own guard line (the review's must-add #5).
- `test_shell_list_and_daemon_mirror_are_byte_parity` — the shell list == the daemon mirror (order included).
- `test_strict_census_holds` — the census is strict.
- `test_drift_tripwire_skip_predicate_does_not_silently_disable_guarding` — POK `plan-body-ledger-agreement` trap: a doc/constant disagreement must not make the tripwire skip silently (the four-file policy bump is `[EMPEROR-DECISION]`-gated).
- `test_exit_codes_are_0_2_3_4_5`.

### 2.12 `tests/unit/test_credential_literal_scan_module.py` — the module-move parity (T7, NEW)

- `test_module_shapes_equal_the_test_former_literal_set` — the nine `PINNED_NET_SHAPES` in `daemon/services/credential_literal_scan.py` are BYTE-IDENTICAL to the set the test module used to carry (the parity proof that the move changed nothing behavioural).
- `test_test_imports_the_classifier_from_the_daemon_module` — one truth; the test does not re-implement the shapes.
- `test_module_exposes_the_public_function_names` — **M8**: the module's public API is pinned by NAME (`tracked_files`, `scan_tree`, `password_candidates`, the shape table) so the daemon and the test call the SAME functions.
- `test_repo_root_is_a_parameter_not_a_module_constant` — **M8**: the location-derived module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`) becomes a **`repo_root` PARAMETER**; the module carries no root constant of its own, so the daemon can scan a checkout other than its own.
- `test_control_monkeypatch_retargets_to_the_module` — **M8**: the nine-shape control's `tracked_files` monkeypatch (`:1311`) retargets to the MODULE's function (the test no longer patches a local symbol).
- `test_token_stays_parts_assembled` — **M8**: the TOKEN remains **parts-assembled** (`:148`) in the shipped module — the literal must not appear contiguously in the source.
- `test_pinned_digest_ships_in_code_and_is_disclosed` — **M8**: the pinned digest (`:156-158`) **SHIPS IN CODE**; the leg's docstring discloses it (a digest, not the secret) so the disclosure is part of the contract.
- `test_ephemeral_enumeration_is_merged_and_source_tagged` / `test_separate_census_counters` / `test_ephemeral_scanned_fresh_each_call` / `test_more_than_1000_stays_on_the_tracked_set` / `test_ephemeral_assertion_predicate_is_enumeration_ran` — carried from REV 2, now against the module.
- `test_nine_shape_ephemeral_control` / `test_negative_control_untracked_non_ephemeral_not_counted` — carried.
- `test_write_time_detector_precondition_is_met_but_still_deferred` — the module move satisfies A3's precondition; the write-time refusal remains a NAMED FOLLOW-UP (no daemon import of the sweep in the write path yet).

### 2.13 Carried files (unchanged pins)

`tests/unit/tools/test_ephemeral_allowlist_arms.py` (five arms: walk frozenset — now contextual per T4, lca, prompt-regex ORDERING, stage reads committed, skill containment) **+ the new `CROSS_AGENT_PATH_RE` arm** — the test at `tests/unit/tools/test_prompt_section_reference_integrity.py:609` exercises the regex `CROSS_AGENT_PATH_RE` (`:239`); widen **BOTH** `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) **and** `CROSS_AGENT_PATH_RE` (`:239`) BEFORE any prompt names `.ephemeral/`; the leg proves the widening lands FIRST (the same regex-first sequencing as arm 3) · `tests/unit/services/test_ephemeral_code_writers.py` (**ONE re-pointed + THREE exempt** (R-C5): install_audit re-point + migration-script-together; **`tool_usage_digest` EXEMPT — ALREADY-EPHEMERAL-BY-IGNORE** (default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` ignored by the leaf `.gitignore:96`; re-pointing it, or removing `.gitignore:96`, ⇒ RED); **`gen_tool_usage_allowlists` EXEMPT — `:12` is a docstring example, `--out` is REQUIRED (`:369`/`:390-392`), and the committed snapshot `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` must STAY COMMITTED because `stage.sh:506-509` reads it and it ships as release payload**; `checkpoint_metrics` exempt + the reserved-bucket consequence) · `tests/unit/tools/test_doc_write_ephemeral_deny.py` + `test_comment_edit_ephemeral_deny.py` (A2 denies) · the sweep legs in `tests/unit/test_credential_literal_scan.py` (now importing the module).

**The EXEMPT leg, spelled out** — `test_gen_tool_usage_allowlists_is_exempt_and_not_repointed`: the committed allowlists snapshot stays under `.agents/`; the stage leg reads it from the committed path (`stage.sh:506-509`) and ships it as release payload; re-pointing it would move a snapshot the release lane reads ⇒ the leg asserts **NO re-point** and that the committed copy is present-and-committed. (Review evidence: `:12` is a docstring example, not a default; `--out` is REQUIRED.)

---

## 3. Pack registry DRAFT

> **Ownership (binding, unchanged):** the PACKS.md edit lands in **Phase 6 (single ownership)**; this document carries the DRAFT only. V-5 governs: the credential row is an UPDATE to the existing `credential_literal_scan_test` (real path `test/packs/…`, `timeout 900` documented override kept).

### 3.1 Draft registration block (house format per V-8)

```markdown
<!-- ephemeral-split-pack-registration-20261205-begin -->
## EPHEMERAL-SPLIT — LANE TEST PACKS (REGISTERED 2026-12-05; lane `feature/ephemeral-split`, base `5a4fc688b54dd9adebd01a70de97093083e27fbe` = v0.32.25 at commission time; REV 4 — architect fold + REVIEW CYCLE 1 fold: commit-guard A-extended, C-reduced write side, kill-switch table (incl. the `""` row + exact-match parsing), contextual walk, manifest overlay + doc parity, measure-only janitor (OI-11), credential module parity (M8 API), standing-L2 leg, M4 planning-durable correction, ONE-re-pointed/THREE-exempt code writers (R-C5), giter-brief release)

> **What this block registers.** The ephemeral-split lane's eleven-pack family: the
> manifest-overlay router, the read side + contextual walk, the bash write side
> (tripwire + reconciler), the always-on commit-intent guard, the gitignore proof
> gate (L1–L8 + the STANDING L2 leg), the five allowlist arms, the four code
> writers, the doc denies, the measure-only janitor, the kill-switch semantics,
> and the credential-sweep module parity. Acceptance spine:
> **net-new reds = 0** — every mutation leg is proven RED→GREEN and every
> mutation reverted before stage; after restore, zero newly-red tests vs the
> pre-commission baseline.
> **MUTATION-PROVEN**: each matrix row in
> `.agents/shared/planning/ephemeral-split/test-strategy.md` §4 turns exactly its
> named leg RED (target 1F/<pack-rest>P/0S) naming the offending path/class
> verbatim; each is restored to GREEN with the pack census back to its
> pre-mutation values.

| Pack / leg | Invocation | Scope | Last run | Status |
|---|---|---|---|---|
| `ephemeral_router_unit_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_router_unit_test.sh` (worktree ⇒ `PYTHON_BIN` REQUIRED; dual-layer inner ≤ 240s) | pytest `tests/unit/services/test_ephemeral_router.py` (classification; RESULTS-by-shape — direct dated `.md` durable vs raw/assets/evidence/run-dir/non-md ephemeral; canonical class list; **the M4 correction — the whole `shared/planning/**` subtree DURABLE (served live_views root; no `.ephemeral` fallback) and the `evidence/**` glob**, the non-planning ephemeral shapes still ephemeral, the six pending rows visible-skipped (durable + `pending: true`) from the "first manifest review candidates" table; unmatched→durable fail-safe; normalization; per-root cache; fail-loud) + `tests/unit/services/test_ephemeral_manifest_overlay.py` (id-keyed FIELD-WISE overlay; unknown id adds; omission NEVER disables; explicit opt-out only; loosening needs `regenerability_test`; version token `manifest=default:<dv>+project:<pv>`; project major ≥ default; broken project layer routes nothing + gate refuses loudly; default ships in a daemon module, no stage.sh change) + `tests/unit/test_ephemeral_default_manifest_doc_parity.py` (doc-block id set / id→durability maps / version / descriptions; seeded doc row ⇒ RED; pending rows ship durable+`pending: true`) + `tests/unit/tools/test_ephemeral_router_write_sites.py` (redirect before check_write; `[ephemeral]` line; mirrored lock; ignored-tree temp; COW seeded at the hook BEFORE check_write; rollback restores the MIRROR bytes; durable write over a mirror ⇒ committed preferred) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_readthrough_unit_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_readthrough_unit_test.sh` | pytest `tests/unit/tools/test_ephemeral_readthrough.py` (shadow by NEWER — 4 cases + 3 header variants; `+` appended LAST after `/`,`@`,`*`; no walk-root union in v1) + `tests/unit/tools/test_ephemeral_walk_contextual.py` (`.ephemeral` walkable ONLY as the sibling of a `.agents` dir; near-misses `.ephemeral-x`/`.ephemerals` pruned — anchor `tests/unit/test_filesystem_walk_guardrails.py:160-197`; REQUIRED mirror sub-budget with `stopped_reason=ephemeral_budget`; walk bounds unchanged) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_bash_write_side_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_bash_write_side_test.sh` | pytest `tests/unit/tools/test_ephemeral_bash_tripwire.py` (TRIGGER ONLY — never a preventer; unmatched commands pay NOTHING; ephemeral-class shape + `.agents` literal trigger (L6); read-only/prose do NOT trigger; wrappers peeled; no raw-substring) + `tests/unit/tools/test_ephemeral_bash_reconciler.py` (NEW untracked ⇒ relocated via `os.replace` under `_canonical_path_lock` + `[ephemeral-reconciled]`; MODIFIED tracked ⇒ REPORT-ONLY with the `cp`→mirror + `git checkout -- <path>` instruction, no auto-restore; idempotent; never a durable path; race profile ⇒ uncaught until the next gate/stage; cost legs = MEASUREMENT, not pass/fail) + the ROSTER legs (exactly 13 bash-only writers; 3 no-write-path agents asserted present and out of the matrix) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_commit_guard_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_commit_guard_test.sh` | pytest `tests/unit/tools/test_git_commit_guard.py` — SETTLED-INDEX RULE (commit intent paired in the SAME command with an index-mutating verb ⇒ "stage in a separate call"; add/update-index/checkout--) · MERGE-FAMILY RANGE CHECK (merge --no-ff / cherry-pick / revert / rebase / pull / am ⇒ classify the incoming range with the pathspec `-- .agents/ .ephemeral/`; unresolvable operand ⇒ fail-closed; durable-only range proceeds) · `.ephemeral/**` HARD RULE (first segment `.ephemeral` ⇒ refuse, manifest-INDEPENDENT) · `D` status allowed, index/untracked legs' pathspecs explicit (`-- .agents/ .ephemeral/`), + `test_merge_range_with_ephemeral_first_segment_is_refused` · `git pull` REFUSED in a project checkout with the fix line `git fetch origin latest && git merge --no-ff origin/latest`, INERT without a project root, settled-index UNCONDITIONAL within a project checkout · FOUR SEAMS (bash string + argv; `proc_run` FAIL-CLOSED — N9 not inherited; `service_start` guarded BEFORE spawn; `doc_commit_service` denylist gains `.ephemeral/`) · `-a`/`--only`/pathspec · cwd/`cd`/`-C`/`--git-dir`/`GIT_*` overlay · inert-subcommand allowlist + `-c alias.*=` · `fast-import`/`commit-tree` refused · heredoc + `input` stdin · FAIL-CLOSED table (both manifests absent/unparseable ⇒ refuse anchored commits + WARNING otherwise; git absent/not-a-repo ⇒ refuse; index-check rc≠0/error/timeout ≈5 s ⇒ refuse) · REFUSAL TEXT (path, class, `manifest=default:<dv>+project:<pv>`, mirror, fix + "do NOT rm/discard — relocate with mv"; manual fix line when the redirect is OFF) · GITER-CLEAN-TREE criterion | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_kill_switch_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_kill_switch_test.sh` | pytest `tests/unit/tools/test_ephemeral_kill_switch.py` — the table (absent/`1` ⇒ ON/ON/ON/ENFORCING + one INFO; `0` ⇒ router OFF, tripwire ON-trigger-only, reconciler OFF, gate STILL ENFORCING + ERROR startup + health `ephemeral_redirect:"off"` + refusal+journal+WARNING per violation + manual fix line; garbage AND `""`/whitespace ⇒ ON + ERROR naming the literal) · parsing is **exact match on the RAW value — NO-STRIP** (exactly `"0"` ⇒ OFF; every other value incl. `""`, `" 0"`, `0.0`, `false`, `off` ⇒ ON + ERROR) · the BOOT READ SITE (daemon start, PROCESS env; the bash `env` overlay is not a channel) · the tripwire at `0` is TRIGGER-ONLY · NO value of the switch yields report-only · read ONCE at daemon start from the PROCESS env; the bash `env` overlay CANNOT flip it · no runtime break-glass toggle (leader L2) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_split_gate_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_split_gate_test.sh` | SCRATCH git repos only: **leg L1** anchored rule named · **leg L2 (STANDING — every run)** `git ls-files -- .ephemeral` empty · **leg L3** canary + scoped removal · **leg L4** normalization escapes · **leg L5** narrowness · **leg L6** stray-write detection (staged ∪ status) · **leg L7** MUTATION-PROVEN seeded RED→GREEN naming path+class verbatim · **leg L8** manifest vocabulary integrity (both layers; the `shared/planning/**` subtree DURABLE per the M4 correction) · **leg U-GATE** `tests/unit/services/test_ephemeral_leak_gate.py` (fail-closed posture; the STANDING-L2 leg; the `test-results` precedent pinned) · **leg BC-1** the giter-brief release sequence check (§6) · **leg BC-2 — VISIBLE-SKIP until the ceremony lands** (the ONE sealed-prompt ceremony record: the G2-line rewrite + the pre-merge credential obligation + `agents/giter/workflow.md:188` Step 3 → fetch+merge). **The ceremony record is a HUMAN-LANE artifact** — the sealed tree refuses agent writes at `filesystem.py:1985`/`:2466` + `prompt_artifacts.py`, so this lane can only REQUEST it ⇒ BC-2 is a **VISIBLE-SKIP with a reason** (NOT PASS, NOT FAIL) until the prompt-versioning lane lands the ceremony. **T1.5 exit criterion RE-PIN (2026-12-07, tester F1): the stray-write refusal's authority is the COMMIT-TIME GATE — the guard CLASSIFIES every staged/pathspec `.agents/` path against the ACTIVE manifest classes and refuses the ephemeral-class ones WITH THE CLASS ID (pending rows never refuse; unmatched ⇒ durable; the `.ephemeral/**` hard rule stays manifest-independent); NOT the bash reconciler (OFF at kill-switch `0`, command-text only) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_allowlist_arms_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_allowlist_arms_test.sh` | pytest `tests/unit/tools/test_ephemeral_allowlist_arms.py` — arm 1 walk (contextual `.ephemeral` sibling-of-`.agents` + near-miss pins) · arm 2 lcancheck classified-set (unclassified ⇒ FAIL preserved) · arm 3 prompt-regex ORDERING (extended BEFORE any prompt names `.ephemeral/`) · arm 3b `CROSS_AGENT_PATH_RE` — the test at `tests/unit/tools/test_prompt_section_reference_integrity.py:609` exercises the regex `CROSS_AGENT_PATH_RE` (`:239`); widen **BOTH** `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) **and** `CROSS_AGENT_PATH_RE` (`:239`) BEFORE any prompt edit · arm 4 stage keeps reading COMMITTED `.agents/` tool-usage paths · arm 5 skill containment REJECTS `.ephemeral/` skills (deliberate) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_code_writers_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_code_writers_test.sh` | pytest `tests/unit/services/test_ephemeral_code_writers.py` — **ONE re-pointed + THREE exempt** (R-C5): install_audit re-point + migration-script-together (one constant, both consumers); **`tool_usage_digest` EXEMPT — ALREADY-EPHEMERAL-BY-IGNORE** (the leaf `.gitignore:96` ignores its default digests output; re-pointing it, or removing `.gitignore:96`, ⇒ RED); **`gen_tool_usage_allowlists` EXEMPT — `:12` is a DOCSTRING example, `--out` is REQUIRED (`:369`/`:390-392`), and the committed snapshot `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` must STAY COMMITTED because `stage.sh:506-509` reads it and it ships as release payload**; checkpoint_metrics EXEMPT (file present-and-committed + reserved-bucket consequence pinned); stage-reads-survive cross-writer consistency | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_doc_deny_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_doc_deny_test.sh` | pytest `tests/unit/tools/test_doc_write_ephemeral_deny.py` + `test_comment_edit_ephemeral_deny.py` (`.ephemeral/` in both `_DENYLIST_PREFIXES`; `.agents/` still denied; legal target proceeds; `doc_commit_service` denylist carries `.ephemeral/`; denial loud not silent) | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `ephemeral_janitor_unit_test` (NEW 2026-12-05) | `cd $WT && timeout 300 env PYTHON_BIN=<canonical-venv>/bin/python bash tests/packs/ephemeral_janitor_unit_test.sh` | pytest `tests/unit/test_disk_class_ephemeral.py` — ONE class key `ephemeral-dir` EDITED IN PLACE · MEASURE-ONLY interlock (`--apply` rc=2 while `byte_budget == 0`) · equal-share `floor(B/n)` + remainder headroom · age = max_descendant_mtime/st_btime (mtime fallback recorded) · floors aliased to sibling constants · oldest-first over `select_by_bytes()` · EXCESS only · unit = deepest classified leaf · the FIVE legs (ownership UNKNOWN ⇒ refusal; liveness = owner engaged states + creator-PID marker; unpushed evaluated for real; cleanliness = trackedness probe) · registration LOCAL override under the six S1 conditions, receipt-recorded, never for a registered non-canonical worktree · tap = owner terminal event · the pump's NEVER list (age/size alone, quiet owner, untapped unit, tracked file, `.agents/` path, git writes, the `.ephemeral/` ROOT, a percentage target, a registered non-canonical worktree) · `--apply` re-check before each removal (rc=4) · `run-residue` ONLY with the five `DiskEvent.as_dict()` keys, append-a-record via read-modify-write under lock; never byte-append, `bytes_total` positive · exit codes 0/2/3/4/5 · **OI-11 — MEASURE proceeds with ownership UNKNOWN; exit 3 only for APPLY (see also the related legs at :373/:374 and the acceptance criterion at :643, which already state the ruled shape)** · the `byte_budget == 0` tripwire (the measure-only state cannot silently become armed) · census edits (a)+(c) landed atomically in-branch with the module (M2) — (b) is NOT in the ceremony, it rides the Emperor's budget bump — + shell-list ↔ daemon-mirror byte parity + STRICT census · drift-tripwire skip predicate must not silently disable guarding | Last run: not yet (planned — Phase 6) | ⚪ PENDING |
| `credential_literal_scan_test` (UPDATE 2026-12-05 — legs extended) | `cd $WT && timeout 900 env PYTHON_BIN=<canonical-venv>/bin/python bash test/packs/credential_literal_scan_test.sh` (EXISTING row — real path `test/packs/`, V-5; `timeout 900` kept; ~54 s) | EXTENDED: the sweep now IMPORTS the daemon classifier `daemon/services/credential_literal_scan.py` (one truth; **M8 API** — public function names; `repo_root` PARAMETER instead of the module-level `REPO_ROOT`; the control's `tracked_files` monkeypatch retargets to the module; TOKEN parts-assembled; the pinned digest SHIPS IN CODE — disclosed) + `tests/unit/test_credential_literal_scan_module.py` parity legs (nine shapes byte-identical; merged SECOND enumeration source-tagged; separate counters; fresh scan; `>1000` tracked-set; ephemeral predicate "enumeration ran"; nine-shape ephemeral control; negative control; write-time refusal still deferred, precondition met) | Last run: not yet (planned — Phase 6; row's own last measured run 2026-12-05 @ `sonic/sweep-pinned-net-shapes`, 23 nodes GREEN) | ⚪ PENDING |
<!-- ephemeral-split-pack-registration-20261205-end -->
```

**Draft notes:** (1) leg counts/censuses are filled from REAL runs at Phase 6; (2) new packs under `tests/packs/`, credential pack stays at `test/packs/` (V-5); (3) `PYTHON_BIN` REQUIRED in worktrees; (4) the tripwire half is PARSE-ONLY — no fixture command executes; (5) the janitor's sibling-facing legs are presence-keyed VISIBLE SKIPS when the sibling modules are absent from the tree (our base) — never silent greens. **(5) STALE — at our base `6e27995e` the sibling modules are PRESENT (V-13 :32; F-17 :535): the sibling-facing legs are ENFORCEABLE, not visible skips.**

---

## 4. Mutation matrix

REV-4 discipline unchanged: RED→GREEN; counts are **ESTIMATES**; the binding contract is "exactly the named leg RED, all other legs green"; all mutations run on scratch fixtures.

**Completeness rule (review cycle 1, updated approver iteration 001; LEG CROSS-CHECK folded at approver iteration 002; activation-set fold at approver iteration 003):** the §4 matrix has 48 ROWS, of which the RETIRED `M-KILL-1` is not live ⇒ 47 live ids; addenda: §10, §11, §13 ⇒ 50 live ids / 51 rows. Every mutation id referenced anywhere in this document — §1.1, §2, §4, §7, §8, §10, §11, §13 — is DEFINED with its expected RED leg, expected counts and a restore proof. **Every RED leg a §4 row cites is DEFINED in this document** — in §2.x, §3, §10, §11, §12 or the new §13: the approver-002 leg cross-check closed **17 leg-name gaps + 5 prose-only leg references (9 rows re-pointed at a named leg), 22 legs newly DEFINED in §12, 0 leg left undefined**. §4 and §7 agree exactly; no row is referenced without a definition, and no row is defined without a home.

| ID | Mutation (what to break, where) | Expected RED leg | Expected counts (estimate) | Restore proof |
|---|---|---|---|---|
| **M-ROUTER-1** | Disable the redirect hook — `route_write_path()` returns the original path unconditionally | `test_write_file_redirects_ephemeral_class` RED (bytes land under `.agents/`; the mirror absent); `test_result_line_names_both_paths` RED | 2F / rest-P / 0S in router pack | Revert ⇒ both GREEN; the fixture root has no stray `.agents/` write |
| **M-ROUTER-2** | Invert precedence — first-match-wins over unsorted classes | `test_most_specific_wins_more_segments` + `test_equal_segments_longer_literal_prefix_wins` RED (the wrong class id named verbatim) | 2F / rest-P / 0S in router pack | Revert ⇒ the most-specific class wins; `RouteDecision.class_id` matches the manifest |
| **M-ROUTER-3** | Skip copy-on-write — edit a committed ephemeral-shaped file IN PLACE | `test_committed_original_byte_identical_after_edit` RED (the original's sha changed — the offending path named verbatim); `test_edit_of_committed_ephemeral_copies_on_write` RED | 2F / rest-P / 0S in router pack | Revert ⇒ the original is sha-identical again; the edit bytes live at the mirror only |
| **M-GITIGNORE-1** | Remove the `/.ephemeral/` rule from the SCRATCH fixture's `.gitignore` (or unanchor it) | **L1** RED (the rule is not named, or an unanchored pattern — the leading-`/` assertion fails); **L3** RED (the canary shows as `?? .ephemeral/…`); with the unanchored variant **L4** RED names the escaped nested path | 2–3F / rest-P / 0S in gate pack | Restore the rule ⇒ L1/L3/L4 GREEN; status clean of `.ephemeral/` |
| **M-GATE-1** | Seed a stray NEW file `.agents/tester/RESULTS/<date>-x.md` in the scratch repo's index | **L6** RED + **L7** RED — the refusal names the path AND the class (`tester-results`) verbatim, with the mirror + fix fields | 2F / rest-P / 0S in gate pack | Remove the canary (scoped single-file) ⇒ L6/L7 GREEN |
| **M-GATE-2** | MODIFY a tracked ephemeral-shaped file under `.agents/` and stage it | **L6** RED (the `--diff-filter=AM` leg names the modified path + class) | 1F / rest-P / 0S in gate pack | `git checkout -- <path>` in the scratch repo ⇒ GREEN |
| **M-WALK-1** | Drop `.ephemeral` from the walk allowlist (restore `{".agents"}`) | `test_ephemeral_walkable_as_sibling_of_agents` RED (§2.7 — the `.ephemeral` walk arm is inactive, so the just-written file is invisible to glob/grep); `test_near_miss_names_stay_pruned` stays GREEN (the mutation must not weaken it) | 2–3F / rest-P / 0S in readthrough pack | Re-add ⇒ GREEN; `.ephemeral-x`/`.agentss` still pruned |
| **M-SWEEP-1** | Drop the ephemeral enumeration — the sweep skips the `.ephemeral/` source-tagged stream | `test_nine_shape_ephemeral_control` RED (§2.12 — the seeded shapes uncounted; the census shows `ephemeral_files=0`); **the tracked census is UNCHANGED** (that contrast is the point) | 1–2F / rest-P / 0S in credential pack | Restore the enumeration ⇒ GREEN; the tracked census byte-identical to pre-mutation |
| **M-JANITOR-1** | Ignore live-lane ownership — the pump treats `OWNED_BY_LIVE_LANE` as reclaimable | `test_live_lane_subtree_never_reclaimed` RED (DEFINED in §11; the live lane's fixture subtree deleted — the deletion is asserted, not assumed); `test_ownership_unknown_refuses` RED (the existing §2.11 leg) | 2F / rest-P / 0S in janitor pack | Restore the verdict gate ⇒ GREEN; the fixture subtree intact |
| **M-WRITER-1** | `install_audit` NOT re-pointed — restore the `.agents/…` path | `test_install_audit_repointed_to_ephemeral` RED (the constant resolves under `.agents/`); `test_migration_script_repointed_together` RED (the two consumers diverge) | 2F / rest-P / 0S in writers pack | Restore the re-point ⇒ both GREEN; one constant, both consumers agree |
| **M-WRITER-2** | `tool-categories.json` removed from the committed tree | `test_checkpoint_metrics_exempt_stays_committed` RED (the artifact is absent); the reserved-bucket leg demonstrates the fold (`:426`) — the pin is the PRESENCE obligation, not the fold | 1–2F / rest-P / 0S in writers pack | Restore the committed artifact ⇒ GREEN; categories resolve normally |
| **M-WRITER-3** *(NEW — the EXEMPT invariant)* | **EXEMPT — re-pointing `gen_tool_usage_allowlists` is the MUTATION UNDER TEST (the design keeps it COMMITTED)**: move the committed allowlists snapshot into `.ephemeral/`; the `tool_usage_digest.py` arm is ALREADY-EPHEMERAL-BY-IGNORE (its default digests output is ignored by the leaf `.gitignore:96`) — re-pointing it, or removing `.gitignore:96`, ⇒ RED (R-C5) | `test_gen_tool_usage_allowlists_is_exempt_and_not_repointed` RED (the committed snapshot is gone; the stage's read at `stage.sh:506-509` loses its input) + `test_stage_reads_survive_the_repoint` RED | 2F / rest-P / 0S in writers pack | Restore the committed snapshot ⇒ GREEN; the stage leg reads it from `.agents/` |
| **M-MANIFEST-1** | Break self-exclusion — a pattern matching the manifest's own path, never-classify set bypassed | `test_manifest_self_matching_pattern_fails_loud` / `test_self_exclusion_invariant` RED | 1–2F / rest-P / 0S in router pack | Restore ⇒ the load is refused (a manifest that swallows its own vocabulary is a defect) |
| **M-MANIFEST-2** | The project override is ignored — the loader skips the override file | `test_project_override_wins_over_default` RED (a reclassified path uses the DEFAULT's decision); `test_override_adds_class` RED | 2F / rest-P / 0S in router pack | Restore ⇒ the per-class override is respected; the default stays active elsewhere |
| **M-DEFAULT-1** | Unmatched path redirected — break the fail-safe (an unmatched path gets an ephemeral classification) | `test_unmatched_defaults_durable_across_both_layers` RED (an unknown path proposed for redirect — the fail-safe violation, path named verbatim); `test_unmatched_defaults_durable` RED | 2F / rest-P / 0S in router pack | Restore ⇒ the unknown artifact stays committed (the fail-safe, design §1.2) |
| **M-RESULTS-1** | The RESULTS direct `.md` routed ephemeral — the shape-split inverted for the receipt class | `test_direct_dated_report_is_durable` RED (`.agents/tester/RESULTS/2026-12-05-foo.md` proposed for redirect — the receipt class would vanish into git-ignored space); `test_canonical_class_list_is_fully_covered` RED (§12 — the canonical class list is no longer fully covered) | 2F / rest-P / 0S in router pack | Restore ⇒ the dated report stays durable; the bulk shapes stay ephemeral |
| **M-RESULTS-2** *(NEW — the M4 correction)* | Redirect a SERVED planning artifact — treat `.agents/shared/planning/<feature>/evidence/x.png` as ephemeral | `test_planning_subtree_is_durable` RED (a served artifact proposed for redirect — the path named verbatim) | 1F / rest-P / 0S in router pack | Restore ⇒ the whole planning subtree classifies durable; the non-planning shapes still ephemeral |
| **M-OVERLAY-1** | An omitted default class is disabled by the project layer | `test_omission_never_disables_a_default_class` RED (a default class silently vanishes) | 1F / rest-P / 0S in router pack | Restore ⇒ omission keeps the default in force |
| **M-OVERLAY-2** | Loosen a class to ephemeral without a `regenerability_test` | `test_loosening_to_ephemeral_requires_regenerability_test` RED (the loosening is accepted — the asymmetry breaks) | 1F / rest-P / 0S in router pack | Restore ⇒ fail loud without the block |
| **M-PARITY-1** | Seed a doc row the manifest lacks (or drop a manifest row the doc has) | `test_seeded_doc_row_absent_from_the_manifest_reds` RED (the id named verbatim) | 1F / rest-P / 0S in router pack | Restore ⇒ the id sets and id→durability maps are equal again |
| **M-SHADOW-1** | Shadow by PRESENCE instead of by NEWER (the superseded D-6) | `test_both_present_committed_newer_wins` RED (a stale mirror still shadows — the stale-copy hazard returns); `test_header_variants` RED (§2.7) | 2F / rest-P / 0S in readthrough pack | Restore ⇒ the mtime decides; the TIE prefers the mirror with a `shadow_tie` log |
| **M-SUBBUDGET-1** | Drop the mirror sub-budget | `test_mirror_sub_budget_bounds_the_walk` RED (the mirror consumes the committed tree's 10,000-candidate share; `stopped_reason` absent) | 1F / rest-P / 0S in readthrough pack | Restore ⇒ `stopped_reason=ephemeral_budget` bounds the mirror |
| **M-TRIP-1** | The tripwire never triggers | `test_ephemeral_class_shape_triggers` RED; `test_agents_literal_triggers` RED | 2F / rest-P / 0S in bash pack | Restore ⇒ the triggers fire; unmatched commands still pay nothing |
| **M-RECON-1** | The reconciler detects but never relocates | `test_new_untracked_file_is_relocated` RED (no `[ephemeral-reconciled]` line; the file stays under `.agents/`) | 1F / rest-P / 0S in bash pack | Restore ⇒ the relocation + the report line are back |
| **M-RECON-2** | The reconciler relocates a DURABLE path | `test_relocation_never_touches_a_durable_path` RED (the dated verdict `.md` moved — the path named verbatim) | 1F / rest-P / 0S in bash pack | Restore ⇒ durable paths are untouched |
| **M-SETTLED-1** | Drop the settled-index rule — allow a commit intent paired in the SAME command with an index-mutating verb | `test_commit_intent_paired_with_index_mutating_verb_is_refused` RED (a `git add -A && git commit` sails through — the offending command named verbatim) | 1–2F / rest-P / 0S in guard pack | Restore ⇒ refused with "stage in a separate call" |
| **M-MERGE-1** | Drop the merge-family range check — `merge --no-ff`/`cherry-pick`/`revert`/`rebase`/`pull`/`am` treated as ordinary commands | `test_merge_no_ff_is_commit_intent` RED; `test_merge_range_classified_by_name_status` RED (a merge carrying an ephemeral-class leak PROCEEDS — the hole-9 blind spot) | 2F / rest-P / 0S in guard pack | Restore ⇒ the range is classified; a durable-only range still proceeds |
| **M-MERGE-2** *(NEW — the M6 limiter)* | Re-introduce the `-- .agents/` limiter on the merge-range check (or narrow the pathspec back to `.agents/` only) | `test_merge_range_with_ephemeral_first_segment_is_refused` RED (a merge carrying an `.ephemeral` path PROCEEDS — the hard rule has no input at the pre-origin point). **Rationale, quoted from the review:** "gitignored, so tracked files cannot exist in a merge" is **exactly the trap the L2 leg exists for** — 40 tracked files under `test-results/` despite `.gitignore:68`. | 1F / rest-P / 0S in guard pack | Restore the widened pathspec (`-- .agents/ .ephemeral/`) ⇒ GREEN |
| **M-PULL-1** *(NEW — the M7 pull ruling)* | Stop refusing `git pull` in a project checkout (treat it as an ordinary command) | `test_git_pull_is_refused_in_a_project_checkout` RED (the giter's sealed Step 3 lands with no fix line — the fix line `git fetch origin latest && git merge --no-ff origin/latest` is missing from the refusal) | 1F / rest-P / 0S in guard pack | Restore the refusal ⇒ GREEN; `test_git_pull_is_inert_without_a_project_root` stays GREEN (inert elsewhere) |
| **M-HARD-1** | Drop the manifest-INDEPENDENT `.ephemeral/**` hard rule | `test_any_ephemeral_first_segment_is_refused_regardless_of_classification` RED (a force-added `.ephemeral/x` passes as unmatched⇒durable — the classifier inversion) | 1F / rest-P / 0S in guard pack | Restore ⇒ refused; the hard rule fires with the manifest absent too |
| **M-SEAM-1** | Unwire the `proc_run` seam (or inherit N9's fail-open import error) | `test_proc_run_seam_is_fail_closed` RED (the seam allows on import error) | 1F / rest-P / 0S in guard pack | Restore ⇒ the seam refuses |
| **M-SEAM-2** | Unwire the `service_start` seam | `test_service_start_seam_is_guarded_before_spawn` RED (a detached process spawns with a refusing commit) | 1F / rest-P / 0S in guard pack | Restore ⇒ no process spawned |
| **M-SEAM-3** | Remove `.ephemeral/` from `DOC_PATH_DENYLIST` | `test_doc_commit_denylist_includes_ephemeral` RED | 1F / rest-P / 0S in guard pack | Restore ⇒ the denylist carries it |
| **M-SEAM-4** | Unwire the `bash` argv/list form (string form only) | `test_bash_argv_form_is_guarded` RED | 1F / rest-P / 0S in guard pack | Restore ⇒ both forms guarded |
| **M-FAILOPEN-1** | Make a guard import error fail-OPEN (N9 inherited) | `test_never_fail_open` RED + `test_proc_run_seam_is_fail_closed` RED | 1–2F / rest-P / 0S in guard pack | Restore ⇒ fail-closed everywhere |
| **M-KILL-1'** | Let `0` yield report-only (the STRUCK §9.2 behaviour) | `test_no_value_of_switch_yields_report_only_gate` RED; `test_zero_turns_router_and_reconciler_off_but_keeps_gate_enforcing` RED | 2F / rest-P / 0S in kill-switch pack | Restore ⇒ `0` keeps the gate ENFORCING (louder, not weaker) |
| **M-KILL-2** | Parse garbage silently (`yes`/`off`/`false`/` 0`/`00` ⇒ off) — note `" 0"` is garbage **only under NO-STRIP** | `test_garbage_values_are_treated_as_on_with_an_error_naming_the_literal` RED; `test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion` RED | 1–2F / rest-P / 0S in kill-switch pack | Restore ⇒ garbage is ON + ERROR naming the literal |
| **M-KILL-3** *(NEW — the `""` row)* | Treat an EMPTY / whitespace-only value as OFF (instead of garbage ⇒ ON + ERROR) | `test_empty_string_is_garbage_and_treated_as_on_with_error` RED (an empty value silently disables the router) | 1F / rest-P / 0S in kill-switch pack | Restore ⇒ `""` is garbage ⇒ ON + ERROR |
| **M-GUARD-2** | The guard blocks the giter's own landing commit | `test_giter_landing_path_reaches_clean` + `test_durable_only_merge_range_proceeds` RED | 2F / rest-P / 0S in guard pack | Restore ⇒ the landing path reaches clean |
| **M-GUARD-3** *(REDEFINED — the kill-switch can no longer disable the guard)* | Make the kill-switch disable the commit guard | `test_no_value_of_switch_yields_report_only_gate` RED (kill-switch pack) + `test_zero_turns_router_and_reconciler_off_but_keeps_gate_enforcing` RED | 2F / rest-P / 0S in kill-switch pack | Restore ⇒ no value of the switch disables the guard |
| **M-ALLOW-1** | Drop the `.ephemeral` walk arm — restore `frozenset({".agents"})` | `test_walk_allowlist_arm_includes_ephemeral_and_prunes_near_misses` RED (§12 — the arms-pack walk arm: the frozenset pin + glob/grep-find legs — the just-written file is invisible); the near-miss half of that arm stays GREEN | 3F / rest-P / 0S in arms pack | Re-add ⇒ GREEN; `.ephemeral-x`/`.agentss` still pruned |
| **M-LCA-1** | Unclassified path passes the census — soften lcancheck's fail-set to a skip | `test_unclassified_path_fails_the_lcancheck_census` RED (§12 — arm 2; a synthetic unclassified path no longer fails — the arm's own property weakened, which IS the defect) | 1F / rest-P / 0S in arms pack | Restore the FAIL ⇒ GREEN; `.ephemeral/` still classified |
| **M-PROMPT-1** | A prompt names `.ephemeral/` BEFORE the regex is extended (fixture: add a prompt file referencing `.ephemeral/…` while `OPERATIONAL_AGENTS_PATHS_RE` is monkeypatched back to the `.agents`-only form) | `test_regex_widening_lands_before_any_prompt_names_ephemeral` RED (§12 — arm 3; the integrity check goes RED on the very prompt documenting the split) | 1F / rest-P / 0S in arms pack | Extend the regex (or remove the fixture prompt) ⇒ GREEN; the ordering constraint is re-asserted |
| **M-PROMPT-2** *(NEW — the second regex)* | Widen only ONE of the two regexes (leave `CROSS_AGENT_PATH_RE` narrow) | `test_both_agent_path_regexes_are_widened` RED (§12 — arm 3b; `CROSS_AGENT_PATH_RE` still flags the widened paths — the widening did not land for both) | 1F / rest-P / 0S in arms pack | Widen both ⇒ GREEN; the ordering leg stays GREEN |
| **M-INTERLOCK-1** | Let `--apply` act while `byte_budget == 0` | `test_apply_refuses_while_byte_budget_is_zero` RED (the measure-only interlock is gone — one guard failure becomes a deletion); `test_measure_only_state_cannot_silently_become_armed` RED (§2.11 — the `byte_budget == 0` tripwire) | 2F / rest-P / 0S in janitor pack | Restore ⇒ rc=2; measure-only; the tripwire holds |
| **M-EVENT-1** | Invent an event kind (or reuse `test-leak`) | `test_only_run_residue_event_kind_is_emitted` RED (the kind named verbatim) | 1F / rest-P / 0S in janitor pack | Restore ⇒ `run-residue` only, five keys, `bytes_total` positive |
| **M-L2-1** | Remove the STANDING L2 leg from the gate | `test_l2_standing_leg_is_evaluated_on_every_run` RED (the gate no longer asserts `git ls-files -- .ephemeral` empty on every run) | 1F / rest-P / 0S in gate pack | Restore ⇒ L2 runs every time (the `test-results` precedent holds) |
| **M-KILL-1** *(RETIRED into M-KILL-1')* | the REV-2 "flag=0 ⇒ lane-time gate report-only" claim | — | — | superseded by M-KILL-1' (the old row asserted the STRUCK behaviour) |

**Matrix-level acceptance:** every row executed against its pack; every RED signature observed (path/class verbatim where required); every restore returns the pack to PASS at the pre-mutation census; the final sweep over ALL eleven packs shows **net-new reds = 0**. The §7 receipt table lists exactly these ids, grouped by pack.

---

## 5. Fixtures & safety

REV-1/REV-2 F-1…F-13 all stand (mktemp FAKE_HOME + escape guard; never live-shaped paths; RED legs on scratch `git init` repos only; never the live install, never another lane's worktree; per-variable env scrub — never `env -u POSTGRES_*`; no bare `env`/`printenv`/`set`; no `#` inside backslash continuations + `bash -n` self-fence; `>1000` = tracked-set-only; dual-layer timeouts — 5-min default, credential pack's documented `timeout 900`; no daemon/DB/network; scoped single-file canary removal). ADDED for REV 3:

- **F-14 — scratch repos for the settled-index and merge-range legs.** Every guard leg that inspects an index or a merge range runs in its own scratch repo with local identity config (`user.name`/`user.email` set locally). The merge-range leg creates a second commit on a branch so `HEAD...<rev>` resolves inside the fixture. **No guard leg ever runs `git add`/`commit`/`merge` against the real worktree.**
- **F-15 — the tripwire is PARSE-ONLY.** Fixture command strings are inputs to the scanner; none is executed by a shell. The reconciler's "bash created this file" premise is simulated by the fixture creating the file directly (the reconciler's contract is over the tree delta, not the command).
- **F-16 — the reconciler race fixture** interleaves a real `write_file` with the reconciler on the same mirrored target under `_canonical_path_lock`; asserts no lost update and no torn file; never against a real checkout.
- **F-17 — the janitor fixtures are synthetic trees** under tmp dirs with fake `.ephemeral/<agent>/` subtrees (mtimes/btimes set explicitly with `os.utime` so age/floor behaviour is deterministic). **HISTORICAL NOTE (reconciled with V-13, review cycle 1):** at the design baseline `5a4fc688b` the sibling's modules were ABSENT from our tree; **the fast-forward landed, so at HEAD `6e27995e` they are PRESENT** (V-13 is the current fact) ⇒ the sibling-facing legs are **enforceable** on this branch, and only a module that is genuinely absent yields a VISIBLE SKIP with a reason (never a silent green). The sibling-facing behaviour is still pinned against module/function NAMES, never line numbers.
- **F-18 — the kill-switch fixtures** set the flag via the PROCESS environment of the test process (monkeypatched `os.environ` before the module reads it), and separately prove the bash tool-call `env` overlay does NOT reach it.
- **F-19 — the credential module parity fixture** compares the daemon module's shape set against the former test literal — a pure in-memory comparison (no repo scan) so the parity leg stays fast.
- **F-21 — the RE-ANCHOR RECEIPT (standing leg).** This strategy's own anchors are verified at HEAD `6e27995e` on the day of implementation. **A pin that drifts at the next fast-forward must FAIL LOUD, not silently pass**: the pack asserts the re-anchor receipt — (a) every sibling anchor cited in this document resolves to a live construct in the tree at the running HEAD (a pin whose target vanished ⇒ RED naming the anchor); (b) the tree's HEAD matches the anchor basis recorded in §0.4 (a mismatch ⇒ RED with both shas); (c) the sibling modules this document pins against are PRESENT (the disk-system modules are now in our tree; a missing one ⇒ RED naming the module). The receipt is quoted in the pack's dated report.
- **F-21(b) — CONSTRUCTS, NOT SHAS (review cycle 1).** The receipt pins the **constructs** (a function/constant name resolves to a live definition), **NOT a sha**: a sha pin goes RED at stage after the Phase-7 merge — the tree's HEAD is *expected* to move. A sha may appear in the receipt as **provenance** (which HEAD the constructs were last verified against), never as a pass/fail predicate.
- **F-20 — measurement receipts quote both bases** (tip @ `5a4fc688b` vs the older reading @ `bf4bfde6e`, both timestamps; the `evidence/`/`.log` gap reported, never averaged).

---

## 6. The stage leg is a GITER BRIEF — not code (T10/A5; architect §8)

**No test runs, simulates, or stubs `stage.sh`.** The brief is the reviewable artifact; the pack's **BC-1** leg asserts it exists and carries every required statement; **BC-2** asserts the ONE ceremony record.

### 6.1 The exact 10-step release sequence (architect §8) — the brief's content

1. **Merge `origin/latest` into `feature/ephemeral-split` FIRST** (the architect's measurement at `772d1e8cb`: 41 commits ahead of the design baseline; OUR HEAD `6e27995e` is 66 commits past `5a4fc688b` and the fast-forward has LANDED ⇒ this step is DONE; L1 tip-identity requires HEAD == the integration tip (`non-tip-tree` ⇒ exit 78).
2. **Resolve the executor-family conflict ONCE in that merge** — carry BOTH sets in the `executor_family_paths()` heredoc (including `disk_class_ephemeral.py`); the merge commit must CONTAIN the complete heredoc (coverage verifies each declared path exists at the stamp).
3. `bash scripts/bump-pipeline-floor.sh <MERGE_SHA>` — the single writer for the scripts-pin pair; never hand-edit either. **BL-3 SPLIT — the executor-family DECLARATION lands IN-BRANCH with the module at Phase 5** (census: `tests/unit/test_disk_executor_family_declaration.py:103-113` asserts declaration PRESENCE); **the STAMP/FLOOR RE-PIN (`PIPELINE_SCRIPTS_REV` in `scripts/upgrade/lib.sh` AND `PIPELINE_SCRIPTS_FLOOR_COMMIT` in `daemon/tools/upgrade_tools.py`, BOTH = the MERGE commit sha) is the Phase-7 post-merge floor-bump** (precedent floor_bump `e71a66e55` = merge `2147c0298`); `lib.sh:737-776` validates REV == FLOOR + ancestry at STAGE time — a different assertion.
4. `scripts/bump_version.py` → a **BUMP commit on top** (it runs `uv sync` AFTER the edits — run it as its own commit; verify a clean tree before tagging).
5. **Resolve the slot AT PUSH TIME — SLOT HAZARD: `v0.32.26` AND `v0.32.27` are BOTH TAKEN** (the sibling's release + its re-dispatch #1; the `v0.32.27` tag exists locally at `6e27995e` and the tree tip is titled "re-dispatch #1 (v0.32.27)"). Re-check with `git ls-remote --tags origin` immediately before tagging and take the next free slot; **never `git fetch --tags`; never push `--tags`; never assume a number.**
6. **Annotated tag AT THE BUMP commit**: `git tag -a <slot> <BUMP_SHA>`.
7. **Push by explicit refspecs only** — `git push origin <branch>:refs/heads/latest` and `git push origin refs/tags/<slot>:refs/tags/<slot>`; **never force-push**.
8. `VERSION=<slot> bash scripts/upgrade/stage.sh <target>` — VERSION explicit; `git describe --tags --exact-match HEAD` must equal VERSION; staging never flips `current`; rollback = discard the staged dir.
9. `stage_scripts_pin_advance` — a foreign-clone pin refuses ⇒ the stage refuses (exit 78).
10. **NO PROMOTE.** The nonce ceremony is a separate act.

### 6.2 The claim lists (the brief must carry both verbatim)

- **MAY claim:** "built, tagged and staged at `<slot>`; the payload carries the router, the two-layer loader and the default manifest"; the stage receipts.
- **MAY NOT claim:** "the split is live"; "agents' writes are redirected" (the live daemon is still the previous release); "the diff is smaller" (the tracked tree is unchanged by construction).

### 6.3 The ONE sealed-prompt ceremony (leader L7 + C2) — and why BC-2 is a VISIBLE-SKIP

**The ceremony record is a HUMAN-LANE artifact.** The sealed prompt tree refuses agent writes at `daemon/tools/filesystem.py:1985`/`:2466` + `daemon/tools/prompt_artifacts.py`, so this lane cannot produce the ceremony record itself — it delivers the regex + guideline + notes TEXT + ONE ceremony REQUEST, and `agents/**` edits land in the prompt-versioning lane. **BC-2 is therefore a VISIBLE-SKIP with a reason** — NOT PASS and NOT FAIL — until the prompt-versioning lane lands the ceremony. A silent pass would be a lie; a silent fail would block the lane on another lane's work.

### 6.4 The ceremony record's content

The `agents/giter/workflow.md:102` G2-line rewrite (which tells the giter to commit `.agents/tester/RESULTS/*` evidence) AND the **pre-merge credential obligation** (the pack that NOTHING in the release lane runs today — V-31) are covered by **ONE** ceremony, not two. The ceremony record (BC-2) must contain:

- **Regenerate:** `python3 scripts/protection/generate_prompt_artifact_baseline.py`; **verify:** `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree <dir>` — **exit 0 = clean or baseline absent · exit 1 = drift** (usage :23, exit contract :25 — quoted from the real script, V-23/REV-2).
- **Re-pin the seal:** the `agents/giter/workflow.md` row in `SEALED_SHA_BASELINES` moves to the new **content-sha256** (NOT a commit sha). **The house rule: the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED.**
- **The pre-merge leg rides the same ceremony:** run the credential pack in the lane tree before `merge --no-ff` (the quiescence slot) — ~54 s; the stage-time tracked sweep = **NAMED FOLLOW-UP, not v1** (SE-1) — the v1 second net is the giter pre-merge leg; the ephemeral enumeration is **vacuous at stage** (the stage tree has no `.ephemeral/`), and that is stated as the named residual.

---

## 7. Execution plan & evidence

**Ordering (REV 3):**

```
 1. unit (classification + overlay + doc parity)   → test_ephemeral_router.py + test_ephemeral_manifest_overlay.py + test_ephemeral_default_manifest_doc_parity.py
 2. tool (FS write sites + COW amendments)         → test_ephemeral_router_write_sites.py
 3. read-side + contextual walk + sub-budget       → test_ephemeral_readthrough.py + test_ephemeral_walk_contextual.py
 4. bash write side (tripwire TRIGGER + reconciler) → test_ephemeral_bash_tripwire.py + test_ephemeral_bash_reconciler.py
 5. commit guard (A-extended: settled-index, merge-family, hard rule, 4 seams) → test_git_commit_guard.py
 6. kill-switch semantics                          → test_ephemeral_kill_switch.py
 7. allowlist arms (five arms + ordering)          → test_ephemeral_allowlist_arms.py
 8. code writers (re-point/exempt)                 → test_ephemeral_code_writers.py
 9. doc denies (A2)                                → test_doc_write_ephemeral_deny.py + test_comment_edit_ephemeral_deny.py
10. pack (gate L1–L8 + U-GATE + BC-1/BC-2)         → tests/packs/ephemeral_split_gate_test.sh
11. credential sweep + module parity               → existing test/packs/credential_literal_scan_test.sh + test_credential_literal_scan_module.py
12. janitor (measure-only, five legs)              → test_disk_class_ephemeral.py
```

Rationale: (1) precedes everything that classifies; (2)+(3) precede (4) (the reconciler reuses the router's relocation machinery); (5) consumes the gate's I/O half; (6) gates (2)/(4)'s flag-off behaviour; (7)–(9) are independent nets; (10) integrates (1)–(9) and carries the brief legs; (11) and (12) close the value-level and retention nets. Mutations execute immediately after each step's first GREEN run.

**One pack per worker** (rule.md:19): eleven packs, eleven dispatches.

**Receipts (A-6 world):** the **direct dated report** `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` — durable, instrument-written, NO new path class. Bulk attached to a run lives under the run dir (ephemeral) with the report LINKING it. A router cannot split a file — the limitation is restated in each receipt header. Size-based demotion = named follow-up.

**The receipt table the implementation phase must produce:**

| Pack | Legs run | RESULT line | Counts (F/P/S) | Mutations proven | Receipt |
|---|---|---|---|---|---|
| `ephemeral_router_unit_test` | S1/S2/T5 suites | `RESULT: PASS` | *(measured)* | M-ROUTER-1, M-ROUTER-2, M-ROUTER-3, M-MANIFEST-1, M-MANIFEST-2, M-DEFAULT-1, M-RESULTS-1, M-RESULTS-2, M-OVERLAY-1, M-OVERLAY-2, M-PARITY-1 | `.agents/tester/RESULTS/<date>-ephemeral-split-router.md` |
| `ephemeral_readthrough_unit_test` | S4/T4 suites | `RESULT: PASS` | *(measured)* | M-WALK-1, M-SHADOW-1, M-SUBBUDGET-1 | `…-<date>-ephemeral-split-readthrough.md` |
| `ephemeral_bash_write_side_test` | S5/T2 suites + roster | `RESULT: PASS` | *(measured)* | M-TRIP-1, M-RECON-1, M-RECON-2 | `…-ephemeral-split-bash-side.md` |
| `ephemeral_commit_guard_test` | S7/T1 suite (merge-range limiter + `git pull` + settled-index scope) | `RESULT: PASS` | *(measured)* | M-SETTLED-1, M-MERGE-1, M-MERGE-2, M-PULL-1, M-HARD-1, M-SEAM-1, M-SEAM-2, M-SEAM-3, M-SEAM-4, M-FAILOPEN-1, M-GUARD-2 | `…-ephemeral-split-guard.md` |
| `ephemeral_kill_switch_test` | T3 suite (the three value classes under NO-STRIP: absent/`"1"` ⇒ ON; exactly `"0"` ⇒ OFF + gate ENFORCING + ERROR; garbage incl. `" 0"`/`0.0`/`false`/`off`/`""` ⇒ ON + ERROR) | `RESULT: PASS` | *(measured)* | M-KILL-1', M-KILL-2, M-KILL-3, M-GUARD-3 | `…-ephemeral-split-kill-switch.md` |
| `ephemeral_split_gate_test` | L1–L8 + U-GATE + BC-1 + **BC-2 (VISIBLE-SKIP until the ceremony lands)** | `RESULT: PASS` (with the BC-2 visible-skip disclosed) | *(measured)* | M-GITIGNORE-1, M-GATE-1, M-GATE-2, M-L2-1 | `…-ephemeral-split-gate.md` |
| `ephemeral_allowlist_arms_test` | five arms + arm 3b (`CROSS_AGENT_PATH_RE`) | `RESULT: PASS` | *(measured)* | M-ALLOW-1, M-LCA-1, M-PROMPT-1, M-PROMPT-2 | `…-ephemeral-split-arms.md` |
| `ephemeral_code_writers_test` | ONE re-pointed + THREE exempt | `RESULT: PASS` | *(measured)* | M-WRITER-1, M-WRITER-2, M-WRITER-3 | `…-ephemeral-split-writers.md` |
| `ephemeral_doc_deny_test` | A2 denies | `RESULT: PASS` | *(measured)* | — | `…-ephemeral-split-doc-deny.md` |
| `ephemeral_janitor_unit_test` | T6 suite (OI-11 + the `byte_budget == 0` tripwire) | `RESULT: PASS` | *(measured)* | M-JANITOR-1, M-INTERLOCK-1, M-EVENT-1 | `…-ephemeral-split-janitor.md` |
| `credential_literal_scan_test` (existing) | 23 + parity/ephemeral legs | `RESULT: PASS` | *(measured; tracked + ephemeral censuses separate)* | M-SWEEP-1 | existing PACKS.md row updated; dated report |
| **STANDING-L2 receipt** | `git ls-files -- .ephemeral` empty — **every gate run AND every stage** | the empty output quoted | — | M-L2-1 | inside the gate + stage dated reports |
| **measure-only receipt** | the janitor's dry-run measurement (measured bytes, share, excess, candidates) — **MEASURE proceeds even with ownership UNKNOWN (OI-11)**; exit 3 only for APPLY | quoted | — | — | inside the janitor dated report |
| **BC-2 ceremony receipt (VISIBLE-SKIP)** | the ceremony REQUEST this lane delivers + the reason BC-2 is skipped (the sealed tree refuses agent writes at `filesystem.py:1985`/`:2466` + `prompt_artifacts.py`; the ceremony lands in the prompt-versioning lane) | quoted as a VISIBLE-SKIP with reason | — | — | inside the gate dated report |

### 7.1 There is NO single AFTER number (deliverable 8 — review cycle 1)

The lane's after-state is **behavioural receipts + a tracked tree unchanged by construction** (no rewrite). There is **no single AFTER figure** to quote: the ≈7,274 already-committed `.agents/` files stay (R7); the diff shrinks only for NEW writes and only after a promote; and the split reduces VOLUME while the credential sweep's runners are what protect the VALUE (M3 — all three historical exposures are durable-class files the split leaves committed). **The receipts table above IS the after-state** — every row is a measurement, and the honest summary is the set of behaviours proven, not a number.

---

## 8. Acceptance — the checklist before stage

- [ ] All eleven packs registered (Phase-6 single ownership); each `RESULT: PASS` with measured counts.
- [ ] Every §4 mutation row executed: RED observed with the stated signature, reverted, GREEN re-observed, census restored.
- [ ] **net-new reds = 0** — the final sweep over all eleven packs shows zero newly-red tests vs the pre-commission baseline (verbatim; in the registered blockquote and the final dated report).
- [ ] **Bash-side coverage criterion:** a bash-written ephemeral-shaped file ends under `.ephemeral/` (reconciler) or is refused at commit (guard) — quoted in the bash-side dated report.
- [ ] **Giter-clean-tree criterion:** a durable-only merge range and a durable-only staged set PROCEED — the giter's tree reaches clean (the deadlock hole closed by test).
- [ ] **Manifest-fail-safe criterion:** an unmatched path is NOT redirected; a broken project layer routes NOTHING and the gate refuses anchored paths loudly, naming the manifest path and the parse error.
- [ ] **Kill-switch criterion:** no value of the flag yields report-only; `0` keeps the gate ENFORCING and louder; the bash `env` overlay cannot flip it; no runtime break-glass exists.
- [ ] **M4 criterion (the served planning tree):** every path under `.agents/shared/planning/**` classifies DURABLE (the served `planning` live_views root; no `.ephemeral` fallback); the `evidence/**` glob is recursive; the non-planning ephemeral shapes (tester `EVIDENCE/`, `RESULTS/raw|assets|evidence`, coder/devops `RESULTS/`, harness `raw/`) still redirect.
- [ ] **Merge-range criterion (M6):** the range check enumerates `-- .agents/ .ephemeral/`, allows `D`, and refuses a range whose first segment is `.ephemeral` (`test_merge_range_with_ephemeral_first_segment_is_refused`).
- [ ] **Pull + scope criterion (M7):** `git pull` is refused in a project checkout with the fix line `git fetch origin latest && git merge --no-ff origin/latest`, INERT without a project root; the settled-index check is unconditional within a project checkout.
- [ ] **Kill-switch criterion (review must-add + leader NO-STRIP ruling):** the RAW value is compared exactly with **no strip/trim/coercion** — exactly `"0"` ⇒ router/reconciler OFF (gate still **ENFORCING** + ERROR at startup); **every other value ⇒ ON**, and garbage (incl. `" 0"`, `0.0`, `false`, `off`, `""`) ⇒ ON + ERROR naming the literal; the boot read site is the daemon-start **process-env** read (the bash tool-call env overlay is not a channel); the tripwire at `0` is trigger-only; **no value of the switch yields report-only**.
- [ ] **OI-11 criterion:** with no census reader the janitor still MEASURES (ownership UNKNOWN) and only APPLY exits 3; the `byte_budget == 0` tripwire holds (the measure-only state cannot silently become armed). **[S5 rationale corrected (approver 002 C-1): a census reader DOES exist outside the daemon (`retire_stage_trees.sh`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply` (decisions.md:1350; design.md:635).]**
- [ ] **Refusal-text criterion:** the refusal string begins "REFUSED" and carries "mv, do NOT rm" (asserted exactly, not paraphrased).
- [ ] **Tie-break criterion:** on an `st_mtime_ns` tie the MIRROR is preferred and `shadow_tie` is logged.
- [ ] **Regex-first criterion (arm 3 + 3b):** BOTH regexes are widened BEFORE any prompt names `.ephemeral/` — `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) AND `CROSS_AGENT_PATH_RE` (`:239`); the test at `tests/unit/tools/test_prompt_section_reference_integrity.py:609` exercises `CROSS_AGENT_PATH_RE` (`:239`) — `:609` is a TEST FUNCTION, not a regex.
- [ ] **Code-writer criterion (revised; approver 002 R-C5):** ONE re-pointed + THREE exempt — install-audit (+ its migration script `kms_lite_raw_row_migrate.py`) is re-pointed; `gen_tool_usage_allowlists`, `checkpoint_metrics`, and `tool_usage_digest` are EXEMPT (the committed allowlists snapshot stays committed and is read by the stage leg at `stage.sh:506-509`; `tool_usage_digest` is ALREADY-EPHEMERAL-BY-IGNORE — its default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` is ignored by the leaf `.gitignore:96`; re-pointing it, or removing `.gitignore:96`, ⇒ RED).
- [ ] **BC-2 is a VISIBLE-SKIP with a reason** (not PASS, not FAIL) until the prompt-versioning lane lands the ONE ceremony.
- [ ] **No single AFTER number** — the after-state is the receipts set + a tracked tree unchanged by construction (§7.1).
- [ ] **STANDING-L2 criterion:** `git ls-files -- .ephemeral` empty is asserted on EVERY gate run and named in the stage brief (with the 40-under-`test-results` precedent quoted).
- [ ] **Doc-parity criterion:** the shipped guideline's class block and `DEFAULT_MANIFEST_YAML` have identical id sets and id→durability maps; the seeded-row mutation REDS.
- [ ] **Measure-only criterion:** the janitor's `--apply` refuses rc=2 while `byte_budget == 0`; the dry-run measurement is reported.
- [ ] Receipts present as direct dated reports at `.agents/tester/RESULTS/<date>-*.md` (instrument-written; NO new receipt path class), each carrying pack, legs, RESULT line, counts, mutation proofs, fixture provenance, and the measurement basis with BOTH timestamps.
- [ ] No live-shaped path touched; zero `.ephemeral/` entries in the real worktree status; no stray `.agents/` writes outside the dated reports.
- [ ] BC-1: the brief carries the 10-step sequence + the MAY/MAY-NOT claim lists; BC-2: the ONE ceremony record (generator invocation + `--check` exit contract + the seal row + together-or-HARD-RED + the pre-merge credential obligation riding the same ceremony).
- [ ] The six unresolved classification rows appear in the "first manifest review candidates" table, ship `durable` + `pending: true`, and are visible-skipped in the classification tests — present, marked, owner-named, NOT failures.

---

## 9. Open items — the final marker inventory

**Active markers in this document: exactly `[EMPEROR-DECISION]` ×2 and `[PENDING-SIBLING-CONFIRM]` ×7 — total live 9, matching the ledger's §2I.2 inventory (review cycle 1). The re-anchor marker is CLEARED (×0) — every sibling anchor is re-anchored against our HEAD `6e27995e` (§0.4 + §5 F-21/F-21(b) make a drifting pin fail loud).**

| Marker | # | Item | Owner |
|---|---|---|---|
| **[EMPEROR-DECISION]** | 1 | The **byte-budget ruling for the `ephemeral-dir` class** — the activation switch for removal (and the four-file policy bump that follows it: doc frontmatter + `agents/ari/skill-set.yaml` version + `EXPECTED_POLICY_VERSION` + the guard's pinned budgets dict). Until ruled: `byte_budget` stays 0 ⇒ the janitor is MEASURE-ONLY by the `--apply` interlock. | Emperor (leader decision 3) |
| **[EMPEROR-DECISION]** | 2 | **Whether the A3 write-time credential refusal enters scope** (NEW at review cycle 1). The plain sentence for the Emperor: **the split ALONE does not stop the incident class** — all three real historical exposures are durable-class files the split leaves committed (`inventory.md:349`, `:368`); value-level protection comes from the credential sweep's **runners** — the **giter pre-merge leg + the pytest pack ONLY**; the **stage-time sweep is a NAMED FOLLOW-UP** (SE-1 — design.md:852/:1280; plan-overview.md:144; guideline-plan.md:147), not a v1 runner, not from the split. The write-time refusal's precondition (the classifier moved into `daemon/services/credential_literal_scan.py`, §2.12) is now MET — the decision is scope, not feasibility. | Emperor (leader decision 2) |
| **[PENDING-SIBLING-CONFIRM]** | 7 | S1 registration shape (local override vs a class-scoped "registered managed root" concept) · S2 liveness scope (owner engaged states + creator-PID marker; `evaluate_liveness()` NOT applied to residue units) · S3 removal order (oldest-first over the `select_by_bytes()` set) · S4 the `run-residue` event transport (`$XDG_STATE_HOME/ensemble/disk-events.json`, append-only) · S5 the census READER for `wt.active.*`/`wt.claim.*` — the stated assumption is FACTUALLY WRONG but CONSERVATIVE: a census reader exists outside the daemon (`scripts/maintenance/retire_stage_trees.sh:39-42`, `:282-295`); design.md:635 carries the corrected convention; errs toward REFUSING removal (fail-closed) · S6 exit code 3 = census-incomplete (reserved) · S7 the registration is an in-place EDIT of the reserved `ephemeral-dir` row with `byte_budget` untouched until ruled | sibling lane (7 questions, architect §2.3) |
| **re-anchored anchor set (marker CLEARED)** | — | Every sibling file:line the architect verified at `772d1e8cb` is **re-anchored at `6e27995e`** (§0.4). The named constructs — `decide_reclaim_eligibility` `:1653`, `evaluate_liveness` `:1122`, `evaluate_lane_ownership` `:1230`, `lane_ownerships_from_kv_rows` `:1394`, `census_read_is_complete` `:1383`, `compute_ceiling_budget` `:1552`, `select_by_bytes` `:1586`, `max_descendant_mtime` `:2040`, `BudgetEntry` `:222`, `BUDGET_TABLE` `:285` + the reserved `ephemeral-dir` row `:386-399`, `DiskEvent.as_dict()` `:557`, `parse_event` `:567`, the drift tripwire `test_drift_tripwire` `:372` (+ the NEW `test_drift_tripwire_executability` `:430`), the executor-family census files, the policy doc (our class = **Class 8** `:198`), `lib.sh` scripts-pin pair (`PIPELINE_SCRIPTS_REV` `:105`) + `daemon/tools/upgrade_tools.py` floor `:4932`. **Tests pin BEHAVIOUR + module/function names; the anchors are documentation, not test inputs**, and §5 F-21 makes a drifted pin fail loud. | this lane (re-anchored 2026-12-05) |

### 9.1 Migration note — retired markers (none is active any more)

| Former marker / item | Now | Resolution |
|---|---|---|
| `[PENDING-ARCHITECTURE-VERDICT]` ×2 | **RESOLVED** | (1) the giter-deadlock mechanism ⇒ architect §1.3/§3.4 rules (durable-only ranges/staged sets proceed; the merge-family range check); (2) the reconciler cost/trigger set ⇒ architect §1.4 (two narrow enumerations, triggered only; cost legs are MEASUREMENT) |
| `[PENDING-CLASSIFICATION]` ×6 | **RETIRED as a marker** | leader L4: the rows ship `durable` + `pending: true` (NO marker string in the manifest) and appear in the "first manifest review candidates" table; the strategy's visible-skips reference that table |
| `[PENDING-INTERFACE-CONFIRM]` | **RENAMED** | the 7 sibling questions are now `[PENDING-SIBLING-CONFIRM]` ×7 (architect §2.3) |
| `[PENDING-BASELINE-CEREMONY]` | **RETIRED** | leader L7: ONE ceremony covers the G2-line rewrite AND the pre-merge credential obligation; the mechanism is verified (generator + `--check` 0/1 + `SEALED_SHA_BASELINES` content-sha256 + together-or-HARD-RED) |
| Q-A (execution-position scanner reuse) | **RESOLVED for v1** | architect §1.1 Approach A: reuse the `_systemctl_guard` discipline; the extraction shape stays an implementation detail |
| Q-G (repo-local git hook) | **ROUTED to v2** | leader L1: adopt in v2 (define what/who/where then); v1 = daemon-side guard + release-time net |
| break-glass for the gate | **RESOLVED: NONE** | leader L2: no runtime toggle; the only lawful reclassification is an explicit, reviewed project-manifest override (disk-first fix) |
| `add`-under-`.agents/` trigger | **RESOLVED: v1** | leader L6: early feedback, gated by the same tripwire regex; unmatched commands pay nothing |
| router marker sidecar | **ROUTED to v1.1** | leader L5 (janitor §3.8 adjudication 2) |
| write-time credential refusal | **DEFERRED (precondition MET)** | T7's module move satisfies the precondition; the refusal itself remains a named follow-up |
| size-based demotion of oversized reports | **NAMED FOLLOW-UP** | not v1 (A-1/architect F3) |

---

*End of test-strategy.md REV 3 — architect fold applied (architecture-recommendation.md, binding where it rules) + leader L1–L7. ONE file written; no code, no prompt edits, no git mutations, no builds or tests.*

## 10. Root-anchor gate leg + mutation (approver iteration 001 — B1)

**The ruled invariant:** the redirect is ACTIVE only when the `.agents` anchor's parent is the **REPOSITORY ROOT** (`git rev-parse --show-toplevel`); nested anchors (`legacy/.agents`, `legacy/agent-prompt-immutability-sweep/2026-10-14-user-directive/.agents`, a monorepo sub-project root) are **UNMATCHED ⇒ DURABLE** (the write stays where the agent put it; nothing is created under `legacy/`).

**GATE LEG** — `test_redirect_is_active_only_for_root_anchor` (rides `ephemeral_router_unit_test` in §3; lives in `tests/unit/services/test_ephemeral_router.py`):
- **(a)** a write under `<repo>/.agents/<ephemeral-shape>/x` IS redirected to `<repo>/.ephemeral/…`
- **(b)** the SAME shape under `<repo>/legacy/.agents/…` is NOT redirected — it lands exactly where written
- **(c)** afterwards `git status --porcelain` shows NOTHING under `legacy/.ephemeral` (no directory created)
- **(d)** negative control: leg (a) must show the redirect so the leg cannot pass vacuously.

**MUTATION** — `M-ROOTANCHOR-1`: re-enable any-anchor matching in the router (drop the anchor-parent == show-toplevel comparison) ⇒ legs (b)/(c) of `test_redirect_is_active_only_for_root_anchor` go RED. The anchor is the comparison `os.path.dirname(<anchor>) == git rev-parse --show-toplevel`; the RED proof is: diff the mutated copy against the clean one, run the leg, assert legs (b)/(c) RED with the offending path named verbatim.

## 11. Ignore-line activation + event byte semantics (approver iteration 002 — A-1, A-2, B-5)

**R-A1 (rule):** The redirect is ACTIVE only when BOTH hold: (i) the `.agents` anchor's parent is the repository root (`git rev-parse --show-toplevel`), AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/` (read once per REPOSITORY ROOT per process — keyed and invalidated WITH the manifest cache by that root `.gitignore`'s `(mtime, size)`; NOT process-wide). Absent the ignore line ⇒ NO redirect ⇒ UNMATCHED ⇒ DURABLE. PROOF: redirect set ≡ ignore-rule set by construction. Follow-up (owner: each project's lane): other projects adopt by adding the ignore line.
- GATE LEG `test_redirect_requires_ignore_rule` (unit `tests/unit/services/test_ephemeral_router.py`; rides `ephemeral_router_unit_test`): (a) a checkout WITH a root `.agents/` AND the line `/.ephemeral/` in its root `.gitignore` ⇒ redirect active; (b) the SAME checkout WITHOUT the ignore line ⇒ NO redirect (the write lands where written; durable); (c) negative control = (a), so the leg cannot pass vacuously.
- MUTATION `M-IGNOREGATE-1`: drop the ignore-line check ⇒ leg (b) of `test_redirect_requires_ignore_rule` redirects ⇒ RED (diff the mutated copy, run the leg, assert RED with the offending path named).

**R-A2 (rule):** `bytes_total` = the DELTA of bytes actually reclaimed in THIS pass; ZERO on a measure-only pass; a `run-residue` event is emitted ONLY when the delta > 0 (a measure-only pass writes its measurement record — never a consumption event). The sibling consumes `run-residue` as one-shot consumption feeding `TRIGGER_REASON_EVENT_BYTES_FLOOR` (`scripts/maintenance/disk_velocity.py:205`, `:210-215`, `:696-698`, `:878-881`; `VELOCITY_TRIGGER_BYTES` `:183-187` ≈ 6.95 GiB) — a cumulative reading trips its cleanup lane on phantom consumption.
- `test_measure_only_pass_emits_no_positive_bytes_total` — a measure-only pass writes its measurement record and emits NO `run-residue` event (`bytes_total` == 0).
- `test_reclaim_pass_emits_delta_bytes` — `bytes_total` == the bytes actually reclaimed in THIS pass (> 0 only then).
- `test_consecutive_measure_only_passes_never_trip_velocity` — N consecutive measure-only passes over a 1 GiB `.ephemeral/` tree never trip `TRIGGER_REASON_EVENT_BYTES_FLOOR`.

**B-5 (defined leg):** `test_live_lane_subtree_never_reclaimed` — an `OWNED_BY_LIVE_LANE` subtree is NEVER reclaimed even when oldest / largest / over-budget; negative control: the same subtree with a DEAD owner IS selectable. (Unit `tests/unit/test_disk_class_ephemeral.py`; rides `ephemeral_janitor_unit_test`.)
## 12. Mutation legs defined in the approver-002 pass (2026-12-06)

**Why this section exists.** The approver's §D item 12 required a cross-check of EVERY §4 mutation row (and the §10 / §11 / §13 addenda) against the leg inventories of this document — §2.x's test lists, §3's pack-scope table, §10, §11 and §13. The cross-check found **17 leg NAMES that a §4 row cites and that NO section defines**, plus **5 rows whose RED leg was PROSE-ONLY** (a descriptor, not a named leg) — **22 gaps** in total. **No mutation row was deleted; no mutation id was added or retired** — the §4 count is unchanged (the §4 matrix has 48 ROWS, of which the RETIRED `M-KILL-1` is not live ⇒ 47 live ids; addenda: §10, §11, §13 ⇒ 50 live ids / 51 rows) and §4 and §7 still agree exactly.

**Closure rule applied to each gap.** (a) If an **already-defined** leg carries the same property, the §4 row was **re-pointed** at it (9 rows re-pointed in total — 4 at a leg defined in §2.x, 5 at a leg newly defined below). (b) Otherwise the leg is **DEFINED HERE** — name, property, unit file, pack row — one entry per gap. **0 legs remain without a definition.**

### 12.1 The 22 legs defined in this pass

| # | Leg name | Property pinned | Unit file | Pack row (rides) |
|---|---|---|---|---|
| 1 | `test_write_file_redirects_ephemeral_class` | a `write_file` to a path the manifest classifies as an ephemeral-class shape is REDIRECTED — the bytes land in the `.ephemeral/` mirror and the committed path is NOT written (the mutation's RED signature: "bytes land under `.agents/`; the mirror absent") | `tests/unit/tools/test_ephemeral_router_write_sites.py` (§2.8) | `ephemeral_router_unit_test` |
| 2 | `test_result_line_names_both_paths` | the write result line names BOTH the original path AND the mirror it was redirected to (plus the class and the manifest version) — the `[ephemeral]` line of the §2.8 write-site suite | `tests/unit/tools/test_ephemeral_router_write_sites.py` (§2.8) | `ephemeral_router_unit_test` |
| 3 | `test_most_specific_wins_more_segments` | classification precedence: the class whose pattern has MORE path segments wins over a less specific class (a wrong class id is then named verbatim) | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 4 | `test_equal_segments_longer_literal_prefix_wins` | on a segment-count tie, the class with the LONGER LITERAL PREFIX wins | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 5 | `test_committed_original_byte_identical_after_edit` | after an edit of a committed ephemeral-shaped file, the COMMITTED ORIGINAL's bytes are byte-identical to their pre-edit value (sha256 unchanged) — the edit bytes live at the mirror only | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 6 | `test_edit_of_committed_ephemeral_copies_on_write` | the edit of a committed ephemeral-shaped file performs a COPY-ON-WRITE into the mirror (the mirror carries the post-edit bytes) instead of writing the committed file in place | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 7 | `test_install_audit_repointed_to_ephemeral` | the install-audit output path resolves under `.ephemeral/`, not under `.agents/` | `tests/unit/services/test_ephemeral_code_writers.py` (§2.13) | `ephemeral_code_writers_test` |
| 8 | `test_migration_script_repointed_together` | the migration script and install-audit share ONE re-pointed constant — both consumers resolve to the same path (re-pointing one alone diverges them) | `tests/unit/services/test_ephemeral_code_writers.py` (§2.13) | `ephemeral_code_writers_test` |
| 9 | `test_checkpoint_metrics_exempt_stays_committed` | `tool-categories.json` stays COMMITTED and present (EXEMPT by necessity — its absence folds every category into the reserved bucket); the pin is the PRESENCE obligation | `tests/unit/services/test_ephemeral_code_writers.py` (§2.13) | `ephemeral_code_writers_test` |
| 10 | `test_stage_reads_survive_the_repoint` | the stage leg still reads the committed allowlists snapshot from its committed path (`stage.sh:506-509`) — the release payload's input survives the re-point | `tests/unit/services/test_ephemeral_code_writers.py` (§2.13) | `ephemeral_code_writers_test` |
| 11 | `test_manifest_self_matching_pattern_fails_loud` | a manifest pattern that matches the manifest's OWN path fails loud — the load is refused (a manifest that swallows its own vocabulary is a defect) | `tests/unit/services/test_ephemeral_manifest_overlay.py` (§2.5) | `ephemeral_router_unit_test` |
| 12 | `test_self_exclusion_invariant` | the loader always excludes the manifest's own path from the never-classify set — self-exclusion is an invariant of every load | `tests/unit/services/test_ephemeral_manifest_overlay.py` (§2.5) | `ephemeral_router_unit_test` |
| 13 | `test_project_override_wins_over_default` | for the same class id, the PROJECT layer's decision wins over the DEFAULT layer's (a reclassified path then uses the project's decision, not the default's) | `tests/unit/services/test_ephemeral_manifest_overlay.py` (§2.5) | `ephemeral_router_unit_test` |
| 14 | `test_override_adds_class` | the project layer may ADD a class the default layer does not carry (an unknown id ADDS — it never disables) | `tests/unit/services/test_ephemeral_manifest_overlay.py` (§2.5) | `ephemeral_router_unit_test` |
| 15 | `test_unmatched_defaults_durable_across_both_layers` | a path matched by NEITHER layer is DURABLE in BOTH layers — the fail-safe holds across layers | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 16 | `test_unmatched_defaults_durable` | a single unmatched path is never proposed for a redirect (the unknown artifact stays committed) | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 17 | `test_direct_dated_report_is_durable` | the direct dated report `tester/RESULTS/<YYYY-MM-DD>-<slug>.md` classifies DURABLE — the receipt class never vanishes into ignored space | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 18 | `test_canonical_class_list_is_fully_covered` | every class in the leader's canonical class list is covered by a manifest class (canonical coverage) | `tests/unit/services/test_ephemeral_router.py` (§2.9) | `ephemeral_router_unit_test` |
| 19 | `test_walk_allowlist_arm_includes_ephemeral_and_prunes_near_misses` | arm 1: the walk allowlist INCLUDES the `.ephemeral` name (contextual — sibling-of-`.agents` only) and PRUNES the near-miss names; a just-written file is visible to glob/grep | `tests/unit/tools/test_ephemeral_allowlist_arms.py` (§2.13) | `ephemeral_allowlist_arms_test` |
| 20 | `test_unclassified_path_fails_the_lcancheck_census` | arm 2: an unclassified path FAILS the lcancheck census — the fail-set is never softened to a skip | `tests/unit/tools/test_ephemeral_allowlist_arms.py` (§2.13) | `ephemeral_allowlist_arms_test` |
| 21 | `test_regex_widening_lands_before_any_prompt_names_ephemeral` | arm 3 (ORDERING): the regex widening lands BEFORE any prompt names `.ephemeral/` | `tests/unit/tools/test_ephemeral_allowlist_arms.py` (§2.13) | `ephemeral_allowlist_arms_test` |
| 22 | `test_both_agent_path_regexes_are_widened` | arm 3b: BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) AND `CROSS_AGENT_PATH_RE` (`:239`) are widened — widening only one is a RED | `tests/unit/tools/test_ephemeral_allowlist_arms.py` (§2.13) | `ephemeral_allowlist_arms_test` |

### 12.2 M-ROUTER-3 — the two legs it cites, named

M-ROUTER-3's two RED legs were **PROSE-ONLY** in the matrix (named nowhere). Both are **NEW**: no leg in §2.1–§2.13, §3, §10 or §11 carries either property (§2.8's copy-on-write amendments pin the SEEDING order, the ROLLBACK target and the durable-write-over-mirror rule — none of them pins the committed original's byte identity or the copy-on-write itself), so both are DEFINED in §12.1 as entries **#5** and **#6**:

- **`test_committed_original_byte_identical_after_edit`** — unit `tests/unit/services/test_ephemeral_router.py`, pack `ephemeral_router_unit_test`. **Property pinned:** after an edit of a committed ephemeral-shaped file, the COMMITTED ORIGINAL's bytes are byte-identical to their pre-edit value (sha256 unchanged) — the edit bytes live at the mirror only. RED signature: the original's sha changed, with the offending path named verbatim.
- **`test_edit_of_committed_ephemeral_copies_on_write`** — unit `tests/unit/services/test_ephemeral_router.py`, pack `ephemeral_router_unit_test`. **Property pinned:** the edit of a committed ephemeral-shaped file performs a COPY-ON-WRITE into the mirror (the mirror carries the post-edit bytes) instead of writing the committed file in place. RED signature: the mirror does not carry the edit — the bytes never left the committed file.

### 12.3 Cross-check table — every §4 row (and the §10 / §11 addenda) against the leg inventories

| Mutation id | RED leg(s) the row cites | Defined at | Status | Action taken (approver-002) |
|---|---|---|---|---|
| **M-ROUTER-1** | `test_write_file_redirects_ephemeral_class` · `test_result_line_names_both_paths` | §12.1 #1 · §12.1 #2 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-ROUTER-2** | `test_most_specific_wins_more_segments` · `test_equal_segments_longer_literal_prefix_wins` | §12.1 #3 · §12.1 #4 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-ROUTER-3** | `test_committed_original_byte_identical_after_edit` · `test_edit_of_committed_ephemeral_copies_on_write` | §12.1 #5 · §12.1 #6 | GAP CLOSED (2) | both legs DEFINED in §12.1 (§12.2) |
| **M-GITIGNORE-1** | L1 · L3 · L4 | §3 :454 | OK | none |
| **M-GATE-1** | L6 · L7 | §3 :454 | OK | none |
| **M-GATE-2** | L6 | §3 :454 | OK | none |
| **M-WALK-1** | `test_ephemeral_walkable_as_sibling_of_agents` (re-pointed from the prose "the walk-allowlist legs") · `test_near_miss_names_stay_pruned` (must stay GREEN) | §2.7 :326 · §2.7 :327 | OK | ROW RE-POINTED at an already-defined leg |
| **M-SWEEP-1** | `test_nine_shape_ephemeral_control` (re-pointed from the prose "the ephemeral nine-shape control") | §2.12 :411 | OK | ROW RE-POINTED at an already-defined leg |
| **M-JANITOR-1** | `test_live_lane_subtree_never_reclaimed` · `test_ownership_unknown_refuses` | §11 :714 · §2.11 :372 | OK | none |
| **M-WRITER-1** | `test_install_audit_repointed_to_ephemeral` · `test_migration_script_repointed_together` | §12.1 #7 · §12.1 #8 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-WRITER-2** | `test_checkpoint_metrics_exempt_stays_committed` | §12.1 #9 | GAP CLOSED (1) | leg DEFINED in §12.1 |
| **M-WRITER-3** | `test_gen_tool_usage_allowlists_is_exempt_and_not_repointed` · `test_stage_reads_survive_the_repoint` | §2.13 :418 · §12.1 #10 | GAP CLOSED (1) | 2nd leg DEFINED in §12.1; 1st already defined |
| **M-MANIFEST-1** | `test_manifest_self_matching_pattern_fails_loud` · `test_self_exclusion_invariant` | §12.1 #11 · §12.1 #12 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-MANIFEST-2** | `test_project_override_wins_over_default` · `test_override_adds_class` | §12.1 #13 · §12.1 #14 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-DEFAULT-1** | `test_unmatched_defaults_durable_across_both_layers` · `test_unmatched_defaults_durable` | §12.1 #15 · §12.1 #16 | GAP CLOSED (2) | both legs DEFINED in §12.1 |
| **M-RESULTS-1** | `test_direct_dated_report_is_durable` · `test_canonical_class_list_is_fully_covered` (re-pointed from the prose "the canonical coverage leg") | §12.1 #17 · §12.1 #18 | GAP CLOSED (2) | leg #17 DEFINED; row RE-POINTED at the newly-defined #18 |
| **M-RESULTS-2** | `test_planning_subtree_is_durable` | §2.9 :343 | OK | none |
| **M-OVERLAY-1** | `test_omission_never_disables_a_default_class` | §2.5 :285 | OK | none |
| **M-OVERLAY-2** | `test_loosening_to_ephemeral_requires_regenerability_test` | §2.5 :289 | OK | none |
| **M-PARITY-1** | `test_seeded_doc_row_absent_from_the_manifest_reds` | §2.6 :311 | OK | none |
| **M-SHADOW-1** | `test_both_present_committed_newer_wins` · `test_header_variants` (re-pointed from the prose "the header-variant leg") | §2.7 :319 · §2.7 :321 | OK | ROW RE-POINTED at an already-defined leg |
| **M-SUBBUDGET-1** | `test_mirror_sub_budget_bounds_the_walk` | §2.7 :328 | OK | none |
| **M-TRIP-1** | `test_ephemeral_class_shape_triggers` · `test_agents_literal_triggers` | §2.2 :228 · §2.2 :229 | OK | none |
| **M-RECON-1** | `test_new_untracked_file_is_relocated` | §2.3 :240 | OK | none |
| **M-RECON-2** | `test_relocation_never_touches_a_durable_path` | §2.3 :242 | OK | none |
| **M-SETTLED-1** | `test_commit_intent_paired_with_index_mutating_verb_is_refused` | §2.1 :150 | OK | none |
| **M-MERGE-1** | `test_merge_no_ff_is_commit_intent` · `test_merge_range_classified_by_name_status` | §2.1 :156 · §2.1 :157 | OK | none |
| **M-MERGE-2** | `test_merge_range_with_ephemeral_first_segment_is_refused` | §2.1 :158 | OK | none |
| **M-PULL-1** | `test_git_pull_is_refused_in_a_project_checkout` | §2.1 :165 | OK | none |
| **M-HARD-1** | `test_any_ephemeral_first_segment_is_refused_regardless_of_classification` | §2.1 :171 | OK | none |
| **M-SEAM-1** | `test_proc_run_seam_is_fail_closed` | §2.1 :176 | OK | none |
| **M-SEAM-2** | `test_service_start_seam_is_guarded_before_spawn` | §2.1 :177 | OK | none |
| **M-SEAM-3** | `test_doc_commit_denylist_includes_ephemeral` | §2.1 :178 | OK | none |
| **M-SEAM-4** | `test_bash_argv_form_is_guarded` | §2.1 :175 | OK | none |
| **M-FAILOPEN-1** | `test_never_fail_open` · `test_proc_run_seam_is_fail_closed` | §2.1 :208 · §2.1 :176 | OK | none |
| **M-KILL-1'** | `test_no_value_of_switch_yields_report_only_gate` · `test_zero_turns_router_and_reconciler_off_but_keeps_gate_enforcing` | §2.4 :270 · §2.4 :266 | OK | none |
| **M-KILL-2** | `test_garbage_values_are_treated_as_on_with_an_error_naming_the_literal` · `test_parsing_is_exact_match_with_no_strip_no_trim_no_coercion` | §2.4 :269 · §2.4 :272 | OK | none |
| **M-KILL-3** | `test_empty_string_is_garbage_and_treated_as_on_with_error` | §2.4 :271 | OK | none |
| **M-GUARD-2** | `test_giter_landing_path_reaches_clean` · `test_durable_only_merge_range_proceeds` | §2.1 :218 · §2.1 :160 | OK | none |
| **M-GUARD-3** | `test_no_value_of_switch_yields_report_only_gate` · `test_zero_turns_router_and_reconciler_off_but_keeps_gate_enforcing` | §2.4 :270 · §2.4 :266 | OK | none |
| **M-ALLOW-1** | `test_walk_allowlist_arm_includes_ephemeral_and_prunes_near_misses` (re-pointed from the prose "the walk-allowlist legs") | §12.1 #19 | GAP CLOSED (1) | leg DEFINED in §12.1; row RE-POINTED at it |
| **M-LCA-1** | `test_unclassified_path_fails_the_lcancheck_census` (re-pointed from the prose "the arm-2 leg") | §12.1 #20 | GAP CLOSED (1) | leg DEFINED in §12.1; row RE-POINTED at it |
| **M-PROMPT-1** | `test_regex_widening_lands_before_any_prompt_names_ephemeral` (re-pointed from the prose "the arm-3 ordering leg") | §12.1 #21 | GAP CLOSED (1) | leg DEFINED in §12.1; row RE-POINTED at it |
| **M-PROMPT-2** | `test_both_agent_path_regexes_are_widened` (re-pointed from the prose "the arm-3b leg") | §12.1 #22 | GAP CLOSED (1) | leg DEFINED in §12.1; row RE-POINTED at it |
| **M-INTERLOCK-1** | `test_apply_refuses_while_byte_budget_is_zero` · `test_measure_only_state_cannot_silently_become_armed` (re-pointed from the prose "the tripwire leg") | §2.11 :363 · §2.11 :375 | OK | ROW RE-POINTED at an already-defined leg |
| **M-EVENT-1** | `test_only_run_residue_event_kind_is_emitted` | §2.11 :390 | OK | none |
| **M-L2-1** | `test_l2_standing_leg_is_evaluated_on_every_run` | §2.10 :351 | OK | none |
| **M-KILL-1** | (RETIRED row — no leg cited) | — | RETIRED (row kept verbatim) | none |
| **M-ROOTANCHOR-1** (§10) | legs (b)/(c) of `test_redirect_is_active_only_for_root_anchor` | §10 :695 | OK | none |
| **M-IGNOREGATE-1** (§11) | leg (b) of `test_redirect_requires_ignore_rule` | §11 :706 | OK | none |
| **M-ACTSET-1** (§13) | `test_guard_is_inert_in_non_adopting_checkout` · `test_read_side_never_consults_mirror_in_non_adopting_checkout` | §13 | GAP CLOSED (2) | both legs DEFINED in §13 |

**Cross-check tally.** 51 rows checked (48 in §4 + 3 addenda). **38 rows** cited only legs that were already defined (status OK after the pass — of these, 9 rows were RE-POINTED at a named leg: 4 at an already-defined §2.x leg and 5 whose prose-only reference was pointed at a leg newly defined in §12.1; M-ACTSET-1's two legs are defined in §13). **13 rows** carried at least one leg with no defining section; **22 legs** in total were closed — **17 leg names** now defined in §12.1 and **5 prose-only leg references** re-pointed at a leg defined in §12.1. **0 legs remain without a definition.** The §4 matrix has 48 ROWS, of which the RETIRED `M-KILL-1` is not live ⇒ 47 live ids; addenda: §10, §11, §13 ⇒ 50 live ids / 51 rows.

## 13. Activation-set + event legs (approver iteration 003 — BL-1, notes)

**GATE LEG `test_guard_is_inert_in_non_adopting_checkout`** — a checkout WITH a root `.agents/` but WITHOUT the `/.ephemeral/` ignore line: a staged ephemeral-class path is NOT refused (no refusal, no fix line emitted); negative control: the SAME checkout WITH the ignore line refuses the same staged path with an actionable fix line stating the adopting status.

**GATE LEG `test_read_side_never_consults_mirror_in_non_adopting_checkout`** — the same non-adopting checkout: `read_file` never computes/consults a mirror (no shadow header, no `+` marker); negative control: the adopting checkout shadows.

**MUTATION `M-ACTSET-1`** — drop the ignore-line condition from the guard's activation predicate (root anchor alone) ⇒ the non-adopting checkout REFUSES ⇒ RED (diff + run + assert).

**LEG `test_every_emitted_event_carries_bytes_total`** — every emitted `run-residue` event carries `bytes_total` EXPLICITLY (the consumer defaults an ABSENT field to 10 GiB — `scripts/maintenance/disk_velocity.py:225` `VELOCITY_EVENT_DEFAULTS[EVENT_KIND_RUN_RESIDUE]` — against `VELOCITY_TRIGGER_BYTES` ≈ 6.95 GiB, `:183-187`).

**LEG `test_event_file_is_written_by_read_modify_write_under_lock`** — the writer reads the WHOLE file (`read_event_records`, `disk_inflight_detector.py:1990`), appends the record, rewrites atomically via the `write_state` convention (temp + `os.replace`, `:1838`) under an exclusive `fcntl.flock` on `<events-file>.lock`; a byte-level append is the RED mutation (the reader parses the whole file as JSON).
