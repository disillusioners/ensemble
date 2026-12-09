# ephemeral-split — Inventory

**Provenance.** Source = wanderer (5 workers: `inv-daemon-write-map`, `inv-diskmgmt-interface`, `inv-tester-writers`, `inv-shared-approver-writers`, `inv-agents-readers-gates`); commit `5a4fc688b54dd9adebd01a70de97093083e27fbe` (v0.32.25); measured 2026-12-05T12:28Z–12:56Z; read-only, nothing modified. Persisted here verbatim on 2026-12-05 by the planner. §0.3 corrections table and §E unverified list are EVIDENCE, not draft — not smoothed.

---

# `.agents/` write-path inventory · write-mechanism code map · sibling disk-class interface map

**Read-only report** — commit `5a4fc688b54dd9adebd01a70de97093083e27fbe` (v0.32.25), worktree `/home/nea/ensemble-src-wt-ephemeral-split`, measured **2026-12-05T12:28Z–12:56Z**. Sibling branch read at tip `d50e47a220c45122ac40e753d05132a1b1cd9671`. Nothing was modified in any repo, worktree, or install; no bare `env`/`printenv`/`set` was run. Five worker reports were spot-checked against the pinned commit; corrections are listed in §0.3.

## 0. Summary

1. **The stated baseline was not measured at `5a4fc688b`.** Its totals (`.agents/` 5,756 files / 143.60 MiB; `RESULTS/` 2,591 / 58.29) reproduce **exactly** at the main checkout HEAD `bf4bfde6e` (2026-11-14). At `5a4fc688b` the tree is **18,110 files / 370.24 MiB**, `.agents/` is **7,274 files / 179.60 MiB (48.5 % of tracked bytes)**. The 2,224 commits in between added **1,518 files / ≈36.0 MiB under `.agents/`, zero deletions** — and 97 % of those files (1,477) landed in ephemeral-candidate shapes (tester RESULTS 627, shared/planning 446, tester EVIDENCE 330, coder RESULTS 74). Growth ≈ 72 files and ≈ 1.7 MiB per day.
2. **Ephemeral-candidate share (estimate, classification-based): ≈ 3,775 files / ≈ 113 MiB = 52 % of `.agents/` files and 63 % of its bytes.** Drivers: tester `RESULTS/<run-dir>/` evidence 61.7 MiB, tester `EVIDENCE/` 24.3 MiB, planning evidence-like subdirs 19.2 MiB, coder RESULTS 1.0 MiB, harness raw outputs ≈ 3.5 MiB (estimate).
3. **Almost nothing is written by code — it is written by prompts, and committed by one giter line.** The decisive policy is `agents/giter/workflow.md:102` (Close Gate G2 CLEAN): *"commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`), discard your scratch"*. Bulk evidence reaches git because the giter is told to commit it at lane clearance (e.g. `cc8d4af2f` 130 files/+10,522; `b93deeb88` 74 files/+16,669; `001aa21e3` 2,040 files/+119,427).
4. **Only four code paths write into the project `.agents/` tree**: `daemon/services/install_audit.py:53` (appends a jsonl *inside the plan tree*), `daemon/services/tool_usage_digest.py:55/:104` (digest write side), `scripts/gen_tool_usage_allowlists.py:12` (default `--out`), and the generated `daemon/checkpoint_metrics.py:420` artifact. Everything else is agent-authored via `write_file`/`edit_file` or **bash**.
5. **Enforcement asymmetry**: 26 agents can `write_file` (25 also `edit_file`) and are coverable by a router in `daemon/tools/filesystem.py:909` (`_resolve_within_workdir`; absolute-path trust at `:937`, `daemon/services/workspace_guard.py:91/:100`). But **16 agents — including `developer`, `developer[v2]`, `ari`, `approrover`×2, `project-manager`, `sonic-developer`, `sonic-leader`, `sonic-reviewer`, `sweeper`, `aegis`, `canary`, `cracker`, `hacker`, `maintenancer`, `skill-keeper` — have `write_file`/`edit_file` denied in meta.json** and reach disk through **bash** (`daemon/tools/bash.py:1315`, spawn `:1506/:1516`, no filesystem write guard). A `filesystem.py`-only router misses them.
6. **A hidden `.ephemeral/` dir is pruned from agent search today**: `daemon/tools/filesystem.py:142` `WALK_ALLOWED_HIDDEN_DIRS = frozenset({".agents"})` (applied `:1187-1191`). Without adding `.ephemeral`, an agent that writes there and greps for its output finds nothing.
7. **Hard-fail gates on any redirect** (verified): LCA census classifier `tests/integration/test_lcancheck_family_separation.py:967/:969/:971/:1087`; prompt-section integrity regex `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273`; release stage reads *committed* `.agents/shared/planning/tool-usage-metrics-p1/*.json` (`scripts/upgrade/stage.sh:506/:558`); project-skill loader confinement (`daemon/services/project_skill_source/manifest.py:150/:168`). 🟢
8. **Credential sweep gate scans TRACKED files only** (`tests/unit/test_credential_literal_scan.py:545-548`, `git ls-files`). An untracked `.ephemeral/` is invisible to it **by design** — sensitive material written there escapes the gate unless the gate is extended. First gate commit `55af59447` ships in **v0.32.21** (not v0.32.18); the nine-shape DSN commit `cf5697148` ships in **v0.32.23**. 🟢
9. **Sibling disk system has no file janitor to extend.** A "class" is a `BudgetEntry` row in `BUDGET_TABLE` (`scripts/maintenance/disk_class_budget.py:117-121`, `:166`) carrying bytes/guard/provenance — **no path, glob, or age fields**. The only deleter is `retire_stage_trees.sh:189` (`git worktree remove`, never `rm -rf`). A `.ephemeral/` janitor would be the **first file-deleting class** and needs a new declaration surface. 🟢
10. `.agents/` is a **development-tree-only** tree: the release payload ships `agents/`, `config.yaml`, `launcher.sh` only (`scripts/upgrade/stage.sh:312/:639`). 🟢 (stage lines verified; deploy.sh lines worker-cited).

## 0.3 Corrections to inputs (for the planning record)

| Item | Claimed | Verified at `5a4fc688b` |
|---|---|---|
| Baseline commit | "measured at 5a4fc688b" | equals main-checkout HEAD `bf4bfde6e` (5,756 files; `RESULTS/` 2,591 / 58.29 both reproduce there) |
| Baseline `evidence/ 1,329 / 57.36 MiB` | — | **not reproducible** under three rules at either commit (substring: 1,145→1,183; exact dir segment: 661→664; dir-segment-contains: 1,105→1,131). Gap reported, not averaged. |
| Aegis anchor `filesystem.py:197-215` trusts absolute paths | stale | that range is a docstring block; trust code is `filesystem.py:937` (+ `workspace_guard.py:91-100`) |
| "16 agents grant `filesystem`, 1 denies" (worker B) | inverted | **40 allow** the category; **17 deny `edit_file`**, **16 deny both** `write_file`+`edit_file` (JSON parse of all 55 `agents/*/meta.json`) |
| Credential gate "v0.32.18" (worker B) | wrong tag | first gate `55af59447` ∈ **v0.32.21**; `f7b7fbf86` ∈ v0.32.22; `cf5697148` ∈ v0.32.23 |
| My own first pass | awk artifacts | `"RESULTS/0/"` was 19 *files* starting with `0` (no such dir); planning depth split used the wrong loop bound — corrected below (evidence-like is **749 files / 19.22 MiB**, churn **137 commits / 886 touches**, not 13/161) |
| Sibling tip | `f906fac58` | branch tip is `d50e47a22` (f906fac58 is an ancestor) |

## 1. Measurement basis

| Scope | Files | Bytes (MiB) | Note |
|---|---:|---:|---|
| Whole tree | 18,110 | 370.24 | 388,219,972 B |
| `.agents/` | 7,274 | 179.60 | 188,323,092 B |
| tester | 4,364 | 104.23 | baseline 3,385 / 89.59 (at `bf4bfde6e`) |
| shared | 2,667 | 72.57 | baseline 2,219 / 52.59 |
| approver | 136 | 1.06 | 132 `*-tracking.md` + `active.md` + 3 displaced |
| coder | 77 | 1.03 | 74 under `RESULTS/2026-11-22-flipprep-mutations/` |
| reviewer | 23 | 0.32 | |
| tidier / designer / devops / worker / project-skills | 2 / 1 / 1 / 1 / 2 | 0.30 / 0.05 / 0.01 / 0.01 / 0.00 | |
| All `RESULTS` dirs (substring) | 3,296 | 73.87 | baseline 2,591 / 58.29 reproduces at `bf4bfde6e` |
| `evidence` exact dir segment | 664 | 11.25 | substring 1,183 / 39.24 |
| `.log` extension / basename contains | 384 / 444 | 19.56 / 20.07 | baseline 698 / 22.74 (rule unknown) |
| junit `.xml` | 7 | 0.83 | identical to baseline; all under `tester/EVIDENCE/2026-10-19-job-scoped-answer-gate/p*/` |
| coverage (basename) | 19 | 0.06 | baseline 17 / 0.04 |
| scratch (substring) | 13 | 0.07 | baseline 11 / 0.07 |

Churn: 2,613 of 7,095 commits in the last 90 days (since 2026-09-06) touch `.agents/` (**36.8 %**); all-time 3,402 commits since `84f53da3a` (2026-03-23).

## A. THE INVENTORY

### A.1 `.agents/tester/` — 4,364 files / 104.23 MiB

Churn = commits touching shape / file-touch events, 2026-09-06 → 2026-12-05.

| # | Path shape | Files / MiB | Writer & mechanism | Churn 90d | Typical commit | Class (rationale) |
|---|---|---:|---|---:|---|---|
| T1 | `RESULTS/<YYYY-MM-DD>-<slug>.md`, `sonic-<slug>-results.md` (direct) | 1,071 / 10.56 | Tester via `write_file`; **instructed**: `agents/tester/rule.md:119` ("RESULTS/ with dated report"), `:121` (`RESULTS/YYYY-MM-DD-*.md`), `:83`; `workflow.md:724` ("Write comprehensive test report to `.agents/tester/RESULTS/[date]-[test-name].md`"), `:331`, `:673` | 488 / 1,133 | `84f53da3a` (first RESULTS tree) | **Durable** (gate verdicts). Caveat: many reports embed bulk output (e.g. `2026-11-17-prompt-reload-compact-note-gate.md` 0.11 MiB) — a per-shape redirect cannot split inside a file. |
| T2 | `RESULTS/*.{py,txt,png,json,sh}` (direct, non-md) | 15 / 0.32 | Tester ad hoc; no code writer in `daemon/`,`tests/`,`scripts/`,`test/` | 11 / 19 | `648d9bd87` | **Ephemeral** (raw command output). |
| T3 | `RESULTS/raw/<run>/*` | 627 / 29.99 | Tester ad hoc (bash redirection / write_file); no generator; committed at lane clearance | 9 / 1,018 | `648d9bd87` (185 files, +70,840) | **Ephemeral** (bulk stdout dumps; largest `raw/2026-11-22-engine-flipprep-tester-gate/flipgate_b3_42_daemon.txt` 368 KB). |
| T4 | `RESULTS/assets/<run>/*` | 684 / 12.83 | same | 10 / 848 | `24924ce08` (38 files, +3,610) | **Ephemeral** (screenshots/png; includes a Chromium `journey/Default/*` profile with GPU caches and `.db` files). |
| T5 | `RESULTS/evidence/*` | 74 / 2.40 | same | 3 / 118 | — | **Ephemeral**. |
| T7 | `RESULTS/<dated-run-dir>/**` (≈15 dirs) | 730 / 16.49 | same; largest `2026-11-30-token-cost-phase1a-verification/` 306 / 10.99 (incl 7.46 MiB `R4_G8_mylane_inventory.txt`) | 20 / 947 | `001aa21e3` (2,040 files, +119,427) | **Ephemeral** (receipts/logs/json/png + harness scripts). |
| T8 | `EVIDENCE/<run>/**` | 554 / 24.26 | **No tester-prompt instruction** (`grep EVIDENCE/ agents/tester` = 0). Introduced by the durability commission's dispatch (first adds `b24cab33b`, `e1e9eadba`, `8a1a196f9`, 2026-10-05); referenced only in `PACKS.md:2161` and daemon docstrings (`daemon/repositories/report_injection/repository.py:2188`, `daemon/services/report_delivery_recovery.py:1445`) | 18 / 1,006 (10-05 → 11-30) | `b24cab33b` (16 files, +15,811) | **Ephemeral** (36 boot logs = 18.15 MiB under `2026-10-04-durability-f1f2-demo/logs/`; the 7 junit `.xml` live here). |
| T9 | `LESSONS/*.md` | 513 / 1.30 | Tester; `rule.md:93`; `workflow.md:332`, `:380`, `:388`, `:562` | 149 / 280 | `e215e4de0` | **Durable** knowledge. |
| T10 | `PACKS.md` | 1 / 1.99 | Tester hand-edits; `rule.md:70-71`, `:93`, `:119`, `:176`; `workflow.md:154`, `:494`, `:554-561`; no code writer | 643 / 643 | — | **Durable** registry. Readers: `test/packs/sonic_agent_defs_checks.py:305/:545/:936-954`; `tests/unit/test_disk_inflight_detector.py:3679` (CWD-relative). |
| T13a | `QUARANTINE.md` | 1 / 0.20 | Tester; `rule.md:79`, `:112`, `:114`; `workflow.md:598`, `:610` | 84 | `ad9df8b24` | **Durable** governance state. |
| T13b | `MOCK_TESTS.md` | 1 / 0.07 | Tester; `rule.md:105`, `:133`; `workflow.md:627`, `:681` | 19 | `84f53da3a` | **Durable** spec. |
| T13c | `README.md` | 1 / 0.00 | Tester; `rule.md:118`; `workflow.md:228` | 1 | `84f53da3a` | **Durable**. |
| T13d | `rules/ensure.md` | 1 / 0.01 | **User-owned, read-only** (`rule.md:76`, `:118`; `workflow.md:227`, `:237`; `soul.md:39`, `:87`) — yet 3 commits touched it 2026-10-31→11-30 | 3 | `546a3f4fa` | **Durable** user spec (🟡 the read-only doctrine was not holding). |
| T11 | `harness/**` (dbpool-phase0, eventloop-phase0, jobs-badge-cost) | 79 / 3.74 | No prompt; first add `7b5da7975` | 13 / 124 | `7b5da7975` (15 files, +6,608) | **Mixed**: harness `.py` durable-ish; `raw/` json/out/evidence ≈ 3.5 MiB ephemeral (estimate). |
| T12 | `skills/<name>/{<name>.md,skill.json,*.sh}` (5 skills) | 11 / 0.06 | No prompt; first add `fc266ad5a`. **Runtime-read** by the project-skill loader (`manifest.py:147-168`, depth-exact `<root>/.agents/<ns>/skills/<name>/skill.json`) | 11 / 43 | `fc266ad5a` | **Durable** (source; loaded at runtime). |
| T14 | `mutation/systemctl_guard_m6_mutation.py` | 1 / 0.02 | No prompt; `f85128eee` | 6 | `f85128eee` | **Durable** test code. |

Sum check: 1,071+15+627+684+74+730 = 3,201 RESULTS files / 72.58 MiB ✓. `COVERAGE.md` is named in `rule.md:93/:119` but **absent** from the tree.

### A.2 `.agents/shared/` — 2,667 files / 72.57 MiB

| # | Path shape | Files / MiB | Writer & mechanism | Churn 90d | Typical commit | Class |
|---|---|---:|---|---:|---|---|
| S1 | `planning/<feature>/*.md` (184 feature dirs; `plan-overview.md` ×184, `decisions.md` ×137, `phase1-5-plan.md`, `architecture-recommendation.md` ×108, …) | 1,663 / 48.90 | **Planner-dispatched workers** (`agents/planner/soul.md:154-157`; `tools_note.md:62` "Workers write the plan files, not me"); architect self-writes (`agents/architect/rule.md:13`, `:59`); designer design-spec (`agents/designer/workflow.md:58`, `:66`) | 1,123 / 3,070 | `495068d8b` (91 files, +5,342) | **Durable** plan record. Largest single files: `cross-tree-ari-room/component-checklist.md` 0.33 MiB, `boot-restart-semantics/architecture-recommendation.md` 0.31 MiB, `upgrade-journal-tearproof/plan.md` 0.25 MiB. |
| S1b | `planning/<feature>/decisions.md` ×137 | (in S1) | **Writer unassigned** — appears only in the tree diagram `agents/_prompt_system/project-experience.md:13` | — | — | Durable; **prompt gap**. |
| S2 | `planning/<feature>/*.{json,tsv,csv,jsonl}` (feature-dir depth) | 42 / 1.31 | No prompt; measurement data. **Exception: `designer-agent/install-audit.jsonl` is DAEMON-written** — `daemon/services/install_audit.py:53` (`INSTALL_AUDIT_RELATIVE_PATH`), cwd-relative `:102-103`, append `:107`/`:171` | 55 / 80 | — | Mostly **ephemeral** measurement data; `plane-pm-issue-tools/gate-i-keep-set.json` is read by `tests/helpers/plane_catalog_fixture.py:41`. |
| S3 | `planning/<feature>/design/**` (`design-spec.md`, `mockups/*.html`) | 15 / 0.40 | Designer/sketcher (`agents/designer/workflow.md:89`); OpenDesign plugin writes `design/mockups/<page>.html` (`daemon/plugin_subsystem/opendesign/save.py:67-70`); **served** by live_views root `designer-artifact` (`daemon/config.py:5618-5627`, `required_rel_subpath=["design","mockups"]`) | 6 / 16 | — | **Durable** (developer contract; HTTP-served). |
| S4 | `planning/<feature>/{evidence,pixels,screenshots,p3-*,evidence-rederiv-*,fe-t1-build,*-evidence,selftest,mutation-harness,verdicts,observations,phaseC,c2-fe-gate,repair,*-gate}/` | 749 / 19.22 | **No prompt instructs this** (`evidence/` in `agents/` hits only other roots). Landed by the giter at lane clearance (`agents/giter/workflow.md:102`): `cc8d4af2f` (130 files, +10,522), `b93deeb88` (74 files, +16,669) | 137 / 886 | `cc8d4af2f`, `b93deeb88` | **Ephemeral** bulk evidence (largest `pok-write-gate/evidence-rederiv-2026-11-24/fig1-rag-inventory.tsv` 4.31 MiB; `pixels/*.png` 2.9 MiB). |
| S5 | `planning/<feature>/{implementation-plan,research}/` | 37 / 0.62 | — | 30 / 58 | — | Gray (plan-adjacent). |
| S6 | `planning/<feature>/<other deeper>/` (≈39 small subdirs incl `archive/job-as-front-primitive/` 9 files, `benches-m2`, `data`, `tickets`) | 127 / 1.43 | — | 126 / 181 | `0b22a6bf2` (archive) | Mixed; `video-team/data/` are contracts of record (`.gitignore:29-32`). |
| S7 | `context.md` | 1 / 0.02 | **Any agent** — `agents/_prompt_system/knowledge.md:83`; `project-experience.md:22` | 10 (last 10-29) | `66ad9658e` | **Durable** (not read by daemon runtime — verified negative). |
| S8 | `conventions.md` | 1 / 0.00 | Read-instructed (`project-experience.md:23` + 7 agents); **no write instruction** (`:20` blanket) | 2 (last 09-20) | `142f26def` | Durable; writer unassigned. |
| S9 | `working/**` | 20 / 0.44 | **No prompt, zero references** anywhere; first add `98969b3cd` (2026-05-25) | 0 (last 2026-07) | — | **Ephemeral / dead** scratch. |
| S10 | `metrics/tool-categories.json` | 1 / 0.00 | **Generated** — `daemon/checkpoint_metrics.py:420` (`TOOL_CATEGORY_ARTIFACT_RELPATH`), generator mode `ENSEMBLE_REGENERATE_TOOL_CATEGORY_ARTIFACT` (`tests/unit/tools/test_tool_category_artifact.py:19`), drift-pinned; read side repo-root-relative `:433-435` | (15 metrics total) | `b3eec96c9` | **Durable by necessity** (missing ⇒ every category folds into the reserved bucket `:426`). |
| S11 | `metrics/pok-metadata-cap-{baseline,after}.md` | 2 / 0.00 | Test-lane captures via giter (`ff72f5c15`, `7207a6360`); no prompt | — | — | Ephemeral measurement baselines (no reader found — UNVERIFIED). |
| S12 | `handoff/*.md` (1), `ensemble-reviews/*.md` (1) | 2 / 0.02 | No prompt | — | `e662b16fd`, `2649c625c` | Ephemeral snapshots. |
| S13 | `incident-*.md` ×2, `analysis-*.md`, `writing-block.md`, `tasks-job-investigation.md`, `job-system-review.md` | 6 / 0.14 | No prompt; **cited as canonical in daemon source** (`daemon/constants.py:343-345`, `daemon/graph.py:74`, `daemon/job_system/constitution.py:4`, `daemon/manager.py:13512`) | 7 (S8–S13) | `2eb5c8178`, `23c232b8d`, `55e46617a`, `0dbf8d180` | **Durable** post-mortems; writer unassigned. |

### A.3 approver / coder / reviewer / tidier / designer / devops / worker / project-skills

| # | Path shape | Files / MiB | Writer & mechanism | Churn 90d | Typical commit | Class |
|---|---|---:|---|---:|---|---|
| P1 | `approver/<slug>-tracking.md` ×132 | 132 / 1.04 | Approver; `agents/approver/rule.md:13` ("My write scope is `.agents/approver/`"), `:42`, `:43` ("Do NOT delete the tracking file"); `tools_note.md:47`, `:53-54`. meta.json **denies `write_file`/`edit_file`** ⇒ effective write path is **bash** (`tools_note.md:46` names `filesystem` and `bash`) | 64 / 66 | `3d90e4224` | **Durable** (historical record by rule). |
| P2 | `approver/active.md` | 1 / 0.01 | Approver; `rule.md:40-41`; `tools_note.md:53` | 37 / 39 (with P3) | `ac1c89972` | **Durable** single-slot pointer. |
| P3 | `approver/active.md.displaced-<date>-<slug>` ×3 | 3 / 0.01 | **No prompt** (grep `displaced` in `agents/` = 0); doctrine recorded inside `active.md` (pointer-resolution doctrine 2026-11-09) | (in P2) | `ac1c89972`, `df962f7c9`, `3d90e4224` | **Durable** byte-exact history. |
| C1 | `coder/RESULTS/<date>-<slug>.md` ×3 + `2026-11-22-flipprep-mutations/**` (73) + `p4-closure/` (1) | 77 / 1.03 | **No coder prompt** — coder scope is source code (`agents/coder/soul.md:75`, `:124`; `workflow.md:65`); the RESULTS convention exists only in the tester prompt (`agents/tester/rule.md:119`) and `agents/sonic-tester/rule.md:39` | 10 / 82 | `61deed3a8`; `af1c5043e` | **Ephemeral** (mutation-run outputs `.livez-*.json`, `boot-*.txt`). |
| R1 | `reviewer/RESULTS/<date>-<slug>.md` ×17; `reviewer/*.md` ×6 (`memory.md`, `review-plan-v4.md`, …) | 23 / 0.32 | **No prompt**; `agents/reviewer/rule.md:73` names `.agents/reviewer/memories/` — **absent from tree** | 13 / 113 | `b3fa22f78`; `67d9493b2` | Verdicts durable-ish; `memory.md` scratch. |
| R2 | `tidier/notes.md` | 1 / 0.30 | Tidier; `agents/tidier/tools_note.md:64`; `rule.md:22`, `:55`; `workflow.md:218`, `:287` | 73 / 74 | `2399da2e6` | **Durable but growing** (size-split candidate). |
| R3 | `tidier/.scratch_watchover_pass.md` | 1 / 0.00 | No prompt | — | `67b51e178` | **Ephemeral** (accidental commit). |
| R4 | `designer/specs/*.md` | 1 / 0.05 | No prompt; duplicate outside the `design/` contract | 7 (designer total) | `0603300f6` | Ephemeral / misfiled. |
| R5 | `devops/RESULTS/*.md` | 1 / 0.01 | No prompt | 0 | `c3cf909cf` | Ephemeral. |
| R6 | `worker/probes/*.py` | 1 / 0.01 | No prompt | 0 | `1f8f8ed4f` | Ephemeral. |
| R7 | `project-skills/bump-version/{skill.json,skill.md}` | 2 / 0.00 | `4275b6122` (2026-04-20); **no loader reads it** — loader is depth-exact `<root>/.agents/<ns>/skills/<name>/skill.json` (`manifest.py:147-150`) and the validator requires `schema_version` (`:22-26`), which the file lacks | 1 | `4275b6122` | **Dead shape**. |

**Retired shapes:** `.agents/{developer,leader,charter}/memories/**` — 177 files deleted by `3c307e8d4` (2026-10-14, "sweep 188 persona-memory files into legacy"); `tester/PACKS.md.new` (transient, 2026-11-12).

### A.5 Readers of `.agents/` (a redirect changes where a reader must look)

938 raw `.agents/` literal hits in `daemon/ scripts/ tests/ test/ frontend/ .gitignore`; the vast majority are docstring provenance pointers. Load-bearing readers (verified unless marked 🟡):

| Kind | Reader | file:line | Redirect impact |
|---|---|---|---|
| 🔴 Walk guard | hidden-dir allowlist | `daemon/tools/filesystem.py:142`, applied `:1187-1191` | `.ephemeral/` **pruned** from `grep_files`/`glob_files` unless added; pin test `tests/unit/test_filesystem_walk_guardrails.py:163-197` 🟡 |
| 🔴 Census | LCA family-separation classifier | `tests/integration/test_lcancheck_family_separation.py:967` (`.agents/shared/planning/`), `:969` (`.agents/tester/`), `:971` (`"other"`), fail-set `:1087` | unclassified ⇒ **FAIL** |
| 🔴 Prompt gate | operational-path regex | `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273` | prompts naming `.ephemeral/...` paths ⇒ **FAIL** |
| 🔴 Release | stage reads committed tool-usage artifacts | `scripts/upgrade/stage.sh:506`, `:558` (rc=78 refusal `:510-520` 🟡) | must stay committed |
| 🔴 Skills | project-file skill loader (containment refuses anything outside `realpath(root)/.agents`) | `daemon/services/project_skill_source/manifest.py:150`, `:168`, `:216` 🟡 | `.ephemeral/` skills are **rejected**, not missed |
| 🟠 HTTP | live_views `project_scoped` roots over `.agents/shared/planning` | `daemon/config.py:5618-5627`, `:5637-5642`, `:5652-5655`; resolution `daemon/services/live_views.py:1205` 🟡 | planning/mockup/video URLs move; ~90 test fixture sites 🟡 |
| 🟠 Maintenance | `.agents/maintenancer/RESULTS` under the **install root** (a different `.agents/`) | `daemon/repositories/source/maintenance_seed.py:150`, `:334`; pins `tests/unit/test_maintenance_results_root_equivalence.py:44,:93,:218` 🟡 | out of this tree's scope but same literal |
| 🟠 Gitignore | tight-leaf policy | `.gitignore:32` (`!.agents/shared/planning/video-team/data/`), `:95-96` ("Tight leaf only — do NOT broaden to .agents/ (would hide planning artifacts)."), `:68` `test-results/*`, `:105-108` `/.pytest-scratch/` | a live ruling that `.agents/` stays visible; **40 files under `test-results/` are tracked despite `:68`** — the exact trap an `.ephemeral/` rule would repeat |
| 🟡 Opens committed files | ~13 test/pack sites | `tests/unit/test_disk_inflight_detector.py:3679`; `test/packs/sonic_agent_defs_checks.py:305/:545`; `tests/unit/test_maintenance_acceptance_map.py:59,:1687`; `tests/test_chart_image_delivery_audit.py:36,:45,:556`; `tests/test_upgrade_refusal_vocabulary_census.py:74,:180`; `tests/services/test_skill_roster_manifest.py:46,:50`; `tests/unit/services/test_pok_trust_tier_unit.py:94`; `tests/unit/test_husk_b4_residue_and_vocabulary.py:27,:45`; `tests/helpers/plane_catalog_fixture.py:41`; `tests/test_tool_usage_artifacts_payload.sh:195`; `frontend/e2e/workspace-file-tabs.spec.ts:42,:44` 🟡 | each a straight path swap if the file moves; none move if durable files stay |
| 🟡 Read anchors in packs | `tests/packs/dbpool_gate_ladder.sh:61`; `dbpool_collected_fence.sh:45`; `test/packs/engine_boot_slo_gate.sh:50,:95-97`; `skill_injection_budget_unit_test.sh:91`; `memoir_mutation_matrix_test.py:85` 🟡 | read anchors into committed plan files |
| ✅ Not affected | shared-context store | `daemon/services/context_tools.py:36-40` → `{tempdir}/ensemble/context/<key>` | lives outside the repo |
| ✅ Not affected | POK, blueprints, snapshots | DB-backed | — |
| ✅ Not affected | `.prompt-artifacts.sha256` | `agents/.prompt-artifacts.sha256` (the `agents/` tree) | different tree |
| ✅ Not affected | `ab` pack junit outputs | `test/packs/ab/*.sh:10` `SNAPAB_OUT=/tmp/snapab/<wt>` | already ephemeral |

### A.6 Cross-cutting findings

1. **The landing policy is one prompt line** — `agents/giter/workflow.md:102`. 🟢
2. **Prompt-level, not daemon-level, enforcement** — the only daemon write refusal over agent files is the prompt-artifact guard (`daemon/tools/prompt_artifacts.py` `check_write`, called at `filesystem.py:1985`/`:2466`); there is **no write allowlist for `.agents/`** anywhere in the daemon. 🟢
3. **Four code writers into `.agents/`** (see Summary #4); `install_audit.py` is the one that pollutes the *tracked plan tree* and falls back to `<data_dir>` (`:17-24` 🟡) — a redirect must re-point `INSTALL_AUDIT_RELATIVE_PATH` and `scripts/migrations/kms_lite_raw_row_migrate.py:63,:89,:233` 🟡 together.
4. **Deny-list symmetry**: `doc_write.py:57-64`, `comment_edit.py:64-71`, `doc_commit_service.py:99` deny `.agents/` — `.ephemeral/` must be added or doc-maintainer/comment-edit agents gain write access to the ephemeral tree. 🟡
5. **Prompt gaps (durable artifacts with no assigned writer)**: `decisions.md` (137), incident post-mortems, `conventions.md`; **convention gaps (ephemeral shapes with no instruction)**: `tester/EVIDENCE/`, `tester/harness/`, `coder/RESULTS/`, `reviewer/RESULTS/`, planning evidence subdirs.
6. **Pack-layer impact is read-anchor breakage, not output relocation** — no pack writes output into `.agents/`. 🟡
7. Closest precedent for an ephemeral tree: `.pytest-scratch/` (`conftest.py:57-59`, `:88`; swept by `scripts/pytest_scratch.py:75` `DEFAULT_KEEP = 3`, `:196`) — repo-root, dot-prefixed, tight-leaf ignored, bounded retention. 🟢

### A.7 Classification totals (estimate)

| Class | Files (≈) | MiB (≈) | Composition |
|---|---:|---:|---|
| Ephemeral-candidate | 3,775 (52 %) | 113 (63 %) | tester RESULTS run-dirs 2,115 / 61.7; EVIDENCE 554 / 24.3; harness raw ≈ 70 / 3.5 (est.); planning evidence-like 749 / 19.2; planning non-md 42 / 1.3; planning other-deeper 127 / 1.4 (mixed); shared/working 20 / 0.4; coder RESULTS 77 / 1.0; designer/devops/worker 3 / 0.1 |
| Durable | ≈ 3,499 (48 %) | ≈ 66.5 | tester reports 1,071 / 10.6, LESSONS 513 / 1.3, registries 2.3; planning `*.md` 1,663 / 48.9, design 0.4; approver 1.1; reviewer/tidier 0.6 |

Boundaries are debatable (single `.md` reports that embed bulk output; large generated plan docs); treat as estimates.

## B. WRITE-MECHANISM CODE MAP (daemon at `5a4fc688b`)

| Item | Location | Note |
|---|---|---|
| `write_file` | `daemon/tools/filesystem.py:1971` → resolve `:1978` → prompt-artifact guard `:1985` → per-path lock `:1987` (def `:1758`) → `mkdir(parents=True)` `:1991` → atomic write `:1875` (tempfile + `os.replace` + fsync) → read-back verify 🟡 `:1997-2012` | append uses `open(..., "a")` under the same lock 🟡 |
| `edit_file` | `:2420` → resolve `:2458` → guard `:2466` | no parent mkdir |
| **Path resolution / router plug point** | `_resolve_within_workdir(path, workdir, scope_agent_id=None)` `:909`; docstring `:919-927` ("For absolute paths the boundary check is intentionally skipped UNLESS the caller opted into a declared read scope"); **absolute branch `if _is_absolute_path(path)` `:937`**; relative branch → `WorkspaceGuard.resolve` `daemon/services/workspace_guard.py:37` / `_resolve_target` `:91`, absolute `:100` | A rewrite of the resolved `Path` here covers write_file, edit_file, read_file, list_directory, glob_files, grep_files uniformly. `MAX_FILE_SIZE_BYTES` `workspace_guard.py:24` is read-side only (no write-side size check found — UNVERIFIED). |
| Scoped read path | `_resolve_within_scope` `:783` (absolute refused `:823`); `_resolve_search_root` `:979` (absolute branch `:1025`); trusted anchor `daemon/services/instance.py:3582` → `:1538` (`project.main_directory`) | only `skill-keeper` declares `read_scope: project` |
| Read/list tools | `list_directory` `:1334`, `read_file` `:1430`, `glob_files` `:1524`, `grep_files` `:2173` | undeclared agents: relative → agent-supplied `workdir`, absolute as-is |
| bash | `daemon/tools/bash.py:1315`; `create_subprocess_exec` `:1506` / `create_subprocess_shell` `:1516`, `cwd=workdir` verbatim; capture tempfiles `:1428-1440` in system tempdir | **no filesystem write guard** |
| Who can write | 40 agents allow `filesystem`; 26 can `write_file` (architect, blueprinter, charter, coder, designer, devops, doc-writer, explorer, gaia, giter, image-comparator, planner ×2, reviewer ×2, sonic-coder, sonic-tester, tester, tidier ×2, video-* ×4, wanderer, worker); 25 also `edit_file` | 16 are bash-only writers (list in Summary #5); `leader` has neither bash nor filesystem |
| Other project-dir writers | `doc_write.py:269` + `_atomic_write_text :200` (denylist `:57-64`); `comment_edit.py:538`, `:203` (denylist `:64-71`); `agent_mother.py:260` + `routers/agents.py:53` (install `agents/`, not project); `inner_soul` memory archive rename; `proc_tools.py:1122` (tempdir); `service_spawner.py:89-91` (`./data/services`); `image_tools.py:723` (`<data_dir>/tmp_images`); `snapshot_tools.py:468` (DB); `project_skill_source` (read-only) 🟡 | |
| **Credential sweep gate** | `tests/unit/test_credential_literal_scan.py` + pack `test/packs/credential_literal_scan_test.sh`; `PINNED_NET_SHAPES` `:164` (nine shapes incl. scheme-full DSN, scheme-less DSN, keyword-elsewhere DSN, url-query); `classify` `:387`; `password_candidates` `:894`; **`tracked_files` `:545-548` = `git ls-files -z` (TRACKED ONLY, no exclusions, whole tree, binaries skipped); `scan_tree` `:557`**; no CI/pre-commit hook in tree (UNVERIFIED) | Commits: `55af59447` (2026-12-04, ∈ v0.32.21), `f7b7fbf86` (∈ v0.32.22), `cf5697148` (2026-12-05, ∈ v0.32.23). Scope extension for an **untracked** `.ephemeral/`: extend `tracked_files()` enumeration + `scan_tree()` ingest + `password_candidates()` admission (`:894`). A tracked `.ephemeral/` is scanned automatically. |

## C. SIBLING DISK-AUTO-MGMT INTERFACE MAP (`sonic/disk-auto-mgmt` @ `d50e47a22`, read via `git show`)

| Item | Location on branch | Fact |
|---|---|---|
| Class registry | `scripts/maintenance/disk_class_budget.py:117-121` (`@dataclass BudgetEntry`), `:166` `BUDGET_TABLE: List[BudgetEntry]`, `entry_for()` `:267` | Plain list of dataclass rows; fields `class_key, measured_bytes, byte_budget, measured_label, guard, needs, provenance, measured`. **No path/glob/age fields** — roots live only in the policy doc `agents/ari/skills-template/resource-threshold-response.md` v1.3.0. New class = append a row + a policy row. |
| Registered classes (8) | `BUDGET_TABLE` | `journald-vacuum-keep-1GiB`, `orphaned-run-dir-scratch` (budget 0), `shakedown-fleet-tmp` (48h floor), `superseded-release-stage-trees` (G3 "reported, never removed"), `pytest-scratch-residue`, `user-caches`, `tmp-test-clones`, `leak-detection` (UNMEASURED) |
| Budget table | bytes; literals in `BUDGET_TABLE`; **no env/settings knobs** | Single source of truth = `disk_class_budget.py` ("OWNS the enforced numbers", `:11`); drift tripwire `tests/unit/test_disk_class_budget.py::test_drift_tripwire` (class-key set + budgets + measured sizes vs policy doc v1.3.0) |
| Velocity trigger | `scripts/maintenance/disk_velocity.py:171-189` | `VELOCITY_WINDOW_S=21600`, `VELOCITY_MIN_SAMPLES=4`, `VELOCITY_MIN_SUSTAINED_INTERVALS=2`, `VELOCITY_SAMPLING_CADENCE_S=3600`, `VELOCITY_REFERENCE_PEAK_GIB_PER_H=13.9`, `VELOCITY_TRIGGER_HEADROOM_FACTOR=0.5`, `VELOCITY_TRIGGER_RATE_GIB_PER_H=6.95`, `VELOCITY_TRIGGER_BYTES=7462505676`, `VELOCITY_TRIGGER_HORIZON_S=21600`; `evaluate_velocity` `:797` 🟡 fires on any of rate_floor / projection_horizon / event_bytes_floor; contract version `"disk-velocity/v1"` `:161` |
| Event triggers | `KNOWN_EVENT_KINDS` `:210`, `VELOCITY_EVENT_DEFAULTS` `:223`; events file `$XDG_STATE_HOME/ensemble/disk-events.json` 🟡 | kinds `stage-tree-cut`, `run-residue`, `test-leak`, `stage-tree-superseded`; **no per-class callback registry** — classes subscribe implicitly by emitting events; unknown kinds excluded |
| Liveness / live-lane protection | `scripts/maintenance/disk_reclaim_eligibility.py`: `LivenessDecision.alive` `:330`, `RegistrationResolution.registered` `:353`, `OwnershipDecision.owned_by_live_lane` `:402`, `census_read_is_complete` `:1088`, `lane_ownerships_from_kv_rows` `:1099`, `decide_reclaim_eligibility` `:1292` | three signals: `git worktree list --porcelain` registration, KV census `wt.active.*`/`wt.claim.*` rows, process/mtime recency; any UNKNOWN ⇒ refusal. **This is the predicate a `.ephemeral/` janitor must reuse.** |
| Janitor entry points | only `scripts/maintenance/retire_stage_trees.sh:189` (`git worktree remove <path>`); default dry-run, removal needs `--apply` **and** `--ceremony-closed` (`:17-27`, `:44-45`, `:182`) | `disk_sweep_fence.sh` classifies only; `disk_reclaim_eligibility.py` decides only. **No generic file-deleting janitor exists** on the branch. |
| Plan docs | `.agents/shared/planning/disk-safety/{plan-overview,decisions,residuals}.md`, `disk-cleanup-fence/*`, `sonic-team/disk-auto-mgmt/owning-lane-handoff.md`, `maintenance-system/disk-lane-baseline-2026-11-18.md` | no named "class-declaration contract" section — the contract lives in code + tripwire (🔴 worker: UNVERIFIED as a doc section) |
| Module layout | new: `disk_class_budget.py`, `disk_inflight_detector.py`, `disk_reclaim_eligibility.py`, `disk_velocity.py`, `promote_outcome.py`, `retire_stage_trees.sh`, `run_disk_inflight_detector.sh` + 12 test files + `docs/runbooks/disk-stage-tree-retire.md` | strict census obligation: a new file under `scripts/maintenance/` must be declared in `executor_family_paths()` (`scripts/upgrade/executor_family.sh:99-122`) + re-pin (POK `executor-family-03`) |

## D. Decision points (answered within my mandate; not blockers)

1. **Is `.ephemeral/` committed?** By the Emperor's definition it is not. Consequences that follow from evidence above: (a) the credential gate cannot see it (tracked-only, §B) — the "sensitive info not in git" goal is met, but the "sensitive info caught" goal is not, unless the gate is extended or a pre-write secret refusal is added; (b) a new tight-leaf `.gitignore` rule is required (`.gitignore:95` forbids broadening over `.agents/`); (c) the ~13 committed-doc readers do **not** move — only evidence readers do.
2. **Retain or replace `.agents/`?** The commission says *split*, so `.agents/` is retained ⇒ every allowlist gains an arm rather than swapping: `filesystem.py:142`, `lcancheck :967/:969/:1110`, `test_prompt_section_reference_integrity.py:255-269`, `tests/unit/test_no_env_flag_remnants.py:73-75` 🟡.
3. **Enforcement mode**: a `filesystem.py:909/:937` router covers 26 agents; the 16 bash-only writers (incl. `developer`, `ari`, `approver`) are reachable only by (i) prompt edits + the `giter/workflow.md:102` G2 line, or (ii) a new bash-side guard (no existing surface to reuse — none found).
4. **Verdict vs bulk inside one file**: T1 reports embed bulk output; a path router cannot split a file — a prompt rule is needed ("bulk output → `.ephemeral/tester/RESULTS/<run>/`, report links to it").
5. **Served surface**: live_views roots (`config.py:5618-5655`) should stay pinned to the committed tree; evidence moved to `.ephemeral/` would be unserved unless a new root is added — planner's call.

## E. Unverified items

- Whether any write-side size cap exists (none found; `MAX_FILE_SIZE_BYTES` appears read-side only).
- Whether an external CI/pre-commit invokes the credential scan pack (no `.github` in the worktree).
- `design.md`-level writer for `decisions.md`, `conventions.md`, incident post-mortems: absence of a prompt instruction is absence-of-evidence over `agents/`, `daemon/`, `scripts/`, `tests/` at the pinned commit.
- Line numbers marked 🟡 are worker-cited and not re-read by me (all 🔴 and unmarked citations were re-read at the pinned commit).
- `tester/harness/raw/` byte split (≈ 3.5 MiB) is an estimate; the ephemeral/durable totals in A.7 are estimates.
- Baseline rule for "evidence/ 1,329 / 57.36" and ".log 698 / 22.74" could not be reproduced.

## F. Measurement commands (all read-only; `C=5a4fc688b54dd9adebd01a70de97093083e27fbe`, `WT=/home/nea/ensemble-src-wt-ephemeral-split`)

```
git -C $WT rev-parse HEAD; date -u +%Y-%m-%dT%H:%M:%SZ
git -C $WT ls-tree -r --name-only $C -- .agents | wc -l
git -C $WT ls-tree -r -l $C -- .agents | awk -F'\t' '{split($1,m," "); s+=m[4]} END{printf "%d %.2f MiB\n", s, s/1048576}'   # also without -- .agents for the whole tree
git -C $WT ls-tree -r -l $C -- .agents | awk -F'\t' '{...split($2,a,"/"); key=a[2] (and a[2]"/"a[3], a[4]); count+=1; bytes+=m[4]}'   # per-dir, per-shape, extension census
# shape normalizers: replace first run-dir segment with <run>, basename with <file>.<ext>; planning split: n==5 (feature-dir) vs n>5 with dirs a[5..n-1]
git -C /home/nea/ensemble-src ls-tree -r --name-only HEAD -- .agents | wc -l    # = 5756 → baseline provenance (bf4bfde6e)
git -C $WT rev-list --count bf4bfde6e..$C; git -C $WT diff --name-status bf4bfde6e $C -- .agents | awk '{A/D/M counts}'
git -C $WT log --since='2026-09-06' --format='C %H %ci' --name-only $C -- .agents | awk '<per-commit shape set → commits, touches, first/last date>'
git -C $WT log --format='C %H %ci' --name-only $C -- .agents | awk '<same, all-time>'
git -C $WT log --diff-filter=A --format='%h %ci %s' $C -- <path> | tail -3 ; git -C $WT show --stat --format='%h %ci %s' <sha> | tail -2
git -C $WT grep -n -E '<pattern>' $C -- agents/tester/rule.md agents/tester/workflow.md agents/tester/soul.md
git -C $WT grep -n -E 'def write_file|def edit_file|def _resolve_within_workdir|_is_absolute_path\(path\)|WALK_ALLOWED_HIDDEN_DIRS|mkdir\(parents=True' $C -- daemon/tools/filesystem.py
git -C $WT show $C:agents/*/meta.json | python3 -c '<JSON parse of tools.allow / tools.deny>'   # grant matrix
git -C $WT grep -n -E 'INSTALL_AUDIT_RELATIVE_PATH|RESULTS_RELATIVE_DIR|TOOL_CATEGORY_ARTIFACT_RELPATH|DIGEST_RELATIVE_DIR|SNAPAB_OUT=' $C -- daemon/ scripts/ test/
git -C $WT log --format='%h %ci %s' -4 $C -- tests/unit/test_credential_literal_scan.py ; git -C $WT tag --contains <sha> | sort -V | head -2
git -C $WT log -1 --format='%H %ci %s' sonic/disk-auto-mgmt ; git -C $WT show d50e47a22:scripts/maintenance/{disk_class_budget,disk_velocity,disk_reclaim_eligibility}.py | sed -n '<ranges>'
git -C $WT grep -n -E 'startswith\("\.agents|OPERATIONAL_AGENTS_PATHS_RE|WALK_ALLOWED_HIDDEN_DIRS' $C -- tests/ daemon/
git -C $WT ls-tree -r --name-only $C -- test-results | wc -l
```

Workers: five (`inv-daemon-write-map`, `inv-diskmgmt-interface`, `inv-tester-writers`, `inv-shared-approver-writers`, `inv-agents-readers-gates`) — all completed; `list_instances` confirms none of my subtree is running. The A-3 worker wrote three classification scratch files under `/tmp` (outside every repo).
<<<END WANDERER REPORT>>>

---

## Architect erratum + fold addendum (2026-12-05) — planner-added; the verbatim report above is byte-intact

### ERRATUM (architect, [AV]) — the "16 bash-only writers" is corrected

The wanderer report's §0.5 states "**16 agents** — including `developer`, `developer[v2]`, `ari`, `approrover`×2, `project-manager`, `sonic-developer`, `sonic-leader`, `sonic-reviewer`, `sweeper`, `aegis`, `canary`, `cracker`, `hacker`, `maintenancer`, `skill-keeper` — have `write_file`/`edit_file` denied in meta.json and reach disk through **bash**". The architect re-parsed every `agents/<name>/meta.json` allow/deny list and ruled (architecture-recommendation.md §0 F2):

- **13 bash-only writers** (bash IS in their allow-list): aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper.
- **3 agents with NO write path at all** (bash denied too): maintenancer, project-manager, skill-keeper.

The verbatim text above is PRESERVED as evidence — the correction lives here, in the planner's own sections, and in the plan (Phase 1 T1.4, Phase 2 T2.5) and test strategy (roster legs).

### Architect confirmation of the folded class list

The architect CONFIRMED the leader's folded **Manifest class list v1** (the "Manifest class list v1 (canonical, to be pinned in the daemon default layer + this repo's override)" table in this file) as the canonical content for **BOTH** manifest layers — the daemon-shipped default (`daemon/services/ephemeral_default_manifest.py` `DEFAULT_MANIFEST_YAML`) and the per-project override (`.agents/shared/ephemeral-manifest.yaml`). Consequently: the dated verdict `.md` (T1 — `tester/RESULTS/<YYYY-MM-DD>-<slug>.md`, 1,071 files / 10.56 MiB) are **DURABLE**, while `tester/RESULTS/<dated-run-dir>/**` (T7 — 730 files / 16.49 MiB) is **EPHEMERAL**; `RESULTS/` splits BY SHAPE.

The six gray rows that previously carried a live classification marker now ship **durable-by-default with `pending: true`** (leader ruling L4) and are listed in the **"first manifest review candidates"** table in design.md §1.7 — no marker remains in the manifest or in this file.

### F1 — the sibling lane MERGED and RELEASED as v0.32.26; it RESERVED our class key

`sonic/disk-auto-mgmt` is no longer a local ref: `d50e47a22` is an **ancestor of `origin/latest`**; the work shipped as **v0.32.26** (`49411714d`, 13:12Z) with a handoff commit after it (`772d1e8cb`, 13:21Z). Consequences (architecture-recommendation.md §0 F1):

- `BUDGET_TABLE` already carries a **RESERVED** row `class_key="ephemeral-dir"` — `disk_class_budget.py:386-399 @ 6e27995e` (the architect's anchor `:333-344` was at `772d1e8cb`; the row also carries `executability=NOT_EXECUTABLE` `:394`, a field the architect's diff text predates) — `measured_bytes=None`, `byte_budget=0`, `measured_label="UNMEASURED"`. The class key is **RESERVED, not invented twice**.
- **Every sibling anchor in this doc set is RE-ANCHORED at our HEAD `6e27995e`** — the giter's fast-forward **LANDED** (our HEAD is now `6e27995e2b16e7aa64d0a1132b670d1554301b71` = `origin/latest` at rebase time; base `5a4fc688b` design baseline; 66 commits ahead; contains the architect's `772d1e8cb`), the sibling's modules are now **IN our tree** (`scripts/maintenance/disk_class_budget.py` is PRESENT at `6e27995e`), and the re-anchor marker is **CLEARED**. The canonical map is **decisions.md §2K**; the compact record is `test-strategy.md §0.4`.
- The release slot — **SLOT HAZARD: `v0.32.26` AND `v0.32.27` are BOTH TAKEN** (the sibling's release + its re-dispatch #1; the `v0.32.27` tag EXISTS locally at `6e27995e` and the tree tip is titled "HANDOFF — re-dispatch #1 (v0.32.27)"). Ours resolves **at push time** via `git ls-remote --tags origin` — **never assume either number**. We are **merge-SECOND** (the sibling merged FIRST).
- `retire_stage_trees.sh` `--ceremony-closed` is a **legacy no-op** (`6e27995e`: the note at `:72-73`, the flag accepted-and-dropped at `:113`; the removal is `git worktree remove` printed at `:581`) — the leader's "apply needs an explicit flag AND the ceremony-closed condition" premise is stale against the merged truth.

### Re-anchor record (HEAD `6e27995e`, 2026-12-05) — planner-added section

The giter's fast-forward **LANDED**: our HEAD is now `6e27995e2b16e7aa64d0a1132b670d1554301b71` — **base `5a4fc688b54dd9adebd01a70de97093083e27fbe` (design baseline), fast-forwarded to `6e27995e`** (= `origin/latest` at rebase time; contains the architect's `772d1e8cb`; 66 commits ahead; tip = "docs(sonic): HANDOFF — re-dispatch #1 (v0.32.27)"). The sibling's modules are now **IN our tree** and their anchors moved again after the architect's read. **Every sibling anchor in this file's planner-added sections is re-verified read-only at `6e27995e`** and the re-anchor marker is CLEARED.

| Construct | architect @`772d1e8cb` | **ours @`6e27995e`** |
|---|---|---|
| `disk_class_budget.py` — `EXPECTED_POLICY_VERSION` / `DEFAULT_POLICY_PATH` / `NO_OWNERSHIP_CLASSES` / `resolve_ownership` | :111 / :114 / :152 / :155-166 | **:123 / :126 / :164 / :167** |
| `disk_class_budget.py` — `class BudgetEntry` (+ new `executability` field :233) / `BUDGET_TABLE` / reserved `ephemeral-dir` row | :178 / :238 / :333-344 | **:222 / :285 / :386-399** (`class_key` :387, `executability` :394) |
| `disk_class_budget.py` — `LANE_OWNED_CLASSES` / `CLASS_KEYS` / `BUDGET_TABLE_BY_KEY` / `entry_for` / `evaluate_class` / `select_for_action` | :371-373 / :374 / :376 / :380 / :425 / :462 | **:428 / :431 / :433 / :437 / :482 / :519** |
| `disk_reclaim_eligibility.py` — registration/liveness/ownership/unpushed/verdict vocabulary + `DEFAULT_STALE_AFTER_S` | :194-210 / :212-214 / :238-241 / :271 / :297 / :300-302 / :308 | **:248-264 / :266-268 / :292-295 / :325 / :351 / :384-386 / :392** |
| `disk_reclaim_eligibility.py` — `resolve_registration` / `evaluate_liveness` / `evaluate_lane_ownership` / `census_read_is_complete` / `lane_ownerships_from_kv_rows` / `evaluate_unpushed_commits` / `compute_ceiling_budget` / `select_by_bytes` | :727 / :983 / :1091 / :1244 / :1255 / :1297 / :1347 / :1381 | **:866 / :1122 / :1230 / :1383 / :1394 / :1436 / :1552 / :1586** |
| `disk_reclaim_eligibility.py` — `decide_reclaim_eligibility` / `protected: bool` / protected-blocker / `unpushed:<n>_commits` / `max_descendant_mtime` | :1448 / :1456 / :1486-1487 / :1516-1517 / :1814 | **:1653 / :1662 / :1700 / :1731 / :2040** |
| `disk_velocity.py` / `disk_inflight_detector.py` | :161/:171/:173/:189/:210/:223/:542-564/:567/:797 · :535/:589/:612 | **UNCHANGED** (`DiskEvent.as_dict()` :557, `parse_event` :567, `parse_events` :610) · **UNCHANGED** |
| `retire_stage_trees.sh` — ceremony / held / removal / legacy | :17 / :45 / :189 / :36-38 | **:17 / :45 / :581 / :72-73 (flag dropped :113)** |
| policy doc — PROTECTED PATHS / Guard / exceptions / commission substring / **our class** / table row | :100 / :165 / :169 / :149 / **Class 10** :202-206 / :301 | **:100 / :157 / :161 / :201 / Class 8 :198 / :311** — the sibling RENUMBERED our class (Class 9 = /tmp clones, Class 10 = leak detection) |
| tests — drift tripwire / revision-guard pins / `NEW_MEMBERS`+`NON_EXEC_NEW` | :281-323 / :152-183 / :34-41 + :43-47 | **:372 (+ NEW `test_drift_tripwire_executability` :430) / :48 / :33 + :41** |
| `executor_family.sh` heredoc | :99-122 | **:99-126** |
| `upgrade_journal.py` / `lib.sh` / `daemon/tools/upgrade_tools.py` | :5276 / :105 / :4932 | **SAME lines** — the scripts-pin VALUE moved to `239dce4ff66d55ad8290224174f31633866664ae` (rev == floor) |

**The verbatim wanderer block (lines 7–230, ending `<<<END WANDERER REPORT>>>`) is BYTE-INTACT and was NOT touched** — it describes the census as measured at the design baseline `5a4fc688b`; the table above re-anchors the PLANNER-ADDED sections only.

### Measurement + timestamps — UNCHANGED

Every measurement in this file stays as measured: the leader's first-brief numbers (5,756 / 143.60 MiB; 15,921 / 318.54 MiB; RESULTS 2,591 / 58.29) reproduce at main-checkout HEAD `bf4bfde6e` (2026-11-14) and NOT at `5a4fc688b` (2026-12-05) — the tip numbers are 18,110 files / 370.24 MiB (whole tree), `.agents/` 7,274 / 179.60 MiB (48.5 % of tracked bytes), ephemeral-candidate ≈3,775 files / ≈113 MiB (52 % of `.agents/` files, 63 % of its bytes). Both readings are presented WITH their timestamps; the gap is the finding and is NOT averaged; the `evidence/ 1,329 / 57.36` row is not reproducible under three rules and the `.log 698 / 22.74` rule is unknown.

---

## Reconciled manifest classification (leader fold, 2026-12-05)

One row per path shape from the wanderer report (T1–T14, S1–S13, P1–P3, C1, R1–R7, plus retired shapes noted in A.3). Columns: Shape ID | Path pattern (manifest pattern, relative to `.agents/`) | CLASS (durable | ephemeral | unknown→durable) | One-line rationale (cite the report's own evidence: files/MiB, writer, churn) | Marker.

Unmatched paths → DURABLE (R2' fail-safe: an unknown artifact stays committed rather than vanishing).

| Shape ID | Path pattern (relative to `.agents/`) | CLASS | One-line rationale | Marker |
|---|---|---|---|---|
| T1 | `tester/RESULTS/<YYYY-MM-DD>-<slug>.md`, `tester/RESULTS/sonic-<slug>-results.md` | durable | Gate verdicts; 1,071 files / 10.56 MiB; instructed (`rule.md:119/:121/:83`, `workflow.md:724/:331/:673`); churn 488 commits / 1,133 touches | — |
| T2 | `tester/RESULTS/*.{py,txt,png,json,sh}` | ephemeral | Raw command output; 15 / 0.32 MiB; ad hoc; no code writer | — |
| T3 | `tester/RESULTS/raw/**` | ephemeral | Bulk stdout dumps; 627 / 29.99 MiB; largest single 368 KB; committed at lane clearance (`648d9bd87`) | — |
| T4 | `tester/RESULTS/assets/**` | ephemeral | Screenshots/png incl. Chromium profile; 684 / 12.83 MiB (`24924ce08`) | — |
| T5 | `tester/RESULTS/evidence/**` | ephemeral | 74 / 2.40 MiB; ad hoc | — |
| T7 | `tester/RESULTS/<dated-run-dir>/**` | ephemeral | Receipts/logs/json/png + harness scripts; ≈15 dirs, 730 / 16.49 MiB (`001aa21e3`) | — |
| T8 | `tester/EVIDENCE/**` | ephemeral | 554 / 24.26 MiB incl. 7 junit `.xml`; no tester-prompt instruction; introduced by durability commission | — |
| T9 | `tester/LESSONS/*.md` | durable | Knowledge; 513 / 1.30 MiB; `rule.md:93`, `workflow.md:332/:380/:388/:562` | — |
| T10 | `tester/PACKS.md` | durable | Registry; 1 / 1.99 MiB; readers `test/packs/sonic_agent_defs_checks.py`, `tests/unit/test_disk_inflight_detector.py:3679` | — |
| T11-harness-py | `tester/harness/**/*.py` | durable | Test code; durable-ish (part of mixed T11) | size-split follow-up |
| T11-raw | `tester/harness/**/{raw,out}/**`, `tester/harness/**/*.out` | ephemeral | Raw json/out/evidence ≈ 3.5 MiB (estimate) | — |
| T12 | `tester/skills/<name>/{<name>.md,skill.json,*.sh}` | durable | Runtime-read by project-skill loader (`manifest.py:147-168`); 11 / 0.06 MiB | — |
| T13a | `tester/QUARANTINE.md` | durable | Governance state; 1 / 0.20 MiB | — |
| T13b | `tester/MOCK_TESTS.md` | durable | Spec; 1 / 0.07 MiB | — |
| T13c | `tester/README.md` | durable | 1 / 0.00 MiB | — |
| T13d | `tester/rules/**` | durable | User-owned spec; 1 / 0.01 MiB (read-only doctrine not holding) | — |
| T14 | `tester/mutation/systemctl_guard_m6_mutation.py` | durable | Test code; 1 / 0.02 MiB | — |
| T1-size | `tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (bulk-embedded) | durable | Receipt class durable but individual reports embed bulk output; size-based demotion is a NAMED FOLLOW-UP, not v1 | first manifest review candidate (architect owns) |
| S1 | `shared/planning/<feature>/*.md` | durable | Plan record; 1,663 / 48.90 MiB; planner-dispatched workers + architect + designer | — |
| S1b | `shared/planning/<feature>/decisions.md` | durable | 137 files; writer unassigned (prompt gap) | — |
| S2 | `shared/planning/<feature>/*.{json,tsv,csv,jsonl}` | durable | Rule: R2 regenerability test (recorded generator + input refs + subject gone) UNLESS a committed test/pack reads it (`tests/helpers/plane_catalog_fixture.py:41`) ⇒ durable; 42 / 1.31 MiB. Owner: leader + architect | first manifest review candidate (ships durable + `pending: true`) |
| S3 | `shared/planning/<feature>/design/**` | durable | Developer contract; HTTP-served (`config.py:5618-5627`); 15 / 0.40 MiB | — |
| S4 | `shared/planning/<feature>/{evidence,pixels,screenshots,p3-*,evidence-rederiv-*,fe-t1-build,*-evidence,selftest,mutation-harness,verdicts,observations,phaseC,c2-fe-gate,repair,*-gate}/**` | durable (M4 correction) | SERVED — the `planning` root (`daemon/config.py:5594-5661`; `live_views.py:64-66/:1099-1100/:1141/:1205-1208`) has NO `required_rel_subpath` and no extension restriction, so the ENTIRE `.agents/shared/planning/` tree is served via `/views/planning/<shortname>/<rel>`. With no `.ephemeral` fallback root in v1, nothing under the served root may be redirected ⇒ the whole planning subtree is DURABLE in v1. Accepted cost: 749 files / 19.22 MiB (planning evidence-like subdirs, inventory §A.2 S4) + 1,663 files / 48.90 MiB (plan record `*.md`, §A.2 S1) stay committed. Of the pixels alone, ~2.9 MiB (the leader's original estimate covered only these); the served root is the whole planning tree. | served surface — NO redirect |
| S4-pixels | `shared/planning/<feature>/pixels/**` | durable (subset) | SERVED by `/views/planning` ⇒ redirect would 404. Subset of the durable `shared/planning/**` class (no double counting). | served surface — subset |
| S4-screenshots | `shared/planning/<feature>/screenshots/**` | durable (subset) | SERVED by `/views/planning` ⇒ redirect would 404. Subset of the durable `shared/planning/**` class. | served surface — subset |
| S5 | `shared/planning/<feature>/{implementation-plan,research}/**` | durable | SERVED — under the served planning root ⇒ durable in v1. (Previously pending; the deciding rule no longer gates redirection because the served root is never redirected.) | served surface — NO redirect |
| S6 | `shared/planning/<feature>/<other deeper>/**` | durable | SERVED — under the served planning root ⇒ durable in v1. (Previously pending.) | served surface — NO redirect |
| S7 | `shared/context.md` | durable | 1 / 0.02 MiB; any agent writes; not read by daemon runtime (verified negative) | — |
| S8 | `shared/conventions.md` | durable | 1 / 0.00 MiB; read-instructed; writer unassigned | — |
| S9 | `shared/working/**` | ephemeral | Scratch/dead; 20 / 0.44 MiB; no prompt, zero references; last touch 2026-07 | — |
| S10 | `shared/metrics/tool-categories.json` | durable | Generated; durable by necessity (missing ⇒ every category folds into reserved bucket `:426`); 1 / 0.00 MiB | — |
| S11 | `shared/metrics/pok-metadata-cap-{baseline,after}.md` | durable | Rule: has a committed reader ⇒ durable else ephemeral (reader not found — UNVERIFIED); 2 / 0.00 MiB. Owner: wanderer + architect | first manifest review candidate (ships durable + `pending: true`) |
| S12 | `shared/handoff/*.md`, `shared/ensemble-reviews/*.md` | ephemeral | Snapshots; 2 / 0.02 MiB; no prompt | — |
| S13 | `shared/incident-*.md`, `shared/analysis-*.md`, `shared/writing-block.md`, `shared/tasks-job-investigation.md`, `shared/job-system-review.md` | durable | Cited as canonical in daemon source (`constants.py:343-345`, `graph.py:74`, `job_system/constitution.py:4`, `manager.py:13512`); 6 / 0.14 MiB | — |
| P1 | `approver/<slug>-tracking.md` | durable | Historical record by rule; 132 / 1.04 MiB; `rule.md:13/:42/:43`, `tools_note.md:47/:53-54` | — |
| P2 | `approver/active.md` | durable | Single-slot pointer; 1 / 0.01 MiB | — |
| P3 | `approver/active.md.displaced-<date>-<slug>` | durable | Byte-exact history; 3 / 0.01 MiB | — |
| C1 | `coder/RESULTS/**` | ephemeral | Mutation-run outputs (`.livez-*.json`, `boot-*.txt`); 77 / 1.03 MiB; no coder prompt | — |
| R1-dated | `reviewer/RESULTS/<YYYY-MM-DD>-<slug>.md` | durable | Verdicts durable-ish; 17 / part of 23 / 0.32 MiB | — |
| R1-memory | `reviewer/memory.md` | ephemeral | Scratch; part of 23 / 0.32 MiB; `rule.md:73` names `memories/` (absent) | — |
| R2 | `tidier/notes.md` | durable | Durable but growing (size-split candidate); 1 / 0.30 MiB; 73 commits / 74 touches | size-split follow-up |
| R3 | `tidier/.scratch_watchover_pass.md` | ephemeral | Accidental commit; 1 / 0.00 MiB | — |
| R4 | `designer/specs/*.md` | durable | Rule: is it a design contract of record (served `design/` contract)? ⇒ durable else ephemeral (report calls it misfiled); 1 / 0.05 MiB. Owner: designer + architect | first manifest review candidate (ships durable + `pending: true`) |
| R5 | `devops/RESULTS/*.md` | ephemeral | 1 / 0.01 MiB; no prompt | — |
| R6 | `worker/probes/*.py` | ephemeral | 1 / 0.01 MiB; no prompt | — |
| R7 | `project-skills/bump-version/{skill.json,skill.md}` | durable | Dead shape (no loader reads it — missing `schema_version`); 2 / 0.00 MiB | dead shape |
| retired | `.agents/{developer,leader,charter}/memories/**` | retired | 177 files deleted by `3c307e8d4` (2026-10-14); not present | — |
| retired | `tester/PACKS.md.new` | retired | Transient, 2026-11-12 | — |
| generic | `**/*.log`, `**/*.junit.xml`, `**/coverage*` | ephemeral | Report's shape rows: `.log` 384/444 files 19.56/20.07 MiB; junit 7 / 0.83 MiB; coverage 19 / 0.06 MiB | — |

## Manifest class list v1 (canonical, to be pinned in the daemon default layer + this repo's override)

Machine-readable pattern→class table (one pattern per row), shared vocabulary between the daemon-shipped DEFAULT layer and the per-project override `.agents/shared/ephemeral-manifest.yaml` (R2'). Unmatched paths → durable (fail-safe). **CONFIRMED by the architect (2026-12-05) as the canonical content for BOTH layers.** M4 CORRECTION (Review cycle 1, fold 2): the served set is the ENTIRE `.agents/shared/planning/` tree (the `planning` root has no `required_rel_subpath` and no extension restriction — `daemon/config.py:5594-5661`, `live_views.py:64-66/:1099-1100/:1141/:1205-1208`), so the whole planning subtree is DURABLE in v1; the named sub-classes below are SUBSETS (no double counting). The four rows that were gray now ship `durable` with `pending: true` and are listed in design.md §1.7's "first manifest review candidates" table — no marker remains.

**Class-list drift tripwire:** this canonical list is pinned doc↔manifest by the planned `tests/unit/test_ephemeral_default_manifest_doc_parity.py` (design.md §1.8 / :152): id sets equal, (id → durability) maps equal, doc version == `DEFAULT_MANIFEST_VERSION`; a seeded doc row the manifest lacks ⇒ RED. The list here and design.md §1.5/§1.7 must never drift.

| Pattern (relative to `.agents/`) | Class |
|---|---|
| `tester/RESULTS/<YYYY-MM-DD>-*.md` | durable |
| `tester/RESULTS/sonic-*-results.md` | durable |
| `tester/RESULTS/*.{py,txt,png,json,sh}` | ephemeral |
| `tester/RESULTS/raw/**` | ephemeral |
| `tester/RESULTS/assets/**` | ephemeral |
| `tester/RESULTS/evidence/**` | ephemeral |
| `tester/RESULTS/[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-*/**` | ephemeral |
| `tester/EVIDENCE/**` | ephemeral |
| `tester/LESSONS/*.md` | durable |
| `tester/PACKS.md` | durable |
| `tester/harness/**/*.py` | durable |
| `tester/harness/**/{raw,out}/**` | ephemeral |
| `tester/harness/**/*.out` | ephemeral |
| `tester/skills/**` | durable |
| `tester/QUARANTINE.md` | durable |
| `tester/MOCK_TESTS.md` | durable |
| `tester/README.md` | durable |
| `tester/rules/**` | durable |
| `tester/mutation/**` | durable |
| `shared/planning/**` | durable (M4 — the WHOLE served subtree; the `planning` root has NO `required_rel_subpath` and no extension restriction, so nothing under the served root may be redirected in v1) |
| `shared/planning/*/*.md` | durable (subset of `shared/planning/**`) |
| `shared/planning/*/decisions.md` | durable (subset) |
| `shared/planning/*/design/**` | durable (subset; `/views/designer-artifact` serves `design/mockups`) |
| `shared/planning/*/design/mockups/**` | durable (subset; served by `/views/designer-artifact`) |
| `shared/planning/*/pixels/**` | durable (subset; served by `/views/planning`) |
| `shared/planning/*/screenshots/**` | durable (subset; served by `/views/planning`) |
| `shared/planning/*/video/**` | durable (subset; served by `/views/video-artifact`) |
| `shared/planning/*/{evidence,p3-*,evidence-rederiv-*,fe-t1-build,*-evidence,selftest,mutation-harness,verdicts,observations,phaseC,c2-fe-gate,repair,*-gate}/**` | durable (M4 — served root; was ephemeral; stays committed) |
| `shared/planning/*/*.{json,tsv,csv,jsonl}` | durable (pending: true — first manifest review candidate; served root) |
| `shared/planning/*/{implementation-plan,research}/**` | durable (pending: true — first manifest review candidate; served root) |
| `shared/planning/*/*` (other deeper) | durable (pending: true — first manifest review candidate; served root) |
| `shared/context.md` | durable |
| `shared/conventions.md` | durable |
| `shared/working/**` | ephemeral |
| `shared/metrics/tool-categories.json` | durable |
| `shared/metrics/pok-metadata-cap-*.md` | durable (pending: true — first manifest review candidate) |
| `shared/handoff/**` | ephemeral |
| `shared/ensemble-reviews/**` | ephemeral |
| `shared/incident-*.md` | durable |
| `shared/analysis-*.md` | durable |
| `shared/writing-block.md` | durable |
| `shared/tasks-job-investigation.md` | durable |
| `shared/job-system-review.md` | durable |
| `approver/**` | durable |
| `coder/RESULTS/**` | ephemeral |
| `reviewer/RESULTS/<YYYY-MM-DD>-*.md` | durable |
| `reviewer/memory.md` | ephemeral |
| `tidier/notes.md` | durable |
| `tidier/.scratch_*` | ephemeral |
| `designer/specs/**` | durable (pending: true — first manifest review candidate) |
| `devops/RESULTS/**` | ephemeral |
| `worker/probes/**` | ephemeral |
| `project-skills/**` | durable |
| `**/*.log` | ephemeral |
| `**/*.junit.xml` | ephemeral |
| `**/coverage*` | ephemeral |
| *(unmatched)* | durable (fail-safe) |

## Fold deltas vs the leader's first brief

| Brief claim (older reading) | TIP reading (`5a4fc688b`) | Note |
|---|---|---|
| Tracked tree 15,921 files / 318.54 MiB | 18,110 files / 370.24 MiB | Brief reproduces at main-checkout HEAD `bf4bfde6e` (2026-11-14), NOT at `5a4fc688b` |
| `.agents/` 5,756 files / 143.60 MiB (45 % of tracked bytes) | 7,274 files / 179.60 MiB (48.5 % of tracked bytes) | +1,518 files / ≈36.0 MiB, zero deletions, 2,224 commits |
| `RESULTS/` 2,591 / 58.29 MiB | 3,296 / 73.87 MiB (substring) | Reproduces at `bf4bfde6e` |
| `evidence/` 1,329 / 57.36 MiB | NOT reproducible under three rules (substring 1,183/39.24; exact segment 664/11.25; segment-contains 1,105–1,131) | The gap is the finding — do not average |
| `.log` 698 / 22.74 MiB | 384/444 files 19.56/20.07 MiB | Rule unknown — do not average |
| junit 7 / 0.83 MiB | 7 / 0.83 MiB (identical) | All under `tester/EVIDENCE/2026-10-19-job-scoped-answer-gate/p*/` |
| coverage 17 / 0.04 MiB | 19 / 0.06 MiB | — |
| scratch 11 / 0.07 MiB | 13 / 0.07 MiB | — |
| tester 3,385 / 89.59 MiB | 4,364 / 104.23 MiB | — |
| shared 2,219 / 52.59 MiB | 2,667 / 72.57 MiB | — |
| approver 123 / 0.84 MiB | 136 / 1.06 MiB | — |
| tidier/reviewer/designer/coder/worker/devops/project-skills 29 / 0.37 MiB | 2+1+1+1+2 / 0.30+0.05+0.01+0.01+0.00 MiB | — |
| Ephemeral-candidate ≈3,900 files / ≈115 MiB (~36 % of tracked tree) | ≈3,775 files / ≈113 MiB (52 % of `.agents/` files, 63 % of its bytes) | Recomputed against TIP; labelled ESTIMATE |

Present the brief's numbers as the older reading WITH both timestamps (2026-11-14 for `bf4bfde6e`, 2026-12-05 for `5a4fc688b`).

## Path-class → manifest-pattern mapping notes

Shapes that need per-shape pattern surgery rather than a prefix rule:
- T1 direct dated `.md` is DURABLE (receipt class) vs T3/T4/T5/T7 sub-trees are EPHEMERAL — same `RESULTS/` prefix, opposite classes. A bare `tester/RESULTS/**` prefix rule would misclassify 1,071 durable verdicts.
- S4's many named subdirs (`evidence`, `pixels`, `screenshots`, `p3-*`, `evidence-rederiv-*`, `fe-t1-build`, `*-evidence`, `selftest`, `mutation-harness`, `verdicts`, `observations`, `phaseC`, `c2-fe-gate`, `repair`, `*-gate`) are ephemeral while S1's `*.md` at the feature root is durable — the distinction is depth + subdir name, not extension.
- T11 harness is mixed: `.py` durable-ish, `raw/`+`out/`+`.out` ephemeral — needs two patterns.
- R1 splits by filename shape (dated verdicts durable, `memory.md` ephemeral).
- S2/S5/S6/S11/R4/T1-size were the gray shapes: they now ship **durable-by-default with `pending: true`** (leader L4) and are listed in design.md §1.7's "first manifest review candidates" table — each still needs its deciding rule applied before it can be re-classified, and none can be reduced to a prefix rule without that.

## Verification receipt

Anchor strings verified against the report text (verbatim, contiguous block above):
1. `# `.agents/` write-path inventory · write-mechanism code map · sibling disk-class interface map`
2. `**Read-only report** — commit `5a4fc688b54dd9adebd01a70de97093083e27fbe` (v0.32.25)`
3. `## 0. Summary`
4. `## 0.3 Corrections to inputs (for the planning record)`
5. `| Baseline commit | "measured at 5a4fc688b" | equals main-checkout HEAD `bf4bfde6e` (5,756 files; `RESULTS/` 2,591 / 58.29 both reproduce there) |`
6. `## 1. Measurement basis`
7. `## A. THE INVENTORY`
8. `### A.1 `.agents/tester/` — 4,364 files / 104.23 MiB`
9. `### A.2 `.agents/shared/` — 2,667 files / 72.57 MiB`
10. `### A.3 approver / coder / reviewer / tidier / designer / devops / worker / project-skills`
11. `### A.5 Readers of `.agents/` (a redirect changes where a reader must look)`
12. `### A.6 Cross-cutting findings`
13. `### A.7 Classification totals (estimate)`
14. `## B. WRITE-MECHANISM CODE MAP (daemon at `5a4fc688b`)`
15. `## C. SIBLING DISK-AUTO-MGMT INTERFACE MAP (`sonic/disk-auto-mgmt` @ `d50e47a22`, read via `git show`)`
16. `## D. Decision points (answered within my mandate; not blockers)`
17. `## E. Unverified items`
18. `## F. Measurement commands (all read-only; `C=5a4fc688b54dd9adebd01a70de97093083e27fbe`, `WT=/home/nea/ensemble-src-wt-ephemeral-split`)`
19. `Workers: five (`inv-daemon-write-map`, `inv-diskmgmt-interface`, `inv-tester-writers`, `inv-shared-approver-writers`, `inv-agents-readers-gates`) — all completed; `list_instances` confirms none of my subtree is running. The A-3 worker wrote three classification scratch files under `/tmp` (outside every repo).`
20. `<<<END WANDERER REPORT>>>` (end marker of the verbatim block; the report block above is contiguous and unmodified)

The report block is contiguous and unmodified; §0.3 corrections table and §E unverified list are preserved as evidence.

## Pattern audit (`*` vs `**`) — Review cycle 1, line 84

Audit of every class pattern in the "Manifest class list v1" table for the single-`*`-where-`**`-is-needed defect. A single `*` matches one path segment; a `**` matches any depth. Under the fail-safe rule (UNMATCHED → DURABLE) a `*` where `**` is needed silently makes nested files durable and defeats the class.

| Pattern (as shipped) | Defect? | Corrected form | Evidence |
|---|---|---|---|
| `tester/RESULTS/evidence/*` | **DEFECT** | `tester/RESULTS/evidence/**` | 0 direct files, 74 nested (depths 7–9) under `tester/RESULTS/evidence/` — `evidence/*` matched NOTHING; all 74 would have been unmatched ⇒ durable. FIXED in both tables above. |
| `shared/planning/*/*` (other deeper) | **DEFECT (candidate)** | `shared/planning/*/**` | Nested content exists (`archive/job-as-front-primitive/`, `benches-m2/`, etc.); `*/*` matches one level and misses deeper files ⇒ unmatched ⇒ durable. Recommended fix: `shared/planning/*/**` (catch-all for any deeper content), with the specific sub-patterns taking precedence via most-specific-wins. |
| `shared/planning/*/*.{json,tsv,csv,jsonl}` | **DEFECT (candidate)** | `shared/planning/*/**/*.{json,tsv,csv,jsonl}` (or `shared/planning/**/*.json`, etc.) | 19 direct (depth 5) but 90 nested (depths 6–9); the single-level pattern misses the nested measurement data. |
| `tester/RESULTS/*.{py,txt,png,json,sh}` | OK | (none) | Direct files only (15); nested artifacts are covered by `tester/RESULTS/<dated-run-dir>/**`. |
| `tester/LESSONS/*.md` | OK | (none) | All 513 files are direct (depth 4). |
| `shared/planning/*/*.md` | OK | (none) | 1,673 direct (depth 5); the 249 nested `.md` are covered by their own patterns (`design/**`, `pixels/**`, `screenshots/**`, etc.) or fall through to durable by design. |
| `shared/planning/*/design/**` | OK | (none) | Already `**`. |
| `shared/planning/*/{...}/**` | OK | (none) | Already `**`. |
| `shared/planning/*/{implementation-plan,research}/**` | OK | (none) | Already `**`. |
| `tester/RESULTS/raw/**`, `assets/**`, `EVIDENCE/**`, `<dated-run-dir>/**` | OK | (none) | Already `**`. |
| `tester/harness/**/*.py`, `**/{raw,out}/**`, `**/*.out` | OK | (none) | Already `**`. |
| `approver/**`, `coder/RESULTS/**`, `designer/specs/**`, `devops/RESULTS/**`, `worker/probes/**`, `project-skills/**`, `shared/working/**`, `shared/handoff/**`, `shared/ensemble-reviews/**`, `shared/planning/*/pixels/**`, `shared/planning/*/screenshots/**` | OK | (none) | Already `**`. |
| `**/*.log`, `**/*.junit.xml`, `**/coverage*` | OK | (none) | Already `**`. |
| Exact-file patterns (`PACKS.md`, `context.md`, `conventions.md`, `QUARANTINE.md`, `MOCK_TESTS.md`, `README.md`, `tool-categories.json`, `memory.md`, `notes.md`, `.scratch_*`, `bump-version/{skill.json,skill.md}`) | OK | (none) | Exact match is the intent. |
| Within-filename globs (`<YYYY-MM-DD>-*.md`, `sonic-*-results.md`, `pok-metadata-cap-*.md`, `incident-*.md`, `analysis-*.md`) | OK | (none) | Single `*` within a filename is correct. |

**Net defects found:** one definite (`evidence/*` → `evidence/**`, now fixed); two candidates (`shared/planning/*/*` and `shared/planning/*/*.{json,tsv,csv,jsonl}`) where nested content exists and the single-level pattern would silently make it durable. **CORRECTION (Review cycle 1, fold 2):** with the M4 ruling widened — the whole `.agents/shared/planning/` tree is DURABLE in v1 — these two candidates become **v1.1 candidates** only: they matter iff a future revision adds an `.ephemeral` fallback root under the planning tree. Until then, every planning-side pattern resolves to durable (the served root) and the `*` vs `**` distinction has no effect on redirection. The `tester/RESULTS/evidence/*` → `evidence/**` DEFECT still stands and must be corrected in the class list (74 nested files).

**NAMED v1.1 FOLLOW-UP — the confined `.ephemeral` served root (CG-5, promoted from the conditional above; council-synthesized line):** "v1.1: a **confined `.ephemeral` served root** — an `.ephemeral` fallback under the `planning` live_views root, project-scoped, serving only the mirror subtree behind its own passcode lane, never exposing ephemeral content publicly — recovers the 19.22 MiB planning-evidence cost. Deferred in v1 because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral — potentially secret-bearing — content behind the public passcode lane. Owner: leader/architect." This is the follow-up that reclaims the 19.22 MiB planning-evidence cost; it is carried in `plan-overview.md`'s named-follow-ups list as item (viii) and mirrored here.

## M4 — served-surface reclassification (Review cycle 1)

**Served set enumerated from `daemon/config.py:5594-5661` + `daemon/services/live_views.py:64-66/:1099-1208` (read by the planner, not copied from the review):**

- `planning` root — `LiveViewsRootConfig(type="project_scoped", path=".agents/shared/planning")` with **no** `required_rel_subpath` (`config.py:5637-5644`). URL shape `/views/planning/<project_shortname>/<rel>` resolves to `<workdir>/.agents/shared/planning/<rel>` (`live_views.py:64-66/:1141-1208`). **The entire planning tree is servable — there is no subdir restriction.**
- `designer-artifact` root — same path with `required_rel_subpath=["design", "mockups"]` (`config.py:5618-5636`; enforcement `live_views.py:1176-1191` contiguous-subsequence check). Only `design/mockups/**` is served (already durable — S3).
- `video-artifact` root — same path with `required_rel_subpath=["video"]` (`config.py:5652-5661`). Only `video/**` is served (currently in S6 "other deeper", mixed).
- `tmp-images` root — the daemon's `TmpImageStore` substrate (unrelated to `.agents/`).

**Ruling applied (M4, corrected — the served set is the ENTIRE `.agents/shared/planning/` tree):** the `planning` root has NO `required_rel_subpath` and no `allowed_extensions` (`config.py:5637-5644`), and `live_views.py:64-66/:1141-1208` resolves `/views/planning/<shortname>/<rel>` to `<workdir>/.agents/shared/planning/<rel>` with no subdir restriction. Therefore **the whole planning subtree is servable**, and with NO `.ephemeral` fallback root in v1, nothing under the served root may be redirected ⇒ the **entire `.agents/shared/planning/` tree is DURABLE in v1**. This reclassifies the S4 bulk (evidence, verdicts, observations, phaseC, c2-fe-gate, repair, selftest, mutation-harness, fe-t1-build, *-evidence, evidence-rederiv-*, p3-*, *-gate) from ephemeral → durable, plus S5 (implementation-plan/research) and S6 (other deeper) from pending → durable. The earlier narrowing (only `pixels/` and `screenshots/`) was WRONG — it left the other served subdirs redirected, which would 404 their `/views/planning/...` URLs. The named sub-classes (`pixels/`, `screenshots/`, `design/mockups/`, `video/`) are now SUBSETS of the durable `shared/planning/**` class (no double counting).

**Accepted cost (stated honestly):** the whole planning-evidence bulk stays committed in v1 — the wanderer's measurement: planning evidence-like subdirs **749 files / 19.22 MiB** (inventory §A.2 S4) plus the plan record `*.md` **1,663 files / 48.90 MiB** (§A.2 S1) — both figures cited from the verbatim report, labelled as the measurement they are (not an estimate of future flow). Of the pixels alone, ~2.9 MiB (the leader's original estimate covered only these; the served root is the whole planning tree). The earlier "~2.9 MiB of pixels" line is superseded by this.

## Review cycle 1 fold (2026-12-05)

**Source:** `plan-review.md` (423 lines) — a two-councilor deep review (agentic + coding), read-only; verdict 🔴 CRITICAL GAPS with a council label disagreement surfaced (the councilors disagreed on severity labels; the leader ruled), plus the cycle-1/2/3 delta sections (N-1…N-9 verified; D-1 carried). The review's binding inputs that land in THIS file:

1. **M4 (RULED, CORRECTED in fold 2)** — the live_views finding is now a ruling: the served set is the **ENTIRE** `.agents/shared/planning/` tree (the `planning` root has no `required_rel_subpath` and no extension restriction — `daemon/config.py:5594-5661`, `live_views.py:64-66/:1099-1100/:1141/:1205-1208`), so the whole planning subtree is DURABLE in v1. The earlier narrowing (only `pixels/` and `screenshots/`) was WRONG — it left the other served subdirs redirected, which would 404 their `/views/planning/...` URLs. Landed: the S4 row is now durable (was ephemeral); S5/S6 durable (were pending); manifest class list v1 now has `shared/planning/**` → durable with the named sub-classes as subsets; the accepted cost is 749 files / 19.22 MiB (planning evidence-like subdirs) + 1,663 files / 48.90 MiB (plan record) staying committed, with ~2.9 MiB of pixels as a sub-line. The leader can see the change and veto.
2. **GLOB DEFECT** — `evidence/*` → `evidence/**` (74 nested files → unmatched ⇒ durable under `evidence/*`). Landed above (Pattern audit) + both tables fixed.
3. **`pending: true`** — the gray rows ship `durable` with `pending: true` until the deciding rule fires; added to the reconciled-table Marker column and the manifest class list v1 rows (already present; re-confirmed).
4. **COUNTS** — the review flagged a live-marker count mismatch (9 vs 8). This file carries **NO live markers** — that is deliberate, not an omission. The verbatim wanderer block above is byte-intact evidence; the planner-added sections carry only the sibling-anchor marker (2 occurrences, sibling anchors) and no other live markers. The full live set lives in `plan-overview.md` (section 9) only — 9 markers total: 1 Emperor-decision + 7 sibling-confirm + 1 rebase anchor set. A grepper will find zero live markers here besides the sibling-anchor ones.

**Rulings from the leader's scope (carried from the review, not re-litigated):** SE-3 = IN SCOPE, MINIMIZED (v1 = read-through shadow-by-NEWER + `.ephemeral` in the hidden-dir allowlist ONLY as a sibling of `.agents` + listing union with marker + the required mirror sub-budget; v1.1 = walk-root union (Q-D), scoped-grep stale anchoring (Q-I, out of scope), marker sidecar) · SE-1 = the classifier module move + the `.ephemeral/` enumeration + the giter pre-merge leg are IN; the stage.sh credential sweep is OUT (named follow-up); the ONLY stage.sh change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg · Registration patches (RULED): (a) the BUDGET_TABLE in-place text edit and (c) the executor-family declaration land WITH the module in-branch; (b) the policy-doc row rides the Emperor's budget bump, NOT this lane (with `byte_budget=0` and measured UNMEASURED unchanged the drift tripwire stays green without it) · Release slot (RULED) = resolved at push time, ≥ v0.32.28, never planned against a number · Q-I = out of scope.

**Pointer to the other docs' folds:** plan-overview.md (Phase 1 T1.5 STANDING L2 leg; Phase 2 T2.4 contextual walk + sub-budget; Phase 4 T4.1 module move; the SE/D rulings recorded in §3 OUT and §6) and decisions.md (§2K reconciliation) carry the corresponding folds; research-findings.md carries the addendum line below.

**Measurements and both timestamps are unchanged** — no row in this file was re-measured.
---

## Erratum — §B write-mechanism plug point (approver iteration 001)

The verbatim wanderer block above (lines 7–230, md5 `75732a930a4fa91ef9a9f0c079ef53d0`) is **byte-intact by design** and is left untouched; this section is a planner-added erratum appended after it.

**§B (`inventory.md` ~:161-174, inside the verbatim report) recommends a resolver-internal plug point for the redirect.** That recommendation is **SUPERSEDED by M1 / design.md §2.2**: the router is **POST-RESOLVE HOOKS** at `daemon/tools/filesystem.py:1978→:1985` (`write_file`) and `:2458→:2466` (`edit_file`), placed BEFORE `check_write`; `_resolve_within_workdir` (`:909-959`) stays **RESOLUTION-ONLY** (it is shared with reads — `read_file :1440`, `list_directory :1349` — and carries no read/write discriminator; the precedent `daemon/tools/prompt_artifacts.py:18-19` notes "a resolver-INTERNAL guard would fire on reads"; absolute glob/grep roots bypass it via `_resolve_search_root :979`, abs bypass `:1026-1027`). READ-side shadowing is the §2.6 design's job, not the resolver's. The design §2.3 placement is the correct one; the overview and the inventory's §B recommendation no longer contradict it.

**Also (NB2):** §0.5 of the verbatim report states "16 agents — including `developer`, `developer[v2]`, `ari`, `approrover`×2, `project-manager`, `sonic-developer`, `sonic-leader`, `sonic-reviewer`, `sweeper`, `aegis`, `canary`, `cracker`, `hacker`, `maintenancer`, `skill-keeper` — have `write_file`/`edit_file` denied in meta.json and reach disk through **bash**". That is the **verbatim report's figure** and is preserved as evidence. The corrected roster, verified by the architect (architecture-recommendation.md §0 F2) and the approver (tracking.md:38 — 55 `agents/*/meta.json` parsed: 40 filesystem-allow, 26 write_file-capable, 25 edit_file-capable, **13 bash-only**, **3 no-write-path**), is **13 bash-only writers + 3 with NO write path** (maintenancer, project-manager, skill-keeper — bash denied too, so no file-write path at all). Live docs use 13+3. The verbatim text is NOT edited (it is evidence); the correction lives here and in the plan's §2(d) acceptance criterion.

## Erratum — §A.5 (approver iteration 002)

`daemon/repositories/source/maintenance_seed.py:150/:334/:337/:762` (the live-install `.agents/maintenancer/RESULTS/` writer) is listed under READERS in the verbatim §A.5 (inventory.md:133) but is a WRITE site — it seeds/maintains the `RESULTS/` tree under the install root's `.agents/` (a different `.agents/`, out of this tree's scope but the same literal), not a plain reader of the tracked `.agents/` tree. Its class per this file's reconciled class list is DURABLE: the shape `maintenancer/RESULTS/**` has NO row in either the reconciled classification table (inventory.md:291 — “Unmatched paths → DURABLE (R2' fail-safe: an unknown artifact stays committed rather than vanishing).”) or the canonical manifest class list v1 (inventory.md:347 — “Unmatched paths → durable (fail-safe)”), so it falls to the fail-safe UNMATCHED rule ⇒ durable by necessity, NOT redirected. The verbatim block (lines 7–230) is untouched.


---

## Erratum — Summary #4's code-writer count (planner record)

The verbatim block's Summary #4 claim — "**Only four code paths write into the project `.agents/` tree**" (`daemon/services/install_audit.py:53` appends a jsonl *inside the plan tree*; `daemon/services/tool_usage_digest.py:55/:104` digest write side; `scripts/gen_tool_usage_allowlists.py:12` default `--out`; the generated `daemon/checkpoint_metrics.py:420` artifact) — is **SUPERSEDED in the planner record**. The corrected disposition is **ONE re-pointed + THREE exempt**: **install-audit is RE-POINTED** (it is the one writer that pollutes the tracked plan tree, so its `INSTALL_AUDIT_RELATIVE_PATH` moves with the redirect, together with `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233`); **`gen_tool_usage_allowlists`, `checkpoint_metrics` and `tool_usage_digest` are EXEMPT** (not edited) — the last (`tool_usage_digest.py:55/:104`) is **already ignored by `.gitignore:96`**, i.e. ephemeral-by-ignore already. The verbatim block (lines 7–230, md5 `75732a930a4fa91ef9a9f0c079ef53d0`) is left **byte-intact by design** — it is the measured evidence, and the correction lives in the planner record only (carried in plan-overview.md §7's risk row "install_audit re-point (install-audit side-carred five times already)").
