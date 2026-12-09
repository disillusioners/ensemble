# Decisions: ephemeral-split (project file-writing split into committed `.agents/` + ephemeral `.ephemeral/`)

**Commission:** ephemeral-split
**Wave:** 1 (design + plan documents only; no code, no prompt edits)
**Worktree:** `/home/nea/ensemble-src-wt-ephemeral-split` (branch `feature/ephemeral-split`, HEAD `5a4fc688b54dd9adebd01a70de97093083e27fbe` = `origin/latest` v0.32.25)
**Author:** planner[v2] via plan-creation worker (decisions planner)
**Date:** 2026-12-05
**Output:** `.agents/shared/planning/ephemeral-split/decisions.md`
**Scope:** ONE file only. No code, no prompt edits, no git operations.

---

## 0. Framing

The Emperor's requirement has three explicit outcomes:

1. A new `.ephemeral/` at the project root mirroring the `.agents/` agent-directory structure.
2. Agents split their writes between the two trees.
3. Sensitive material stops reaching git, and the git diff gets smaller.

The measured baseline (Emperor-measured at `5a4fc688b`): tracked tree 15,921 files / 318.54 MiB; `.agents/` 5,756 files / 143.60 MiB (45% of tracked bytes); tester 3,385 / 89.59 MiB; shared 2,219 / 52.59 MiB; ≈3,900 files / ≈115 MiB (~36% of tracked tree) candidate-ephemeral; 2,591 churning RESULT files make a reviewer unable to see the actual change in a diff.

The exposure that motivates the split: on 2026-12-05 the live production Postgres password was found committed in three files across six commits spanning 2026-09-04 → 2026-12-04 (~91 days public): `.agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md`, `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md`, `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md`. Two of three were tester/RESULTS/. Redacted 2026-12-04; credential rotated 2026-12-05 — the value is dead; no active exposure. Class of failure: a secret pasted into a result document, then committed because result documents live in the committed tree.

This document is the ruling ledger the design worker and later implementation phases consume. Every leader ruling R1–R8 is adjudicated here. Where research modifies a ruling, the evidence and the reason are stated. Where the design worker and this ledger might diverge, the ledger's decision is stated and marked "to be reconciled with design.md §N at architecture enrichment" rather than silently diverging.

---

## 1. Ruling ledger (R1–R8)

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(Row R6 below also carries the retired `[PENDING-INVENTORY]` marker in its Notes column — same retirement.)

| # | Ruling (short title) | Decision | What the research showed (citations) | Consequence for the design | Notes |
|---|---|---|---|---|---|
| R1 | Redirect, do not ask per write; manifest-driven path router at the write-tool layer; three enforcement points (write-time, commit-time leak gate fail-closed, `.gitignore` backstop for `.ephemeral/` only); read-through + listing union; bash escape hatch is the backstop | **ADOPTED** | Single resolution seam `_resolve_within_workdir` `daemon/tools/filesystem.py:909-959`, used by `write_file`/`edit_file`/`read_file`/`list_directory`; absolute paths trusted by design (`:937-941`, docstrings `:175-181`, `:217-229`); `prompt_artifacts.check_write` refusal precedent wired at EXACTLY two post-resolve sites: `write_file` `filesystem.py:1985` (resolve `:1978`, mkdir parents `:1991`, append param `:2000`, atomic `_atomic_write_text` `:2019`, read-back verify `:2026-2030`) and `edit_file` `:2466` (resolve `:2458`, engine `daemon/tools/_edit_engine.py`, CAS commit `_atomic_write_bytes` `:2851`, rollback `:2931`/`:2935`). Bash = `asyncio.create_subprocess_shell`, cwd=workdir (`bash.py:1506-1524`); guardrails env/secret-scoped only, NO path guard; repo's own words "accepted-risk escape hatch" (`prompt_artifacts.py:53-58`). NO redirect/alias machinery exists in daemon/. | Router hooks at the two post-resolve sites only; write-time redirect runs BEFORE `check_write` (hook ordering settled in §2.1). Bash writes bypass the router; the leak gate is the backstop (R1(iii) + R3 stray-write gate). Read side: read-through + listing union (§2.5). | ADOPTED as stated. The two-site hook is the only place the redirect can be guaranteed; doc_write/comment_edit/knowledge/view_write carry their own seams and are explicitly OUT of scope for v1 (see §4 OQ-5). |
| R2 | Classification = regenerable-vs-irreplaceable, operationalized as a reviewed, versioned MANIFEST of path classes; the manifest IS the vocabulary; every result doc's answer is its path class; regenerability test = recorded generator command + input refs + whether the subject still exists; VERDICTS ARE DURABLE, EVIDENCE IS EPHEMERAL — gate PASS/FAIL receipts whose subject may vanish are irreplaceable and must be written to a durable receipts path class BY INSTRUMENT; bulk evidence (logs, junit, coverage, screenshots, raw outputs, scratch) → ephemeral | **ADOPTED** | `agents/tester/RESULTS/` is where the exposure landed (2 of 3 files); giter Close Gate G2 treats `.agents/tester/RESULTS/*` as repo-worthy evidence to commit (`agents/giter/workflow.md:102`). No existing manifest/registry of path classes in daemon/. | Manifest lives at `.agents/shared/ephemeral-manifest.yaml` (or `.json`) — see §2.3 for location + schema; versioned, reviewed; gate tooling writes receipts to a durable receipts path class BY INSTRUMENT, never by convention alone. | ADOPTED as stated. The "BY INSTRUMENT" clause is load-bearing: a path class that is durable-by-instrument cannot be reclassified to ephemeral by a manifest edit alone; the gate tooling's write site is the authority. |
| R3 | `.ephemeral/` git-ignored by a narrow, anchored rule; gate that PROVES nothing under `.ephemeral/` reaches git: `git check-ignore -v` names the rule; `git ls-files -- .ephemeral` empty; `git status --porcelain` zero `.ephemeral/` entries (canary test); rule cannot be escaped by a path normalizing into the dir; narrowness check proves no durable `.agents/` path accidentally captured; PLUS stray-write leak gate: NEW or MODIFIED ephemeral-shaped files under `.agents/` FAIL THE COMMIT LOUDLY; do NOT silently gitignore `.agents/**/RESULTS/` | **ADOPTED** | Root `.gitignore` (108 lines): `data/` `:28` with negation `:29-32`; `*.log` `:58`; `logs/` `:59`; `test-results/*` `:68`; repo-root `RESULTS/` is NOT ignored (3 committed 2026-06 files); `:94-96` tight leaf with comment "do NOT broaden to `.agents/` (would hide planning artifacts)"; `/.f2gate-transcripts/` `:98-103` root-only generated evidence; `/.pytest-scratch/` `:105-108` bounded retention newest 3 (existing ephemeral-with-retention precedent). NO `.gitignore` under `.agents/`; NO `.gitattributes`. NO commit-time machinery at all: no `.githooks/`, no `.pre-commit-config.yaml`, no `.github/workflows/`, no `core.hooksPath`. Existing gates are lane/stage-run scripts: `tests/shell_continuation_scan.py`, `test/packs/credential_literal_scan_test.sh`, `scripts/security-audit/*`; `stage.sh` `_stage_tool_usage_artifacts_drift_report` `:555-582` informational only `:677-683`. | The stray-write leak gate cannot be a native git hook (no hook machinery exists). It must be wired into lane/stage/close-gate surfaces — see §2.8 "stray-write gate surfaces (authoritative one named)". Narrow `.gitignore` rule anchored at root: `/.ephemeral/` (root-only, mirroring `/.f2gate-transcripts/` and `/.pytest-scratch/`). | ADOPTED as stated. The "commit-time" wording in R1(ii)/R3 is MODIFIED in interpretation: the gate is wired into giter Close Gate + stage.sh + lane-run scripts, not a native git hook (see ruling ledger row R1 consequence + §2.8). [path corrected 2026-12-05] |
| R4 | Mirror the agent-dir structure EXACTLY: `.ephemeral/<agent>/` for every agent dir `.agents/` holds (tester, shared, approver, reviewer, coder, tidier, project-skills, worker, devops, designer + whatever the inventory surfaces), including `shared/`. Decide EXPLICITLY whether the shared-context loader (`list_context`/`read_context`, reading `.agents/shared/`) also reads `.ephemeral/shared/` | **MODIFIED** | `list_context`/`read_context` read `{tempdir}/ensemble/context/{context_key}/` via ONE function `resolve_context_dir()` `daemon/services/context_tools.py:24-40`; consumers `daemon/tools/context_tools.py:57-115`, `daemon/mcp/kb_server.py:464-516`, `daemon/services/context_injection.py:12`. They do NOT read `.agents/shared/`. Project `.agents/` readers a mirror must not break: project-skill-source loader (`daemon/services/project_skill_source/manifest.py:6-28` — depth-exact glob `.agents/<ns>/skills/<name>/skill.json`, realpath containment, fail-loud path_escape); doc-commit denylist `.agents/` (`doc_commit_service.py:98-99`); the filesystem tools themselves. No daemon module enumerates `.agents/shared/planning/`, `context.md` or `conventions.md`. | **The R4 premise that the shared-context loader reads `.agents/shared/` is FALSE.** The loader reads a tempdir, not the committed tree. Therefore no loader change is required for ephemeral-split to function; the loader neither gains nor loses visibility of ephemeral files. The design decision on whether `.ephemeral/shared/` is reachable via `list_context`/`read_context` becomes: NO — the loader's contract is tempdir-scoped session context, and ephemeral project files are reached via the filesystem read tools (which gain read-through). Durable shared artifacts (planning/, conventions.md, context.md) stay committed; session-scoped ephemeral shared artifacts are written under `.ephemeral/shared/` and read via filesystem read-through (§2.5). | **MODIFIED (premise corrected).** Leader lean "yes, but only for explicitly session-scoped path classes" is satisfied by the filesystem read-through, not by the context loader. The context loader is NOT extended. This is the one ruling where research overturns the stated premise; the outcome (durable stays committed, ephemeral stays ignored, read-through finds ephemeral) is preserved. Marked "to be reconciled with design.md §R4 at architecture enrichment." |
| R5 | `.ephemeral/` IS NOT A SECURITY BOUNDARY AGAINST LOCAL READERS; split protects against GIT exposure and shrinks the diff; real discipline is that the value is never written to a file at all; credential gate: YES, scan `.ephemeral/` too; INTEGRATE with the LIVE v0.32.23 credential sweep (scheme-full DSN, scheme-less DSN, keyword-elsewhere-plus-DSN-on-another-line, url-query shapes); do NOT duplicate it; confirm its current scope from the code and extend it (write-time detection on ephemeral paths, or `.ephemeral/` added to the swept roots — whichever fits its architecture); two complementary layers: gate catches the VALUE (fail-closed, every path); split reduces the VOLUME | **ADOPTED (integration shape MODIFIED)** | Credential sweep v0.32.23 = `tests/unit/test_credential_literal_scan.py` (1,379 lines): pytest tree-walk gate, TEST-TIME ONLY (no daemon hook, no schedule, no boot pass, no commit hook; read-only fence `:121-124`). Enumerates `git ls-files -z` tracked files via `tracked_files()` `:545-554` → `scan_tree()` `:557-588` → cached `_TREE_SCAN` `:594-599`; `REPO_ROOT` `:138` **[that constant is REPLACED by a `repo_root` PARAMETER per M8/T4.1 — design.md:1274]**; NO exclusion list; untracked/ignored files can NEVER influence the verdict (`:15-18`) → `.ephemeral/` is invisible BY CONSTRUCTION. Gates: Gate 1 zero PASSWORD verdicts tree-wide `:979-997`; Gate 3 pinned sha256 digest hits `:1191-1379`; nine-shape control through the REAL `scan_tree` with monkeypatched enumeration `:1295-1353`; clean-tree check `:1355-1362`; non-vacuity population >1000 tracked files `:1364-1379`. Shapes `PINNED_NET_SHAPES` `:164-177` = plain-assignment, dict-key, url-query-param, bare-kwarg, env-style, env-var-read, scheme-full-dsn, scheme-less-dsn, keyword-elsewhere-dsn-on-other-lines; admission by SHAPE at file layer (`:924`) and line layer (`:933`). EXTENSION SEAM = enumeration-based: merge a second enumeration (`REPO_ROOT/.ephemeral` rglob) into `scan_tree()` or make `tracked_files()` return source-tagged entries; count ephemeral separately so the >1000 assertion stays meaningful. NO kill-switch. Pack: `test/packs/credential_literal_scan_test.sh`. Distinct system: `daemon/_redact.py` = runtime log-line redactor (not a file scanner). Caveat: main detector keys on the dev TOKEN; the second net on pinned digests — scanning ephemeral files for arbitrary live DSNs would be a NEW detector, not an extension. | **The sweep is enumeration-based, not root-list-based**, so "add `.ephemeral/` to the swept roots" is not a config change — it is a code change to `scan_tree()`/`tracked_files()` (or a second enumeration merged in). The adopted shape: merge a second enumeration (`REPO_ROOT/.ephemeral` rglob) into `scan_tree()`, counting ephemeral files separately so the >1000 tracked-files non-vacuity assertion stays meaningful. Write-time detection on ephemeral paths is a SEPARATE, optional follow-up (see OQ-10): the sweep is test-time only and has no daemon hook, no schedule, no boot pass, no commit hook; adding a daemon-side detector is out of scope for v1 and is recorded as an open question. | ADOPTED as stated, with the integration shape corrected to enumeration-based (R5's "whichever fits its architecture" resolves to: merged enumeration, because the sweep has no root list). The "write-time detection" option is deferred to OQ-10. [path corrected 2026-12-05] |
| R6 | Retention/janitor = a CLASS in the automatic disk-management system being built by sibling commission `5cb90e44` (sonic lane, integration branch `sonic/disk-auto-mgmt`, release slot v0.32.26 — DO NOT TOUCH their files/branches/slot). Consume THEIR budget table and velocity/event triggers as the ONE spec (POK integration-01-one-spec-one-truth). Requirements: per-class size/age budget per `.ephemeral/<agent>/` subtree; NEVER delete a live lane's scratch (owner's lifecycle is the tap — reclaim on owner-completion events; periodic sweep is a pump bounded by budget); D4 protect class stands. State the integration contract: class lives in its own module; one-line registration left to whoever merges second, exact registration line documented | **ADOPTED (interface now known)** | Sibling branch `sonic/disk-auto-mgmt` (local ref `d50e47a220c45122ac40e753d05132a1b1cd9671`, merge-base `5a4fc688b` = our base; local successors m2/m3/m7/m8/m9, m9 = `c6b45f6f` newest; NOT on origin under that name): 35 files, +9,581/−21. Interface map: BUDGET TABLE (THE spec) `scripts/maintenance/disk_class_budget.py` — `BUDGET_TABLE: List[BudgetEntry]` `:171`, `BudgetEntry` `:117`, `BudgetStatus` `:109`, `CLASS_KEYS`/`BUDGET_TABLE_BY_KEY` `:261-264`, `entry_for()` `:267`, `evaluate_class()` `:312`, `select_for_action()` `:349`; policy source parsed into the table is `agents/ari/skills-template/resource-threshold-response.md` (`DEFAULT_POLICY_PATH` `:106`, `EXPECTED_POLICY_VERSION = "1.3.0"` `:103`; parsers `:483`/`:527`/`:568`); parity pack `test/packs/lca2_budget_parity_integration_test.sh`. VELOCITY `scripts/maintenance/disk_velocity.py` — `VELOCITY_CONTRACT_VERSION = "disk-velocity/v1"` `:161`; window 6h `:171`; min samples 4 `:173`; sustained intervals 2 `:175`; cadence 3600s `:177`; reference peak 13.9 GiB/h `:179`; headroom factor 0.5 `:181`; trigger horizon 6h `:189`; event kinds stage-tree-cut / run-residue / test-leak / stage-tree-superseded `:204-207`; `KNOWN_EVENT_KINDS` `:210`; `VELOCITY_EVENT_DEFAULTS` `:223`; `evaluate_velocity()` `:797`; trigger reasons rate_floor / projection_horizon / event_bytes_floor `:736-738`. RECLAIM `scripts/maintenance/disk_reclaim_eligibility.py` — vocabulary REGISTRATION_{EXACT_REGISTERED, REGISTERED_ANCESTOR, REGISTERED_DESCENDANT, NOT_REGISTERED, ABSENT, AMBIGUOUS, UNKNOWN} `:183-199`; LIVENESS_{ALIVE,DEAD,UNKNOWN} `:201-203`; OWNERSHIP_{OWNED_BY_LIVE_LANE, OWNED_BY_DEAD_LANE, OWNERSHIP_UNKNOWN, NOT_OWNED} `:205-208`; UNPUSHED_{NO_UNPUSHED_COMMITS, UNPUSHED_COMMITS_PRESENT, UNKNOWN} `:210-212`; verdict RECLAIMABLE / REFUSED / REFUSED_UNKNOWN `:214-216`; `decide_reclaim_eligibility()` `:1292`; `evaluate_lane_ownership()` `:988`; `lane_ownerships_from_kv_rows()` `:1099` (consumes `wt.claim.*`/`wt.active.*` KV rows); `evaluate_liveness()` `:880`; `compute_ceiling_budget()` `:1191`; `select_by_bytes()` `:1225`. "D4 protect class" was NOT surfaced by a constant-level grep of that file — carry the leader's ruling and mark the vocabulary `[PENDING-INTERFACE-CONFIRM]`. INFLIGHT `scripts/maintenance/disk_inflight_detector.py` — ENGAGED_INSTANCE_STATES {running, waiting_children, idle, paused} `:535`; TERMINAL_INSTANCE_STATES {completed, terminated, error, failed} `:541`; admission states queued/active/done/dead `:482-485`; DEFAULT_IDLE_GRACE_S 6h `:589`; RECENT_LANE_WINDOW_HOURS 24 `:612`. OWNER-COMPLETION `scripts/maintenance/promote_outcome.py` — `TERMINAL_EVENT_NAMES` `:36`; `is_terminal_event()` `:101`; `resolve_outcome()` `:147`. EXECUTOR FAMILY: their diff adds `disk_class_budget.py`, `disk_reclaim_eligibility.py`, `disk_velocity.py`, `promote_outcome.py`, `retire_stage_trees.sh` to `executor_family.sh` (`:114-122`, `:175`) and bumps `PIPELINE_SCRIPTS_REV` in `lib.sh` (`:102-105` → `615ebae2…`). Their planning dir: `.agents/shared/planning/sonic-team/disk-auto-mgmt/`; runbook `docs/runbooks/disk-stage-tree-retire.md`. | **The sibling's interface is now known** (was `[PENDING-INTERFACE-CONFIRM]` for the whole module; only the D4 protect-class vocabulary remains `[PENDING-INTERFACE-CONFIRM]`). Integration contract: the ephemeral janitor class lives in its OWN module (NOT in the sibling's files), registered as one line in the sibling's `CLASS_KEYS`/`BUDGET_TABLE` extension point; the exact registration line is documented in §2.9. The sibling's branch is read-only to this commission (never touch their files/branches/slot). Merge order is an open question (OQ-2). | ADOPTED as stated. The D4 protect-class vocabulary is the single remaining `[PENDING-INTERFACE-CONFIRM]` item in this ruling. Default retention budgets for `.ephemeral/<agent>/` subtrees are an open question (OQ-6) — the sibling's policy source (`resource-threshold-response.md` v1.3.0) is the ONE spec; this commission does not author a second budget.  [HISTORICAL marker — retained as record; not a live open] |
| R7 | NO HISTORY REWRITE. New writes only; existing committed ephemeral content stays where it is. Credential-history purge is a separate, pending decision — do not conflate. Migration sequencing must close the secret window FIRST: (1) `.gitignore` + gates, (2) router + manifest, (3) prompt/doc updates, (4) credential-gate scope, (5) janitor | **ADOPTED** | No history-rewrite tooling exists in-repo (no `git filter-repo` invocation in scripts/). Existing committed ephemeral content: 3 committed repo-root `RESULTS/` files (2026-06) + `.agents/tester/RESULTS/*` etc. Credential-history purge is a separate pending decision (deferred key rotation / credential purge arc). | Migration spine = R7's order (§3). "Close the secret window FIRST" means `.gitignore` + the stray-write leak gate + the canary test land before the router, so that even a partially-rolled-out router cannot leak new writes. | ADOPTED as stated. The credential-history purge is EXPLICITLY out of scope and is recorded as an open question (OQ-4 covers the repo-root legacy RESULTS/ disposition; the broader purge is a separate commission). |
| R8 | MEASUREMENT: exact commands to verify independently. Before = `git ls-tree -r -l` at `5a4fc688b` (files + bytes, total and under `.agents/`). After = tracked tree unchanged BY CONSTRUCTION (no rewrite); PROVE new-write behaviour with receipts: simulated agent session writing to canonical `.agents/tester/RESULTS/...` paths lands under `.ephemeral/`, `git status --porcelain` shows zero `.ephemeral/` entries, `git ls-files -- .ephemeral` empty, resulting commit diff excludes result files. Any steady-state projection labelled ESTIMATE | **ADOPTED** | `git ls-tree -r -l` is available (standard git). `git check-ignore -v`, `git ls-files -- .ephemeral`, `git status --porcelain` all standard. `git describe --tags --exact-match HEAD` used by stage.sh `:203-207`. | Verification commands are the acceptance gate for the stage-only release phase. Steady-state projections (e.g. "tracked tree shrinks by ~36% over N releases") are ESTIMATES and must be labelled. | ADOPTED as stated. The "Before" numbers are the Emperor-measured baseline; the "After" proof is behavioural (receipts), not a tracked-tree diff. |

---

> **⚠ RECEIPTS-PATH MARKER for the ruling ledger above (leader ruling A6, 2026-12-05).**
>
> - **§1 R2 (row above)** states: "gate PASS/FAIL receipts whose subject may vanish are irreplaceable and must be written to a durable receipts path class **BY INSTRUMENT**". The **DOCTRINE stands** (verdicts are durable, evidence is ephemeral — that is the sharp edge). What is **superseded** is the implied *separate* path class: under A6 there is **NO NEW PATH CLASS** — the durable receipt class **IS** the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB), and the manifest splits `RESULTS/` **BY SHAPE** (direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral). "BY INSTRUMENT" is retained: the instrument writes the receipt; the agent never hand-writes a verdict into `RESULTS/`.
> - **§1 R8 (row above)** uses "receipts" in the general sense ("prove new-write behaviour with receipts") and names the canonical path `.agents/tester/RESULTS/...` — that is **exactly** A6's durable receipt class, so it is **consistent**, not superseded.
> - **Do not** read `.agents/<agent>/receipts/**` (or any separate `receipts/` directory) as a current path class anywhere in this ledger.
>
> **Governing text:** §2B (A6) · §2C (design Q-E, test-strategy A-1) · §2B.8 · §2F · design.md §1.6 + design.md Folding record.

## 2. Design decisions taken by this plan

Each entry: Decision / Alternatives considered / Why / Risk accepted. Where the design worker and this ledger might diverge, the ledger's decision is stated and marked "to be reconciled with design.md §N at architecture enrichment."

### 2.1 Hook ordering — redirect runs BEFORE `check_write`

**Decision:** In both `write_file` (`filesystem.py:1985`) and `edit_file` (`:2466`), the ephemeral redirect is applied to the resolved target path FIRST; `prompt_artifacts.check_write` is then evaluated against the (possibly redirected) path. Order: resolve → redirect → check_write → mkdir parents → atomic write.

**Alternatives considered:** check_write first then redirect (would refuse a write to `.agents/<agent>/...` that is actually an ephemeral path class, defeating the redirect); redirect inside `check_write` (couples two unrelated concerns and breaks the "check_write is the prompt-artifact guard" contract).

**Why:** The redirect must be invisible to the agent — the agent writes the same path string; the resolver silently rehomes it. If `check_write` runs first it sees the original `.agents/...` path and could refuse or, worse, permit a write that should have been redirected. Running redirect first means `check_write` only ever evaluates the final on-disk location, preserving its existing semantics for prompt artifacts (which are never ephemeral classes).

**Risk accepted:** A future path class added to the manifest that overlaps a prompt-artifact path would be redirected before the guard fires — mitigated by the manifest being reviewed/versioned (R2) and by the guard's fail-closed behaviour on realpath errors.

**Reconciliation:** to be reconciled with design.md §2.1 at architecture enrichment.

### 2.2 Edit of a tracked ephemeral-shaped file under `.agents/`

**Decision:** When `edit_file` targets a path whose class is ephemeral AND the file already exists under `.agents/` (committed, historical), the edit is redirected to the mirrored `.ephemeral/` path: the original committed file is NOT modified; a new file is created under `.ephemeral/` containing the edited content. The committed original remains as historical evidence. A log line records the redirect (see §2.10).

**Alternatives considered:** in-place edit of the committed file (violates R7 "new writes only" spirit and recreates the leak); refuse the edit with an actionable message (breaks agent workflows that legitimately need to amend a result doc).

**Why:** R7 forbids history rewrite and the split is about NEW writes. An edit to a committed ephemeral-shaped file is, operationally, a new write of ephemeral content — it must land in `.ephemeral/`. The committed original is preserved as the historical record (consistent with "existing committed ephemeral content stays where it is").

**Risk accepted:** Two divergent copies (committed original + ephemeral edited) can confuse a reader; mitigated by read-through preferring the ephemeral copy (§2.5) and by the stray-write gate catching any NEW committed ephemeral-shaped file.

### 2.3 Manifest location + schema

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[PENDING-INVENTORY]` marker appears as a comment inside the YAML example below.)

**Decision:** Manifest at `.agents/shared/ephemeral-manifest.yaml` (committed, durable, reviewed). Schema (v1):

```
version: "1.0.0"
classes:
  - id: tester-results
    path_pattern: ".agents/tester/RESULTS/**"
    class: ephemeral
    regenerability_test:
      generator_command: <recorded command>
      input_refs: [<paths>]
      subject_may_vanish: true
    owner: tester
  - id: durable-receipts
    path_pattern: ".agents/<agent>/receipts/**"   # [PENDING-INVENTORY]
    class: durable
    written_by_instrument: <gate tooling id>
  ...
```

> **⚠ SUPERSEDED EXAMPLE ENTRY — the `durable-receipts` entry in the schema block above is ILLUSTRATIVE ONLY and must NOT be read as a current path class (leader ruling A6, 2026-12-05).**
>
> **What A6 ruled:** **NO NEW PATH CLASS.** The durable receipt class **IS** the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB, gate verdicts). The manifest splits `RESULTS/` **BY SHAPE**: direct `*.md` → **durable**; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → **ephemeral** (and `*.{py,txt,png,json,sh}` → ephemeral). A path router **CANNOT split a file** — the prompt rule covers the "a verdict can embed bulk" case (bulk output → the run dir; the report links to it). Size-based demotion of oversized reports = **NAMED FOLLOW-UP**, not v1.
>
> **Do not** take `.agents/<agent>/receipts/**` — nor any separate `receipts/` directory — as a current path class. The `written_by_instrument` field SURVIVES (the instrument still writes the receipt; the agent never hand-writes a verdict into `RESULTS/`), but the receipt's home is the dated report inside `RESULTS/`, not a new directory.
>
> **Where the governing text lives:** decisions.md **§2B (A6)**, **§2C** (design **Q-E** → RESOLVED-PARTIALLY under A6; test-strategy **A-1** → RESOLVED under A6), **§2B.8** (the net-effect row for this example) and **§2F** (the occurrence inventory); design.md **§1.6** — titled "The sharp edge — VERDICTS ARE DURABLE, EVIDENCE IS EPHEMERAL (A-1: NO NEW PATH CLASS)" — plus design.md's **Folding record** (A6 row). **Cross-reference note:** the same ruling is numbered **A6** in decisions.md §2B and **A-1** in design.md §1.6 / design.md's Folding record.
>
> *The schema block above is preserved verbatim (append-only discipline); only this annotation was added.*

Each entry: `id`, `path_pattern` (glob), `class` ∈ {ephemeral, durable}, `owner`, and for ephemeral entries a `regenerability_test` block (generator command + input refs + subject_may_vanish). Durable receipts entries carry `written_by_instrument`. [the sentence above — "Durable receipts entries carry `written_by_instrument`" — is **superseded by A6** in the sense of the PATH it names: the field survives, the separate `receipts/` class does not. See the annotation directly above and §2B (A6).]

**Alternatives considered:** JSON (less human-reviewable); per-agent manifests (fragments the vocabulary, violates "the manifest IS the vocabulary"); storing the manifest under `.ephemeral/` (would be ignored and unreviewable).

**Why:** A single committed, versioned, reviewed file is the vocabulary. YAML is human-reviewable in PRs. Path patterns are globs matched against the post-resolution relative path.

**Risk accepted:** Glob matching must be careful with `..` and symlink escapes; mitigated by resolving to realpath before matching (reuse `WorkspaceGuard.resolve_strict` `daemon/services/workspace_guard.py:52-67` and `_normed_contains` `:121-129`).

**Reconciliation:** to be reconciled with design.md §2.3 at architecture enrichment.

### 2.4 Router module name + function

**Decision:** New module `daemon/services/ephemeral_router.py` exporting `resolve_ephemeral_path(path: Path, manifest) -> Path` (pure function, no I/O beyond manifest read) plus `is_ephemeral_class(path, manifest) -> bool`. The manifest is loaded once per process from the committed location and cached; a kill-switch `ENSEMBLE_EPHEMERAL_REDIRECT` (env-direct, default ON, `=0` disables) gates the redirect. The router is invoked at the two post-resolve sites (§2.1).

**Alternatives considered:** putting the logic inline in `filesystem.py` (not reusable, not testable in isolation); a middleware (too late — path is already resolved and parents may be created).

**Why:** Pure function + cached manifest = unit-testable without filesystem side effects. Env-direct kill-switch mirrors the credential sweep's "no kill-switch exists" precedent inverted: here we WANT a kill-switch because the redirect changes on-disk location and a misconfigured manifest could misroute writes.

**Risk accepted:** Cached manifest means a manifest edit requires a daemon restart to take effect — acceptable for v1; a reload-on-change watcher is a v2 follow-up.

### 2.5 Read-through + listing union semantics

**Decision:**

- **Read (`read_file`):** if the requested path resolves to an ephemeral class, check the mirrored `.ephemeral/` location first; if present, read it; otherwise fall through to the committed `.agents/` file (historical). For non-ephemeral classes, behaviour is unchanged.
- **List (`list_directory`):** union the committed `.agents/<dir>` entries and the mirrored `.ephemeral/<dir>` entries; when a basename exists in both, the `.ephemeral/` entry shadows (the agent sees what it just wrote). Mark shadowed entries in the listing output so the agent can tell.
- **Glob/grep (`glob_files`/`grep_files`):** extend `WALK_ALLOWED_HIDDEN_DIRS` (`daemon/tools/filesystem.py:142-144`, currently `{".agents"}`) to `{".agents", ".ephemeral"}` so the new tree is visible to walks. Without this, `.ephemeral/` is invisible to glob/grep (R1 read-side requirement).

**Alternatives considered:** read-through only (listing would hide freshly written files); no shadowing (agent confusion); keep `.ephemeral/` invisible to walks (breaks R1 "an agent can find what it just wrote").

**Why:** The agent's mental model is "I wrote to `.agents/tester/RESULTS/foo.md`, I read `.agents/tester/RESULTS/foo.md` and get my content." Read-through + shadowing preserves that model while the bytes live under `.ephemeral/`.

**Risk accepted:** Shadowed committed originals become unreachable via the normal path — acceptable; they remain reachable via git history and explicit `.ephemeral/`-bypass reads (out of scope for v1).

**Reconciliation:** to be reconciled with design.md §2.5 at architecture enrichment.

### 2.6 `WALK_ALLOWED_HIDDEN_DIRS` extension

**Decision:** Change `WALK_ALLOWED_HIDDEN_DIRS: frozenset[str] = frozenset({".agents"})` to `frozenset({".agents", ".ephemeral"})`. This is the single line that makes the new tree visible to `glob_files`/`grep_files` (which use `_resolve_search_root` `:979-1027`).

**Alternatives considered:** keep `.ephemeral/` invisible (breaks R1 read side); allow all dot-dirs (reopens the pruning that exists for a reason).

**Why:** Minimal, targeted, consistent with the existing allowlist design.

**Risk accepted:** None material.

### 2.7 Stray-write gate surfaces (authoritative one named)

**Decision:** The stray-write leak gate — NEW or MODIFIED ephemeral-shaped files under `.agents/` FAIL THE COMMIT LOUDLY — is wired into the **giter Close Gate** (`agents/giter/workflow.md` Close Gate G2, which already commits `.agents/tester/RESULTS/*`). The gate runs as a script invoked by the Close Gate step and by `stage.sh` payload assembly; it is NOT a native git hook (no hook machinery exists — D4). The authoritative surface is the Close Gate; stage.sh and lane-run scripts invoke the same script for defence in depth.

**Alternatives considered:** a native git pre-commit hook (no machinery exists — would be a new infrastructure class); wiring only into stage.sh (misses the Close Gate, which commits before staging); wiring into every lane (duplication).

**Why:** The Close Gate is the single chokepoint where `.agents/` content is committed to git. Failing there, with an actionable message naming the offending path and the manifest class, is the earliest loud failure. Stage.sh and lane scripts re-run the same check so a bypassed Close Gate is still caught before release.

**Risk accepted:** An agent that commits directly (bypassing Close Gate) bypasses the gate — mitigated by the `.gitignore` backstop being ineffective here (`.agents/` is NOT ignored), so direct commits of ephemeral-shaped files under `.agents/` would still land; the gate's coverage is "Close Gate + stage + lanes," and direct commits remain an accepted risk documented in the guideline (§2.10 / guideline trigger). The credential sweep's tracked-files enumeration provides a secondary, test-time safety net.

**Reconciliation:** to be reconciled with design.md §2.7 at architecture enrichment.

### 2.8 Gate exemption mechanism

**Decision:** No exemption mechanism for v1. The stray-write gate is fail-closed. If a durable artifact is misclassified as ephemeral (or vice versa), the fix is a manifest amendment (reviewed, versioned) plus a re-run — not a per-commit override. A future `--allow-ephemeral-write` flag with journaling is a v2 follow-up if operational pain emerges.

**Alternatives considered:** a per-commit `--force` flag (recreates the silent-failure mode the ruling forbids); an allowlist file (same problem, different location).

**Why:** R3 explicitly says "Do NOT silently gitignore `.agents/**/RESULTS/` — that would recreate the silent-failure mode in the other direction." An exemption flag is the same anti-pattern. Fail-closed with a manifest amendment path is the only shape consistent with the ruling.

**Risk accepted:** Operational friction during the transition window; mitigated by the migration sequencing (§3) closing the secret window first.

### 2.9 Janitor module location + registration lines

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[PENDING-INTERFACE-CONFIRM]` marker appears in this block's `BudgetEntry` constructor note and Risk-accepted line.)

**Decision:** The ephemeral janitor class lives in its OWN new module `scripts/maintenance/disk_class_budget_ephemeral.py` (or, if the sibling lane prefers, a section within the ephemeral commission's own maintenance module — the module name is the commission's choice; the sibling's `CLASS_KEYS`/`BUDGET_TABLE` is the registration point). It does NOT edit the sibling's `disk_class_budget.py`. The one-line registration, to be added by whoever merges second, is:

```
# In sibling's scripts/maintenance/disk_class_budget.py, CLASS_KEYS / BUDGET_TABLE extension:
BUDGET_TABLE.append(BudgetEntry(key="ephemeral", ...))  # ephemeral-split commission; see scripts/maintenance/disk_class_budget_ephemeral.py
```

The exact `BudgetEntry` constructor arguments are `[PENDING-INTERFACE-CONFIRM]` for the D4 protect-class vocabulary (the only remaining interface unknown); the sibling's `BudgetEntry` shape (`:117`) and `entry_for()` (`:267`) are the reference. The class consumes the sibling's `compute_ceiling_budget()` (`:1191`) and `select_by_bytes()` (`:1225`) for selection; reclamation uses `decide_reclaim_eligibility()` (`:1292`) with the sibling's OWNERSHIP vocabulary (live lane ownership from `wt.claim.*`/`wt.active.*` KV rows via `lane_ownerships_from_kv_rows()` `:1099`); liveness via `evaluate_liveness()` (`:880`); owner-completion events via `promote_outcome.is_terminal_event()` (`:101`).

**Requirements (from R6):** per-class size/age budget per `.ephemeral/<agent>/` subtree; NEVER delete a live lane's scratch (owner's lifecycle is the tap — reclaim on owner-completion events; periodic sweep is a pump bounded by budget); D4 protect class stands.

**Alternatives considered:** editing the sibling's `disk_class_budget.py` directly (violates "never touch sibling lane files"); authoring a second budget/velocity spec (violates POK integration-01-one-spec-one-truth).

**Why:** The one-line registration pattern keeps the two commissions' code separate and lets either merge first without a conflict on the sibling's file. The sibling's budget/velocity specs remain the ONE spec; this commission's class is an additional entry in their table, not a second table.

**Risk accepted:** If this commission merges first, the registration line has no target — mitigated by documenting the exact line and by the merge-order open question (OQ-2). The D4 protect-class vocabulary remains `[PENDING-INTERFACE-CONFIRM]`.

**Reconciliation:** to be reconciled with design.md §2.9 at architecture enrichment.

### 2.10 Observability line format

**Decision:** The redirect emits one structured log line per redirected write, at INFO level, in the existing journal style (consistent with the filesystem tool's scope-refusal logging pattern `daemon/tools/filesystem.py:1070-1082`):

```
ephemeral_redirect agent=<agent_id> tool=<write_file|edit_file> original=<relpath> target=<relpath> class=<class_id> manifest_version=<version>
```

No file NAMES or CONTENT are logged beyond the relative paths (consistent with the scope-refusal discipline "No file NAMES or CONTENT are logged" — here relative paths are operational necessity and are logged, but no content). The stray-write gate emits, on failure, one ERROR line naming the offending path and the manifest class:

```
stray_write_gate FAIL path=<relpath> class=<class_id> manifest_version=<version> reason=ephemeral-shaped-file-under-agents
```

**Alternatives considered:** silent redirect (violates observability); per-file debug logging (noise).

**Why:** One line per redirected write is the right granularity for audit without flooding. The gate's failure message is actionable (names path + class).

**Risk accepted:** None material.

### 2.11 Coverage boundary (which writers are in/out of scope)

**Decision:** IN scope for v1: `write_file`, `edit_file` (the two post-resolve sites in `daemon/tools/filesystem.py`). OUT of scope for v1: `doc_write` (`daemon/tools/doc_write.py`, relative-only, `_ALLOWLIST_PREFIXES`, `:88-135`), `comment_edit` (`comment_edit.py:129-146`), knowledge tools (tempdir `context_dir`), `view_write` (reports root). These carry their own seams and are deferred (see OQ-5). Bash is an accepted-risk escape hatch (R1): no path guard; the leak gate is the backstop.

**Alternatives considered:** covering all writers in v1 (scope creep, each has distinct seam semantics); covering none but bash (defeats the purpose).

**Why:** The two-site hook is the single path-resolution seam that covers the overwhelming majority of agent file writes. Extending to doc_write/comment_edit/knowledge/view_write requires per-writer changes with their own test surfaces; deferring keeps v1 shippable and the open question (OQ-5) explicit.

**Risk accepted:** An agent using `doc_write` to write an ephemeral-shaped file under `.agents/` bypasses the redirect; the stray-write gate catches it at commit time (fail-closed). Bash writes are likewise caught by the gate.

### 2.12 `.ephemeral/` root determination (per-checkout vs per-project)

**Decision:** `.ephemeral/` is per-checkout (i.e., relative to the project's `main_directory` / workdir), identical to `.agents/`. It is NOT shared across worktrees. Each worktree has its own `.ephemeral/`. The `.gitignore` rule is anchored at the repo root (`/.ephemeral/`) and applies to every worktree checkout.

**Alternatives considered:** per-project shared `.ephemeral/` (would cross worktree boundaries and break the "ephemeral is local to a lane" model); a global tempdir (loses the mirror structure and the read-through model).

**Why:** `.agents/` is already per-checkout and mirrored per-worktree; `.ephemeral/` must match. The shared-context loader's tempdir is a separate concern (session context, not project files).

**Risk accepted:** A lane's ephemeral artifacts do not survive worktree removal — that is the intended semantics (ephemeral). Durable artifacts are written to `.agents/` and committed.

**Reconciliation:** [design.md §2.12 does not exist — this row is self-contained] at architecture enrichment.

---

## 3. Sequencing reconciliation

The commission lists phases as: design → gates → router → credential-gate scope → janitor → docs/guideline → stage-only release. R7 orders migration as: (1) `.gitignore` + gates, (2) router + manifest, (3) prompt/doc updates, (4) credential-gate scope, (5) janitor.

**Single adopted spine: R7's order, with the commission's phase labels mapped onto it.**

Adopted sequence:

1. **Phase A — `.gitignore` + stray-write leak gate + canary test (R7 step 1).** Land the narrow anchored `.gitignore` rule, the stray-write gate script, and the canary test (`git status --porcelain` zero `.ephemeral/` entries) BEFORE anything else. This closes the secret window first: even a partially-rolled-out router cannot leak new writes because the gate fails the commit.
2. **Phase B — router + manifest (R7 step 2).** `daemon/services/ephemeral_router.py`, manifest at `.agents/shared/ephemeral-manifest.yaml`, hook at the two post-resolve sites (redirect before check_write), read-through + listing union, `WALK_ALLOWED_HIDDEN_DIRS` extension.
3. **Phase C — prompt/doc updates (R7 step 3, minimal).** The redirect preserves path habits, so updates are one-line notes only (D9 list): `agents/tester/rule.md:16`, `agents/tester/workflow.md:37`, `agents/giter/workflow.md:102`, `docs/runbooks/upgrade-drills.md:36`, `agents/developer/workflow.md:44-48`, `agents/planner/workflow.md:95`, `agents/planner/skills-template/plan-creation.md:20,38`, `agents/tester/skills-template/test-pack-execution.md:14,27,66`, `agents/doc-writer/workflow.md:16`, `.gitignore:68`. Plus the guideline (D5 template) — see Phase F.
4. **Phase D — credential-gate scope extension (R7 step 4).** Merge the SECOND enumeration — `ephemeral_files(repo_root)` under `(repo_root / ".ephemeral").rglob` — into `scan_tree(repo_root, …)` in **`daemon/services/credential_literal_scan.py`** (the classifier moves to the daemon module per M8/T4.1; the test imports it — design.md:1278); count ephemeral separately. No new detector (OQ-10). **[The pre-move form — the `REPO_ROOT/.ephemeral` rglob inside `tests/unit/test_credential_literal_scan.py` — is RETIRED by M8/T4.1: the test module no longer owns the enumeration.]**
5. **Phase E — janitor class (R7 step 5).** New module + one-line registration in the sibling's table; consumes sibling's budget/velocity/reclaim specs as ONE spec.
6. **Phase F — guideline.** `docs/guidelines/guideline-ephemeral-split.md` per D5 template (90 lines, fill every section IN ORDER; "a section with nothing to say says 'none'").
7. **Phase G — stage-only release (LAST phase).** Slot resolved AT PUSH TIME, never v0.32.26 (sibling's slot); tag verified absent immediately before creation; explicit refspec; never force-push. No promote (Emperor's nonce ceremony is separate and out of scope).

**Why R7's order over the commission's listed order:** The commission's order ("gates" before "router") is consistent with R7 step 1 before step 2, so there is no conflict — R7 simply makes the ordering rationale explicit ("close the secret window FIRST"). The only reordering is that credential-gate scope (commission step 4) and janitor (commission step 5) are confirmed as steps 4 and 5 of R7, and docs/guideline is step 3 (before credential-gate scope), which the commission's list also implies ("docs/guideline" after janitor in the commission list is a misreading — the commission lists "docs/guideline → stage-only release" as the tail, consistent with guideline landing before release). The adopted spine is R7's, which is stricter and closes the secret window first.

**Risk accepted:** A guideline written before the credential-gate scope extension (Phase F before Phase D in the commission's list) is avoided by adopting R7's order (Phase D before Phase F). The guideline documents the final state.

---

## 4. Open questions

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[PENDING-INVENTORY]` marker appears on the OQ-1/OQ-3/OQ-6 Marker lines below.)

Each: question / why open / what the plan assumes meanwhile / who answers / `[PENDING-*]` marker.

**OQ-1 — Inventory (wanderer).**
- Question: The full inventory of `.agents/` agent dirs, path classes, file counts, and sizes (the wanderer is producing this in parallel).
- Why open: Design is against known shapes; numbers and path classes must come from the wanderer report.
- Assumes meanwhile: The nine agent dirs listed in R4 (tester, shared, approver, reviewer, coder, tidier, project-skills, worker, devops, designer) plus whatever the inventory surfaces; manifest v1 ships with these and is amended when the inventory lands.
- Who answers: wanderer (read-only).
- Marker: `[PENDING-INVENTORY]`.

**OQ-2 — Sibling D4 protect-class vocabulary + merge order.**
- Question: (a) The exact D4 protect-class vocabulary (not surfaced by a constant-level grep of `disk_reclaim_eligibility.py`); (b) merge order between `feature/ephemeral-split` and `sonic/disk-auto-mgmt`.
- Why open: The sibling lane owns `scripts/maintenance/disk_class_budget.py` etc.; this commission must not touch their files; the protect-class vocabulary is the one remaining interface unknown.
- Assumes meanwhile: The janitor class is written against the documented `BudgetEntry` shape and the protect class is treated as "do not reclaim" by default; the registration line is documented but not applied until merge.
- Who answers: sibling lane (interface) + leader (merge order).
- Marker: `[PENDING-INTERFACE-CONFIRM]` (D4 vocabulary only).

**OQ-3 — `.agents/shared/planning/<feature>/evidence/` — ephemeral or durable?**
- Question: Some planning evidence is cited by plans (e.g. `phase0-t0607-results.md` in the exposure list). Is `evidence/` under a planning dir ephemeral or durable?
- Why open: The exposure file `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md` contained a secret; but planning evidence is also cited by plans as proof. Misclassification either leaks (if durable) or orphans citations (if ephemeral).
- Assumes meanwhile: Planning evidence is DURABLE by default (cited by plans); only bulk raw output (logs, junit, coverage, screenshots, scratch) is ephemeral. **[Corrected 2026-12-05 by the M4 correction — the served-set widening: the WHOLE `.agents/shared/planning/**` subtree is DURABLE in v1** (the `planning` live_views root has no `required_rel_subpath` and no `allowed_extensions` — `daemon/config.py:5594-5661` — and there is no `.ephemeral` fallback root, so nothing under the served root may be redirected). The screenshots/scratch sub-clause therefore applies only OUTSIDE the served `shared/planning/**` subtree. Accepted cost: 749 files / 19.22 MiB + 1,663 files / 48.90 MiB stay committed; the ~2.9 MiB of pixels is a sub-line, not the whole cost. A durable `receipts/` path class written BY INSTRUMENT (gate tooling) is the home for gate PASS/FAIL receipts whose subject may vanish (R2).
- Who answers: leader (with architect input).
- Marker: `[PENDING-INVENTORY]` (path class).

**OQ-4 — Repo-root legacy `RESULTS/` (3 committed files, 2026-06) disposition.**
- Question: The three committed files under repo-root `RESULTS/` (not ignored, `:68` `test-results/*` is different) — migrate, leave, or gitignore?
- Why open: R7 says NO HISTORY REWRITE and new writes only; the repo-root `RESULTS/` is a legacy location distinct from `.agents/tester/RESULTS/`.
- Assumes meanwhile: Leave them where they are (no history rewrite); new writes go to `.ephemeral/`; the stray-write gate does not cover repo-root `RESULTS/` (out of scope; a separate cleanup commission).
- Who answers: leader.
- Marker: none (recorded as assumption).

**OQ-5 — Whether `doc_write`/`comment_edit` coverage is in scope.**
- Question: Should the redirect cover `doc_write` (`daemon/tools/doc_write.py:88-135`), `comment_edit` (`comment_edit.py:129-146`), knowledge tools, and `view_write`?
- Why open: Each has its own seam; covering them is per-writer work with distinct test surfaces.
- Assumes meanwhile: OUT of scope for v1 (§2.11); the stray-write gate catches bypassed writes at commit time.
- Who answers: leader (scope decision) + architect (design).
- Marker: none (recorded as assumption).

**OQ-6 — Default retention budgets for `.ephemeral/<agent>/` subtrees.**
- Question: What size/age budget per `.ephemeral/<agent>/` subtree?
- Why open: The sibling's policy source (`agents/ari/skills-template/resource-threshold-response.md` v1.3.0) is the ONE spec; this commission does not author a second budget.
- Assumes meanwhile: The janitor class registers with placeholder budgets taken from the sibling's table for the closest analogous class, marked `[PENDING-INVENTORY]`/`[PENDING-INTERFACE-CONFIRM]`; final values come from the sibling's table.
- Who answers: sibling lane (table) + leader (budget ruling).
- Marker: `[PENDING-INVENTORY]`.

**OQ-7 — `.ephemeral/` in worktrees vs main checkout.**
- Question: Is `.ephemeral/` per-worktree or per-project (shared across worktrees)?
- Why open: Affects read-through and the janitor's ownership model.
- Assumes meanwhile: Per-checkout (§2.12), identical to `.agents/`.
- Who answers: leader.
- Marker: none (recorded as assumption; reconciliation noted).

**OQ-8 — Whether a write-time daemon credential detector is a follow-up.**
- Question: The credential sweep is test-time only (no daemon hook). Should there be a daemon-side write-time detector for ephemeral paths?
- Why open: R5's "write-time detection on ephemeral paths" option; the sweep has no daemon hook, no schedule, no boot pass, no commit hook.
- Assumes meanwhile: Out of scope for v1; the sweep's merged enumeration (Phase D) covers ephemeral files at test time; a daemon-side detector is a separate commission if operational pain emerges.
- Who answers: leader.
- Marker: none (recorded as assumption).

**OQ-9 — Gate wiring authority (giter Close Gate prompt amendment timing).**
- Question: When is the giter Close Gate prompt (`agents/giter/workflow.md:102`) amended to invoke the stray-write gate — in this commission or a follow-up?
- Why open: Amending agent prompt files is a prompt-versioning change (DB-versioned, HUMAN-SESSION-ONLY approval lane); wave 1 forbids prompt edits.
- Assumes meanwhile: The gate script is created in this commission; the prompt amendment is a separate, later prompt-version (not in wave 1). The gate is also wired into `stage.sh` and lane-run scripts in this commission, so coverage exists without the prompt amendment.
- Who answers: leader (prompt-version approval).
- Marker: none (recorded as assumption).

**OQ-10 — Credential sweep: new detector vs extension.**
- Question: The main detector keys on the dev TOKEN; the second net on pinned digests. Scanning ephemeral files for arbitrary live DSNs would be a NEW detector, not an extension. Is that in scope?
- Why open: R5 says "do NOT duplicate it"; the extension seam is enumeration-based.
- Assumes meanwhile: Extension only (merged enumeration). No new detector in v1.
- Who answers: leader.
- Marker: none (recorded as assumption).

---

> **⚠ RECEIPTS-PATH MARKER for §4 above (leader ruling A6, 2026-12-05).**
>
> The **OQ-3** row above states: "A durable `receipts/` path class written BY INSTRUMENT (gate tooling) is the home for gate PASS/FAIL receipts whose subject may vanish (R2)." The **interim posture of OQ-3 itself stands** (planning evidence is durable by default; the disposition is recorded in §2C), but the **`receipts/` path class named in that sentence is SUPERSEDED by A6**: **NO NEW PATH CLASS** — the durable receipt class is the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB), with `RESULTS/` split **BY SHAPE** (direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral). "BY INSTRUMENT" survives; the separate `receipts/` directory does not.
>
> **Governing text:** §2B (A6) · §2C (design Q-E → RESOLVED-PARTIALLY; test-strategy A-1 → RESOLVED) · §2B.8 · §2F · design.md §1.6 + design.md Folding record.

## 5. Assumptions

Each labelled (verified / assumed / estimate).

| # | Assumption | Label | Source |
|---|---|---|---|
| A1 | Tracked tree 15,921 files / 318.54 MiB; `.agents/` 5,756 / 143.60 MiB (45%); tester 3,385 / 89.59 MiB; shared 2,219 / 52.59 MiB; ≈3,900 files / ≈115 MiB candidate-ephemeral | verified (Emperor-measured) | Emperor measurement at `5a4fc688b` |
| A2 | `.ephemeral/` is invisible to the credential sweep BY CONSTRUCTION (untracked/ignored files never influence the verdict) | verified | `tests/unit/test_credential_literal_scan.py:15-18` |
| A3 | The shared-context loader (`list_context`/`read_context`) reads `{tempdir}/ensemble/context/{context_key}/`, NOT `.agents/shared/` | verified | `daemon/services/context_tools.py:24-40` |
| A4 | No commit-time machinery exists in-repo (no hooks, no pre-commit, no workflows) | verified | D4 (root `.gitignore` inspection; no `.githooks/`/`.pre-commit-config.yaml`/`.github/workflows/`) |
| A5 | The write-path redirect can only be guaranteed at the two post-resolve sites (`write_file`, `edit_file`) | verified | D1 (seam analysis) |
| A6 | Bash is an accepted-risk escape hatch with no path guard | verified | `daemon/tools/bash.py:1506-1524`; `prompt_artifacts.py:53-58` |
| A7 | The sibling lane's interface (budget/velocity/reclaim/inflight/owner-completion) is as documented in D8 | verified (read-only object reads) | sibling branch `sonic/disk-auto-mgmt` @ `d50e47a2`/`c6b45f6f` |
| A8 | The D4 protect-class vocabulary is not surfaced by a constant-level grep | verified (grep returned nothing) | sibling `disk_reclaim_eligibility.py` |
| A9 | Manifest v1 ships with the nine agent dirs listed in R4 plus inventory additions | assumed | OQ-1 |
| A10 | Default retention budgets for `.ephemeral/<agent>/` subtrees are taken from the sibling's table | assumed | OQ-6 |
| A11 | The stray-write gate is wired into the giter Close Gate (not a native hook) | assumed (no hook machinery exists) | D4 |
| A12 | `.ephemeral/` is per-checkout | assumed | §2.12 |
| A13 | Steady-state tracked-tree shrinkage of ~36% over N releases | estimate | derived from A1; labelled ESTIMATE per R8 |
| A14 | The credential-history purge is a separate, pending decision | assumed | R7 (explicitly out of scope) |

---

## 6. Verification commands (R8)

**Before (at `5a4fc688b`):**

```
git -C /home/nea/ensemble-src ls-tree -r -l HEAD | awk '{s+=$4; n++} END {print n, s}'
git -C /home/nea/ensemble-src ls-tree -r -l HEAD -- .agents/ | awk '{s+=$4; n++} END {print n, s}'
```

**After (behavioural proof — new writes):**

```
# simulated agent session writes to canonical .agents/tester/RESULTS/... paths
# must land under .ephemeral/tester/RESULTS/...
git -C <worktree> status --porcelain | grep '\.ephemeral/'   # must be empty
git -C <worktree> ls-files -- .ephemeral                      # must be empty
git -C <worktree> check-ignore -v .ephemeral/foo              # must name the anchored rule
```

**Canary test (stray-write gate):**

```
# a NEW ephemeral-shaped file under .agents/ must FAIL the commit loudly
# with an actionable message naming path + class
```

**Narrowness check (no durable `.agents/` path accidentally captured):**

```
# the .gitignore rule must not match any path under .agents/ that is
# classified durable by the manifest
```

---

## 7. Source-of-truth pointers

- Emperor requirement: verbatim in commission brief (§0 above).
- R1–R8 leader rulings: commission brief "LEADER RULINGS".
- Research digest D1–D10: commission brief "RESEARCH DIGEST".
- Sibling interface: `sonic/disk-auto-mgmt` branch @ `d50e47a2`/`c6b45f6f` (read-only object reads).
- Guideline template: `docs/guidelines/TEMPLATE.md` (90 lines).
- Plan contract: blueprint `plan-contract-conventions`; `agents/planner/skills-template/plan-creation.md` v1.2.0.
- POK: `integration-01-one-spec-one-truth`; `plan-body-ledger-agreement`; `release-01-bump-tag-then-stage-order`; `release-02-fetch-tag-clobber-two-locals`; `executor-family-03`.
- This decisions doc is the ledger; `design.md` (architect enrichment) consumes it; the reviewer and approver gate on both.

---

*End of decisions.md — wave 1, decisions planner. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — append-only continuation)

> **Placement note.** §1–§7 above are unchanged — the commission's append-only rule forbids editing earlier sections. This block is appended at the end of the file and is positioned as **§2A** semantically: it adjudicates the §2.x entries. Where a row below says a §2.x entry is "SUPERSEDED", the earlier entry is NOT deleted; it stands as the original ledger text, and this row is the later adjudication that governs.

**Source adjudicated:** `design.md` (965 lines) at `.agents/shared/planning/ephemeral-split/design.md`, reconciliation table at design.md lines ~12-33, authored by the design planner 2026-12-05.
**Companion artifacts in the same planning dir:** `plan-overview.md` (Phase 0–7), `inventory.md`, `research-findings.md`.

---

## 2A. Divergences raised by design.md (D-1…D-7) — ledger interim postures

### 2A.1 The seven divergences

| D-x | What design.md proposes | The evidence design.md cites | **Ledger posture** | Reasoning | Effect on earlier §2.x entries |
|---|---|---|---|---|---|
| **D-1** | **Router module path** = `daemon/services/ephemeral_router.py` — the SAME path the ledger names | The path-policy family already lives in services: `daemon/tools/filesystem.py:32` imports `daemon.services.workspace_guard`; splitting path policy across packages would fork it. The commission's alternative (`daemon/tools/_ephemeral_router.py`) has a tool-private precedent (`daemon/tools/_edit_engine.py`) but that precedent is an *edit engine*, not a path-policy module. | **ADOPT design.md's position** | Convergent — design.md and the ledger name the same module. No conflict to resolve; recorded so the reviewer sees the question was considered and closed. | §2.4's module path **STANDS** unchanged. |
| **D-2** | **Router public entry point** = `route_write_path(path: Path, *, agent_id: str \| None = None) -> RouteDecision` with `RouteDecision(original, target, redirected, class_id, manifest_version, reason)`; supporting API `classify_path()` · `shadow_read_path()` · `merge_listing()` · `load_manifest()`. The signature takes **no** manifest parameter. | A routing decision is not just a path: it must carry the class id, the original path, the target path, and whether a redirect happened — the tool result and the log line both need them. A bare `Path` return forces the caller to re-derive them. `RouteDecision` exists so that one call yields both the new path and the provenance of the decision — the tool result line (§2.4) and the structured log line (§2.4) are rendered from the same object, so they can never disagree. | **ADOPT design.md's position** | The ledger's own §2.10 observability contract requires exactly the fields `RouteDecision` carries: original, target, class, manifest_version, plus a redirect flag. A bare `Path` return would push that re-derivation onto every call site and re-open the "two renderings of one fact can drift" hazard — the same class of defect POK `integration-01-one-spec-one-truth` exists to prevent. Dropping the explicit `manifest` argument is also required by D-3 (the manifest is discovered from the anchor and cached per root, not passed by the caller). | §2.4's function names `resolve_ephemeral_path()` / `is_ephemeral_class()` are **SUPERSEDED by this row** (see N-1). §2.4's module path, "pure function" framing, and kill-switch posture (as amended by D-3/D-7) STAND. |
| **D-3** | **Manifest cache** = keyed by **root**, invalidated by the manifest's `(mtime, size)`; one `stat` per call; the manifest is discovered from the `.agents` anchor; a manifest amendment takes effect **without a daemon restart**. Asymmetric degradation: manifest missing/unparseable ⇒ **redirect degrades to a no-op**, **gate degrades to REFUSAL**. | The manifest is per-checkout (§2.12): the daemon serves the main checkout *and* worktrees, so a single global cache would classify a worktree path with the main checkout's vocabulary. One `stat` per write is negligible; a restart-gated vocabulary edit is a real operational tax. | **ADOPT design.md's position** | The ledger's "one process-wide cache" is a **defect, not a trade-off** — it is wrong for a multi-checkout daemon, which is exactly this daemon. The `(mtime, size)` invalidation deletes the ledger's accepted tax at the price of one stat per write. The asymmetric degradation is adopted with it because it is the correct failure posture per role: the router is a convenience and must not block writes; the gate is a guard and must not declare "clean" without a vocabulary. | §2.4's "one process-wide cache" and its accepted risk ("cached manifest means a manifest edit requires a daemon restart — acceptable for v1") are **SUPERSEDED by this row**. |
| **D-4** | **Authoritative commit-time surface** = the **daemon bash-seam commit-intent guard** (`daemon/tools/_git_commit_guard.py`, pure intent detection + I/O check in `daemon/services/ephemeral_leak_gate.py`) is authoritative at the **COMMIT** moment; the **`stage.sh` pre-stage refusal leg (`exit 78`)** is authoritative at the **RELEASE**; the giter Close Gate G2 amendment is a **detector that runs after the merge**; the pack-level sweep is lane-time; the credential sweep is the value-level net. | The Close Gate runs *after* merge+push (`agents/giter/workflow.md:191-192` landing order; landing at `:97`), and its G2 leg only demands a CLEAN tree (`agents/giter/workflow.md:102`). It can refuse the *close* (leaving the worktree) but cannot prevent the commit nor the merge. No commit-time machinery exists (no `.githooks/`, no `.pre-commit-config.yaml`, no `.github/workflows/`, no `core.hooksPath`). `stage.sh` assembles `agents/`, `frontend/dist/frontend/browser`, `plugins/`, `docs/guidelines/` and the tool-usage artifacts (`scripts/upgrade/stage.sh:630-641`); `.agents/` "is a different subtree from the release payload" (`stage.sh:487`) — a payload scan would never see a `.agents/` leak, but a **repo-tree** scan at stage time can. Intent detection must be structural over **execution positions**, never a raw substring match, per the documented 2026-11-18 triple outage in `daemon/tools/_systemctl_guard.py`; the scanner it would reuse is currently private (`_scan_segments`, `_scan`, `_read_dollar`, `_read_backtick`; `__all__` at `:180-196` exports only the predicates). Fail-closed: a check that cannot run ⇒ refusal **when the index contains any path under `.agents/`**, otherwise the commit proceeds with a WARNING line. | **ADOPT design.md's position** | **The ledger's §2.7 was factually wrong.** It cited the Close Gate's G2 text (`:102`) but never read the landing order (`:191-192`); naming a surface that runs *after* the merge "authoritative" for a commit-time gate would have been a false assurance in a plan whose entire purpose is closing a secret window. Design.md's shape is also strictly stronger on the bash escape hatch: the ledger acknowledged bash bypasses the router and leaned on "the leak gate" as backstop, but the ledger's gate could only fire after the merge — the commit itself was ungated. The bash-seam guard closes the commit moment; the stage-time leg catches what the daemon does not observe. | §2.7's "authoritative surface = giter Close Gate" is **SUPERSEDED by this row**. The Close Gate remains in the coverage matrix as a lane/landing **refusal (detector)**, not as the preventer. §2.7's "no exemption mechanism" ruling (§2.8) is unaffected. |
| **D-5** | **The manifest ships in Phase A** (plan Phase 1), together with the gates — not Phase B | The stray-write gate classifies with the manifest; without it, the gate in Phase A cannot classify anything and would have to refuse every commit. R7 step 1 is "`.gitignore` + gates" — the manifest is part of the gates. | **ADOPT design.md's position** | This is a **logical defect in the ledger's §3 spine**: Phase A as the ledger wrote it ("`.gitignore` + stray-write leak gate + canary test") is unimplementable without the manifest, and its failure mode is the worst possible one — a gate that cannot classify refuses every commit carrying a result document, i.e. the tree becomes uncommittable (the same coupling D-7 identifies). `plan-overview.md`'s own T1.3 already declares "Depends: T1.1, manifest schema (T2.1)": the plan's dependency declaration already required the vocabulary before the gate enforces; D-5 makes that dependency real instead of cross-phase. | §3's adopted spine is **SUPERSEDED by this row**: Phase A = `.gitignore` rule + **manifest v1** + classifier + leak-gate core + checker/pack + bash commit-intent guard; Phase B = router + the two hooks + read-side + the instruments' receipt write-site relocation. |
| **D-6** | **Read-through rule = shadow by PRESENCE** — if the mirrored file exists, it shadows the committed file, **regardless of class**; listing = union with a trailing `+` marker on shadowed entries; a direct `.ephemeral/...` read is unchanged (no anchor ⇒ no mirror lookup) | One rule, no second classification pass, and it matches the agent's mental model ("I wrote there, I read there"). It also handles the case where a path was durable at write time and is later reclassified. | **ADOPT design.md's position** | Shadow-by-presence is strictly simpler and strictly more robust. Shadow-by-class requires the read path to run the classifier a **second** time (two classification passes, two possible answers) and breaks when a class is amended between write and read — and the ledger's own §2.3 established that class amendments are *expected* (reviewed, versioned, `manifest_version` in every log line). The class-shadowed rule therefore had a known failure mode that the presence rule does not have. | §2.5's shadow rule ("ephemeral copy first, else the committed file") is **SUPERSEDED by this row** for the *shadow predicate*. §2.5's union semantics for `list_directory`, the shadow marking, and §2.6's `WALK_ALLOWED_HIDDEN_DIRS` extension STAND (design.md concurs). |
| **D-7** | **The kill-switch couples two behaviours**: `ENSEMBLE_EPHEMERAL_REDIRECT=0` disables the redirect **AND downgrades the stray-write gate to report-only** (WARN, never refuses) | With the redirect off, every ephemeral-class write lands back under `.agents/` → an enforcing gate would refuse **every** commit that carries a result document → the tree becomes uncommittable. One flag, two coupled behaviours, documented together (§9). | **ADOPT design.md's position** | The ledger's §2.4 kill-switch was a **footgun**: read together with §2.8's "no exemption mechanism" and a fail-closed gate, the switch could not be used without making the tree uncommittable — i.e. the operator's emergency control was unusable in the emergency. The flag is an operator-level, **journalled** acknowledgement of the risk (a WARN line per violation — never a silent skip), not a per-commit bypass; design.md §3.5 preserves the ledger's no-exemption ruling intact. | §2.4's kill-switch wording ("gates the redirect only") is **SUPERSEDED by this row**, and §2.8's "no exemption mechanism" must now be read WITH it: there is still **no per-commit exemption**; the only downgrade is the operator-level flag, and it downgrades both behaviours together. |

### 2A.2 Additional adoptions carried by design.md (refinements of ledger entries, not new divergences)

These are adopted as written because they are strictly refinements of ledger positions that the ledger left under-specified. They are recorded so the reviewer sees them as decisions, not as silent drift.

| # | Adopted refinement | Where it binds the ledger |
|---|---|---|
| **R-a** | The redirect must be applied at **resolve time** (not merely before the commit), so the edit engine's read → apply → CAS commit → rollback all operate on the mirrored path; the mirror is **seeded** atomically from the committed original's bytes (reusing `_atomic_write_bytes`, `daemon/tools/filesystem.py:1819`) and the committed original stays **byte-identical**. | Refines §2.2's "copy-on-write into `.ephemeral/`" — same outcome, precise mechanism. Convergent with design.md's Q-F interim posture ("seed atomically, then edit the mirror"). |
| **R-b** | The lock is taken on the **mirrored** path because the redirect precedes the lock (`write_file` locks at `:1997`; `edit_file` at `:2490`); the atomic writers' temp file therefore lands inside the git-ignored tree. | Extends §2.4's "shared substrate" note with the ordering consequence the ledger did not state. |
| **R-c** | The tool result itself names the redirect: `[ephemeral] .agents/... → .ephemeral/...  (class=…, manifest=…)`, and for `edit_file` the redirect rides as a structured field (`redirect: {from, to, class, manifest_version}`). | Extends §2.10: the ledger specified only the daemon log line; design.md adds the agent-visible result line, rendered from the same `RouteDecision` object. |
| **R-d** | Manifest precedence: most-specific wins; **unmatched ⇒ durable**; fail-loud on unparseable YAML / duplicate id / invalid glob / a pattern not rooted at `.agents/` / an ambiguous durability tie / a pattern that would match the manifest's own path; the manifest is **self-excluding** and falls through to durable. | Fills in §2.3's "the manifest IS the vocabulary" with the match semantics §2.3 did not specify. |
| **R-e** | **Coverage boundary is confirmed** — in scope: `write_file`, `edit_file`; out: `doc_write`, `comment_edit`, `knowledge_tools`, `view_write`; bash = accepted-risk escape hatch. design.md adds the reasoning that `comment_edit` is extension-scoped (`.py/.js/.jsx/.ts/.tsx/.java` + `daemon/`) and therefore *cannot* target a `.md` result doc at all. | Confirms §2.11 unchanged; strengthens the OQ-5 interim posture. |

### 2A.3 Naming reconciliation — N-1 (router API names)

**Decision: ADOPT design.md's names.** The canonical router API is:

```
route_write_path(path: Path, *, agent_id: str | None = None) -> RouteDecision
classify_path(path: Path) -> PathClass
shadow_read_path(path: Path) -> Path | None
merge_listing(dir_path: Path) -> list[ListingEntry]
load_manifest(root: Path) -> Manifest
```

with `RouteDecision(original: Path, target: Path, redirected: bool, class_id: str | None, manifest_version: str, reason: str)`.

**Alternatives considered:** keep the ledger's `resolve_ephemeral_path(path, manifest) -> Path` + `is_ephemeral_class(path, manifest) -> bool`; adopt a third naming.

**Why:** design.md's names are adopted because the **test strategy** (`test-strategy.md`, design.md §10) and the **guideline** (design.md §3.3 message text, §9.3 enablement steps) will pin exact identifiers, and the guideline is a shipped artifact. One name set across design.md / plan-overview.md / test-strategy.md / the guideline removes the translation step that is the usual source of a name drift. The `RouteDecision` name also encodes the ledger's §2.10 observability contract (original / target / class / manifest_version / redirected) directly in the type, so the log line and the tool result line cannot disagree.

**Effect:** §2.4's names `resolve_ephemeral_path()` / `is_ephemeral_class()` are **retired** (superseded by D-2 and by this row). The module path `daemon/services/ephemeral_router.py` is unchanged (D-1).

**Risk accepted:** the retired names survive in the §2.4 prose above; a reader of §2.4 alone would use the retired names. Mitigated by this row being the later adjudication (the placement note at the head of this addendum) and by the plan-overview task text being updated at Phase 0 before any code names are pinned.

### 2A.4 Phase-naming reconciliation — P-1 (canonical Phase 0–7, letters as aliases)

**Decision: the canonical phase vocabulary is `plan-overview.md`'s Phase 0–7.** `design.md`'s letters are **aliases**, usable as shorthand, never as the canonical reference.

| design.md letter | Canonical phase | Title (plan-overview.md §5) |
|---|---|---|
| A | **Phase 1** | `.gitignore` backstop + stray-write leak gate + gitignore-proof gate (secret window closes FIRST) — **+ manifest v1 (D-5)** |
| B | **Phase 2** | Manifest + write-time router + read-through/listing + walker allowlist |
| C | **Phase 3** | Prompt/doc one-line notes + guideline |
| D | **Phase 4** | Credential-gate scope extension |
| E | **Phase 5** | Janitor class module + sibling integration contract |
| — | **Phase 0** | Design freeze + inventory ingest (**no letter alias** in design.md §7.1) |
| — | **Phase 6** | Test packs + mutation proofs (**no letter alias** in design.md §7.1) |
| G | **Phase 7** | Stage-only release |

design.md §7.1's table has **no "F" row** — the guideline is folded into step (3) = C = Phase 3.

**Why:** the plan-overview is the approver-gated artifact; a second phase vocabulary creates a translation step, and POK `plan-body-ledger-agreement` is precisely the hazard — two vocabularies for one phase list is how a ledger and a body end up gating on different predicates. Letters remain as shorthand because design.md reads better with them, but every cross-document reference (test strategy, guideline, pack registration, reviewer checklist) must use **Phase N**.

**Risk accepted:** design.md's prose keeps the letters; a reader cross-walking the two documents must consult this table. Mitigated by the table above being the single mapping.

### 2A.5 Janitor naming + registration form — N-2 (materially corrects the ledger's illustrative line)

**Decision: ADOPT design.md's module name and registration form.**

- Module: `scripts/maintenance/disk_class_ephemeral.py` (design.md §5.1) — the sibling's family is `disk_<facet>.py` (`disk_class_budget.py`, `disk_velocity.py`, `disk_reclaim_eligibility.py`, `disk_inflight_detector.py`), so the family is legible at a glance. The ledger's §2.9 example name `disk_class_budget_ephemeral.py` is **retired** (the ledger explicitly left the name to the commission).
- Registration must be an **insertion into the `BUDGET_TABLE` literal** (the list starts at `:171`, closes at `:257`), **not** a post-hoc `BUDGET_TABLE.append(...)`: `BUDGET_TABLE_BY_KEY` is derived at import time (`:261-264`), so a later append would be **invisible to `entry_for()`** (`:267-268`). The ledger's §2.9 illustrative one-liner was materially wrong on this point and is superseded.
- Executor-family declaration: `scripts/maintenance/disk_class_ephemeral.py` goes in `executor_family_paths()` (`:99-124`) and **not** in `executor_family_exec_paths()` (`:167-173`) — the module is a `.py` with mode 100644, and the sibling's `disk_inflight_detector.py` is the exact precedent.
- Stamp re-pin: mandatory, because the family grew — `scripts/bump-pipeline-floor.sh <sha>`, ONE sha → floor + REV pair, at MERGE time (= the BL-3 Phase-7 floor-bump — both stamps = the MERGE commit sha; this line is CORRECT under the split), no fetch (POK `executor-family-03`); the census is STRICT ("every regular file under that directory must be a declared member, with NO non-shipped allow-list", `scripts/upgrade/executor_family.sh:141-143`).
- **Merge conflict declared in advance:** the sibling's diff adds five members to the *same* `executor_family_paths()` heredoc (`executor_family.sh:114-122` and `:175`); our line lands in the same list ⇒ **a merge conflict there is EXPECTED, not a surprise**; the merge-second lane resolves it by adding both sets and re-pinning the stamp **once**.
- **Stamp-value reconciliation detail:** design.md §5.5 (3) cites the current value `PIPELINE_SCRIPTS_REV=b2cd4cb17bf282d9b7f31e82f7be43be9efee5d8` (`scripts/upgrade/lib.sh:104`) — that is our base's value; the commission digest D8 records the sibling branch's bump (`lib.sh:102-105` → `615ebae2…`). Both are true of different trees. The re-pin target is whatever is current **at merge time**, after both sets are merged — not either of these literals.

**Alternatives considered:** keep the ledger's module name; keep the ledger's `append` form.
**Why:** the ledger left the name open; the family naming and the import-time derivation of `BUDGET_TABLE_BY_KEY` are facts, not preferences.
**Risk accepted:** the registration block is written but not applied by this commission (the sibling's files are never touched) — merge order is OQ-2.

### 2A.6 OQ-11 — addendum to the open-questions list (§4)

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[PENDING-INTERFACE-CONFIRM]` marker appears on this entry's Marker line.)

**OQ-11 — The sibling's `BudgetEntry` has no age field and no per-subtree (sub-unit) field.**

- **Question.** R6 requires a per-class size/**age** budget **per `.ephemeral/<agent>/` subtree**. The sibling's `BudgetEntry` (`class_key`, `measured_bytes`, `byte_budget`, `measured_label`, `guard`, `needs`, `provenance`, `measured`; `scripts/maintenance/disk_class_budget.py:117-135`) expresses **one class → one byte budget**, and the sibling's model selects on BYTES with percentages as ceilings only (`disk_class_budget.py:20-22`, `:42`; same wording `disk_reclaim_eligibility.py:72-75`). The granularity R6 asks for is a granularity the sibling's row shape cannot express.
- **Why it is open.** How a class with sub-units is represented in the sibling's table is the sibling lane's call, not ours; the sibling must not be forced into a second spec (POK `integration-01-one-spec-one-truth`).
- **Interim posture (adopted).**
  1. **One** class row for the ephemeral class in the sibling's table (`class_key="ephemeral-agent-artifacts"`), inserted into the `BUDGET_TABLE` literal per N-2.
  2. The **per-subtree size/age allocation lives in OUR module** (`scripts/maintenance/disk_class_ephemeral.py`), expressed against the sibling's **existing** age signal (`max_descendant_mtime`, `scripts/maintenance/disk_reclaim_eligibility.py:172`, with the rule "Root mtimes are CLOBBERED: activity is measured by btime / the maximum DESCENDANT mtime, never by the root's own mtime", `:82-83`). The allocation rule is a reviewed artifact of this commission and the class row's `provenance` names it.
  3. The class row is recorded **HONESTLY as unmeasured**: `measured_bytes=None` → `measured=False` + `measured_label=UNMEASURED` (`:130-134`), matching the sibling's own precedent for an unmeasured class (`:250-256` — "recorded HONESTLY as UNMEASURED; budget not yet defined; needs class ruling before enforcement"); `byte_budget=0` until the sibling's policy table supplies a value — which under the sibling's semantics means "any bytes are over budget", and that is the honest posture for an unmeasured class.
  4. **Fail-closed:** any candidate whose class is not explicitly reclaimable is **not** reclaimed; the D4 protect class stands and an unrecognised class is treated as protected.
  5. Our module computes **no** rate, window, or horizon of its own — it consumes `evaluate_velocity()` (`disk_velocity.py:797`) and the sibling's `compute_ceiling_budget()` (`:1191`) / `select_by_bytes()` (`:1225`) / `decide_reclaim_eligibility()` (`:1292`).
- **Who answers.** **Sibling lane** — how a class with sub-units is represented; whether our class registers its own roots so its candidates are `REGISTRATION_EXACT_REGISTERED` rather than `REGISTRATION_DESCENDANT` (the sibling's default rule refuses descendants of registered paths, `disk_reclaim_eligibility.py:183-199`). **Architect** — whether the per-subtree allocation rule belongs in our module (as adopted) or must be expressed inside the sibling's table. **Leader** — the D4 protect-class vocabulary, which remains the single outstanding `[PENDING-INTERFACE-CONFIRM]` item.
- **Marker:** `[PENDING-INTERFACE-CONFIRM]`.

### 2A.7 Design.md's own open questions (recorded, not adjudicated here)

design.md §11.2 raises Q-A…Q-I. They do not conflict with any ledger row and are owned elsewhere; recorded here so the ledger and the design are known to hold the same open set. Ledger-side note on the two that touch ledger entries: **Q-F** (seed vs refuse on edit-of-committed) is convergent with §2.2/R-a; **Q-E** (durable receipts path name `.agents/<agent>/receipts/**`) is leader-owned and consistent with §2.3's `durable-receipts` class. **Q-G** (repo-local git hook as optional hardening) is **not adopted in v1** — consistent with the ledger's "no new repo infrastructure class" stance; the daemon-side guard + the giter pre-merge leg are the v1 answer (the stage-time sweep in `stage.sh` is a NAMED FOLLOW-UP, not a v1 leg — §2O B4).

---

### 2A.8 Net effect on the ledger (summary for the reviewer)

| Ledger entry | Post-adjudication status |
|---|---|
| §1 R1–R8 ruling ledger | **UNCHANGED** — no leader ruling was overturned by design.md; R4's premise correction (§1 R4 row, MODIFIED) is independently confirmed by design.md §2.6.4. |
| §2.1 hook ordering (redirect before `check_write`) | **STANDS**, strengthened by design.md §2.3.1's structural-disjointness proof (manifest patterns rooted at `.agents/` can never match a prompt artifact under `agents/<name>/`). |
| §2.2 edit-of-tracked-ephemeral-shaped file | **STANDS**, refined by R-a (resolve-time redirect + atomic seeding). |
| §2.3 manifest location + schema | **STANDS**, refined by R-d (match semantics, precedence, fail-loud, self-exclusion). |
| §2.4 router module + function | **PARTLY SUPERSEDED** — module path stands (D-1); function names retired (D-2, N-1); cache posture superseded (D-3); kill-switch wording superseded (D-7). |
| §2.5 read-through + listing union | **PARTLY SUPERSEDED** — shadow predicate superseded (D-6); union semantics and shadow marking STAND. |
| §2.6 `WALK_ALLOWED_HIDDEN_DIRS` extension | **STANDS** (design.md concurs). Walk-root union is design.md Q-D, architect-owned. |
| §2.7 stray-write gate surfaces | **SUPERSEDED** by D-4 (bash-seam commit-intent guard + `stage.sh` exit-78; Close Gate demoted to detector). |
| §2.8 gate exemption mechanism | **STANDS**, now read together with D-7 (no per-commit exemption; one operator-level flag). |
| §2.9 janitor module + registration | **SUPERSEDED** by N-2 and OQ-11 (module name, insertion-into-literal form, executor-family declaration, stamp re-pin, per-subtree allocation in our module). |
| §2.10 observability line format | **STANDS**, extended by R-c (agent-visible `[ephemeral]` result line). |
| §2.11 coverage boundary | **STANDS**, strengthened by R-e. |
| §2.12 `.ephemeral/` root determination | **STANDS** — design.md §2.2 derives the root from the path's `.agents` anchor (per-checkout by construction, no configuration), which is the same posture stated more precisely. |
| §3 sequencing spine | **SUPERSEDED by D-5** — manifest v1 moves into Phase A. |
| §4 open questions OQ-1…OQ-10 | **UNCHANGED**; **OQ-11 added** (§2A.6). |
| §5 assumptions A1–A14 | **UNCHANGED**; A9 (manifest ships with the nine known agent dirs) is now qualified by D-5's Phase-A landing and by design.md's §4.4 I-1…I-8 inventory markers. |
| §6 verification commands | **UNCHANGED**; design.md §8 supplies the same commands in receipt form plus the `git show --stat` diff-shrink receipt and the L1–L8 gate legs. |
| §7 source-of-truth pointers | **UNCHANGED**; `design.md` and `plan-overview.md` added as siblings of this ledger. |

---

*Addendum appended 2026-12-05 by the decisions planner (continuation turn). Sections §1–§7 above are unchanged; this addendum adjudicates design.md's D-1…D-7 divergences and adds N-1, N-2, P-1 and OQ-11. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — leader fold)

> **Placement note.** §1–§7, §2A (the design.md divergence block) and the citation-erratum markers are unchanged. This block is appended at the end of the file and is positioned as **§2B–§2E** semantically: it folds the leader's superseding rulings (2026-12-05) and the landed inventory into the ledger. Where a row below says a prior entry is "SUPERSEDED", the earlier entry stands as the original ledger text and this row is the later adjudication that governs (the §2A.8 net-effect-table pattern, extended to §2B.7).

**Source adjudicated:** the leader's fold (rulings A1–A6, superseding rulings R1'–R8', corrections C1–C2) delivered 2026-12-05, plus the wanderer's inventory report (measured 2026-12-05T12:28Z–12:56Z). Companion docs: `design.md` (965 lines), `plan-overview.md` (Phase 0–7), `test-strategy.md` (§1–§9), `guideline-plan.md` (§1–§10), `prompt-notes.md` (16 entries), `research-findings.md`, `inventory.md` (pending on disk — the design worker is rewriting it this minute; the reconciled facts below are taken from the leader's rulings, which are authoritative).

---

## 2B. Superseding rulings (leader, 2026-12-05)

Twelve rulings plus two corrections. Each row: Ruling | What the leader ruled | What it REPLACES in this ledger (cite the section it supersedes) | Which docs carry it | Net effect.

| # | Ruling | What the leader ruled | What it REPLACES in this ledger | Which docs carry it | Net effect |
|---|---|---|---|---|---|
| **R2'** | Classification + fail-safe (B1) | Classes `durable \| ephemeral`; most-specific-wins; **project override over daemon default**; **UNMATCHED → DURABLE** (fail-safe: an unknown artifact stays committed rather than vanishing — churn is recoverable, a lost artifact of record is not). **TWO MANIFEST LAYERS**: a DAEMON-SHIPPED DEFAULT manifest (every project gets sensible behaviour with no per-project work beyond the one ignore line — which is also the activation switch (**A-1**: the redirect is ACTIVE only when BOTH hold: (i) the `.agents` anchor's parent is the repository root, AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/` — read once per REPOSITORY ROOT per process — keyed and invalidated with the manifest cache by that root `.gitignore`'s `(mtime, size)`; absent the ignore line ⇒ NO redirect ⇒ UNMATCHED ⇒ DURABLE; redirect set ≡ ignore-rule set by construction; follow-up: other projects adopt by adding the ignore line)) AND a per-project override at `.agents/shared/ephemeral-manifest.yaml` (committed, self-excluded from routing). Ship THIS repo's manifest with the classes the inventory supports. | §1 R2 (single manifest file at `.agents/shared/ephemeral-manifest.yaml`); §2.3 (manifest location + schema — now two layers); §2A.6 (OQ-11 interim posture — the "project override" clause is new) | design.md §1.3/§2.7 (two layers); plan-overview Phase 2 T2.1; test-strategy §2 (O-1); guideline-plan §1/§10 | **MODIFIED** — the manifest becomes two-layered; the per-project file stays committed and self-excluded; the default is daemon-shipped. UNMATCHED → DURABLE is reaffirmed and now stated as the fail-safe rationale. |
| **R1'** | Enforcement must cover bash (B2) | The router at `daemon/tools/filesystem.py:909/:937` covers the 26 `write_file` agents; the other **16** have file tools DENIED in `meta.json` and write via bash (`daemon/tools/bash.py:1315`; spawn `:1506/:1516`; **NO filesystem write guard**) — a filesystem-only router misses the developer. The bash lane needs an instrument: a **command-text tripwire** PLUS a **post-call reconciler** that relocates new/modified ephemeral-shaped files into `.ephemeral/` and reports the relocation in the tool result. If the reconciler is rejected, the reason + the residual risk must be named. | §1 R1 (write-time redirect covers only `write_file`/`edit_file`); §2.9 (bash = accepted-risk escape hatch → now an instrument); §2.11 (coverage boundary — bash moves from "out/accepted-risk" to "in scope via bash instrument") | design.md §2.9 (instrument); plan-overview Phase 2/6; test-strategy §3 (2.5); guideline-plan §4 | **MODIFIED** — bash is no longer an accepted-risk escape hatch only; it gains a tripwire + reconciler. The leak gate remains the backstop. |
| **R3'** | Every allowlist gains an `.ephemeral` arm, never a swap (B3) | `daemon/tools/filesystem.py:142` `WALK_ALLOWED_HIDDEN_DIRS` (+ pin test `tests/unit/test_filesystem_walk_guardrails.py:163-197`); `tests/integration/test_lcancheck_family_separation.py:967/:969/:971/:1087` (unclassified ⇒ FAIL); `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273` (prompts naming `.ephemeral/...` ⇒ FAIL — **must be extended BEFORE any prompt names `.ephemeral/`**); `scripts/upgrade/stage.sh:506/:558` (stage reads COMMITTED `.agents/shared/planning/tool-usage-metrics-p1/*.json` — stays committed); `daemon/services/project_skill_source/manifest.py:150/:168` (containment refuses anything outside `realpath(root)/.agents` — `.ephemeral/` skills are **REJECTED, not missed**: decide if `.ephemeral/` skills are legal at all). The `.gitignore:95-96` ruling ("tight leaf only — do NOT broaden to `.agents/`") is **HONORED** — only the anchored `/.ephemeral/` leaf is added. | §2.6 (`WALK_ALLOWED_HIDDEN_DIRS` extension); §2.12 (root determination — `.ephemeral/` skills legality); §2.3 (manifest rooted at `.agents/` — the containment refusal is the enforcement of that rooting) | design.md §2.6/§2.10; plan-overview Phase 2 T2.5; test-strategy §2; guideline-plan §1/§10 | **MODIFIED** — the allowlist becomes a two-arm set (`.agents` + `.ephemeral`); the containment refusal makes `.ephemeral/` skills a deliberate decision, not an oversight. |
| **R5'** | Credential gate + the four code writers (B4) | The sweep is a pytest+pack scanning TRACKED files (`git ls-files`) — an untracked `.ephemeral/` is invisible **BY DESIGN**; extension seam as in A3. ALSO four daemon/script writers write INTO the tracked `.agents/` tree and must be **RE-POINTED or EXPLICITLY EXEMPTED**: `daemon/services/install_audit.py:53` (`INSTALL_AUDIT_RELATIVE_PATH` — the install-audit.jsonl side-carred five times by lanes), `daemon/services/tool_usage_digest.py:55/:104` (**EXEMPT — ALREADY-EPHEMERAL-BY-IGNORE (C-5)**: default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` = the leaf `.gitignore:96` ignores; `git check-ignore -v` confirms; 0 tracked under `digests/`; the stage leg reads the committed `allowlists.json`/`tool-weights.json`, not the digests; env override `ENSEMBLE_TOOL_USAGE_DIGEST_ROOT` can relocate — exemption is for the default location), `scripts/gen_tool_usage_allowlists.py:12` (a **docstring** example; `--out` is **REQUIRED** at `:369`/`:390-392` — `error: --out is required`; the committed snapshot `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` is read by `scripts/upgrade/stage.sh:506-509` (`local committed="$src_dir/allowlists.json"`) and shipped as the release payload ⇒ **EXEMPT — durable by necessity**, NOT re-pointed), `daemon/checkpoint_metrics.py:420` (`tool-categories.json` — **DURABLE BY NECESSITY**: missing ⇒ every category folds into the reserved bucket; stage.sh reads it committed). `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233` references the install-audit path — re-point together. | §1 R5 (extension seam only → now also the four writers); §6 (credential-gate integration — adds the re-point/exempt decision) | design.md §6; plan-overview Phase 4 T4.1; test-strategy §4 (2.7); guideline-plan §? | **MODIFIED** — the credential gate now has two sub-problems: the enumeration extension (A3) AND the four code writers (re-point or exempt, decided per writer). **[Approver iteration 002 C-5: the count is ONE re-pointed + THREE exempt — RE-POINT `install_audit.py:53` (+ `kms_lite_raw_row_migrate.py:63/:89/:233`); EXEMPT `gen_tool_usage_allowlists.py` (committed snapshot read by `stage.sh:506-509`), `checkpoint_metrics.py:420` (durable by necessity), `tool_usage_digest.py:55/:104` (already-ephemeral-by-ignore, `.gitignore:96`).]** |
| **R6'** | Sibling integration (B5) | Module `scripts/maintenance/disk_class_ephemeral.py` (name stands). The sibling's "class" is a `BudgetEntry` row in the `BUDGET_TABLE` literal (`scripts/maintenance/disk_class_budget.py:117-121`, `:166`) with bytes/guard/provenance — **NO path/glob/age fields** ⇒ OUR module owns per-subtree allocation; the class row's `measured_bytes` starts honestly UNMEASURED and our janitor reports its own measurement. N-2 stands: **INSERT INTO THE LITERAL** (by-key map derived at import `:261-264`), not append. Drift tripwire `tests/unit/test_disk_class_budget.py::test_drift_tripwire` pins class-key set + budgets against policy doc v1.3.0 (`agents/ari/skills-template/resource-threshold-response.md`) ⇒ a registration is a **3-FILE PATCH IN THEIR FILES** (BUDGET_TABLE row + policy-doc row + tripwire expectation). **[M2 + BL-3 (cap fold): merge-order is obsolete — the registration DECLARATION lands IN-BRANCH atomically with the module at Phase 5; the STAMP/FLOOR RE-PIN is the Phase-7 post-merge floor-bump (both stamps = the MERGE commit sha; precedent floor_bump `e71a66e55` = merge `2147c0298`; the architect's ruling 8; the census asserts declaration presence, `lib.sh:737-776` asserts REV == FLOOR + ancestry at stage time — different assertions, never re-merged).]** Reuse `scripts/maintenance/disk_reclaim_eligibility.py::decide_reclaim_eligibility` (`:1292`; alive `:330`; registered `:353`; owned_by_live_lane `:402`) — any UNKNOWN ⇒ refusal; NEVER reimplement liveness. Consume `disk_velocity` ("disk-velocity/v1") + the EXISTING event kinds (`stage-tree-cut`, `run-residue`, `test-leak`, `stage-tree-superseded`) — no new kinds. A new file under `scripts/maintenance/` must be declared in `executor_family_paths()` (`scripts/upgrade/executor_family.sh:99-122`) + re-pin ⇒ ANOTHER sibling-owned file ⇒ also merge-order. Note: `.ephemeral/` inside a worktree dies with the worktree at Close Gate (`git worktree remove`) ⇒ the janitor's real target is **LONG-LIVED ROOTS**. | §1 R6 (integration contract); §2.9 (module + registration); §2A.5/N-2 (registration form — confirmed); §2A.6/OQ-11 (per-subtree allocation — confirmed) | design.md §5; plan-overview Phase 5 T5.1–T5.4; test-strategy §5 (2.6); guideline-plan §? | **MODIFIED (confirmed + sharpened)** — N-2 stands; the registration is now known to be a 3-file patch in the sibling's files (not a one-liner); merge-order is obsolete (M2 + BL-3 cap fold — see the stamp in this row's ruling cell); the janitor's target is long-lived roots, not worktrees. |
| **R8'** | Measurement basis corrected (B6) | The brief's numbers (`.agents/` 5,756 / 143.60 MiB; tree 15,921 / 318.54 MiB; RESULTS 2,591 / 58.29) reproduce **EXACTLY at the main checkout HEAD `bf4bfde6e` (2026-11-14)**, NOT at `5a4fc688b`. At `5a4fc688b` (wanderer, measured 2026-12-05T12:28Z–12:56Z): tree **18,110 files / 370.24 MiB**; `.agents/` **7,274 / 179.60 MiB (48.5 %)**; **2,224 commits added 1,518 files / ≈36.0 MiB** under `.agents/` with **ZERO deletions** (≈72 files / ≈1.7 MiB per day); ephemeral-candidate **≈3,775 files / ≈113 MiB = 52 % of `.agents/` files, 63 % of its bytes**. The brief's `evidence/ 1,329 / 57.36` row is **NOT reproducible** under three rules (substring 1,145→1,183; exact dir segment 661→664; dir-segment-contains 1,105→1,131) and its `.log 698 / 22.74` rule is unknown — report the gap, keep the numbers labelled as the brief's. | §0 (measured baseline — Emperor-measured at 5a4fc688b); §1 R8 (verification commands' BEFORE numbers); §5 A1 (assumption) | design.md §8 (BEFORE commands + receipt set); plan-overview Phase 0 T0.2; test-strategy §1; guideline-plan §? | **MODIFIED** — the BEFORE basis is now the TIP numbers at 5a4fc688b (18,110 / 370.24 MiB; .agents/ 7,274 / 179.60 MiB); the brief's numbers are the older reading at bf4bfde6e, presented WITH BOTH TIMESTAMPS. The gap is a finding; do NOT average it. The `evidence/` and `.log` rows carry an unreproducibility note. |
| **A1** | D-4 bash-seam commit-intent guard IN SCOPE, ACCEPTED (A1) | The guard is the enforcement point for the **13 bash-only writers + 3 with NO write path at all** (maintenancer, project-manager, skill-keeper — the 13 bash-only writers: aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper) and for the giter's own commits. **CONSTRAINTS:** (i) FAIL CLOSED when a staged path matches an ephemeral class; (ii) must NOT break the giter's Close Gate ceremony — the giter's tree must still be able to reach clean; (iii) INERT for correctly-routed files; (iv) the refusal must name the offending path + class + correct destination. Architect's mandate item #1. **[RETIRED — the marker class is retired by §2I.1; the row is ruled]**. | §2.7 (stray-write gate surfaces — the guard becomes the authoritative commit-time surface); §2.8 (exemption mechanism — the guard is the enforcement, not the Close Gate); §2A D-4 (posture adopted; constraints now attached) | design.md §3.4 (guard + coverage matrix); plan-overview Phase 1 T1.3; test-strategy §3 (2.5); guideline-plan §4 | **MODIFIED** — D-4 is adopted AND its four constraints are now binding on the architect. The guard is the commit-time authority; the Close Gate is a detector. |
| **A2** | OQ-5 doc_write / comment_edit IN SCOPE (A2) | `daemon/tools/doc_write.py:57-64`, `daemon/tools/comment_edit.py:64-71`, `daemon/services/doc_commit_service.py:99` deny `.agents/`; they must deny `.ephemeral/` too, or those agents gain write access to the ephemeral tree. | §2.11 (coverage boundary — doc_write/comment_edit move from "NO (v1)" to "IN SCOPE"); OQ-5 (DEFERRED → IN SCOPE) | design.md §2.8 (coverage table); plan-overview Phase 2 T2.7; test-strategy §2; guideline-plan §? | **MODIFIED** — the two seams join the coverage boundary; `doc_commit_service.py`'s denylist gains `.ephemeral/`. |
| **A3** | OQ-8/10 write-time daemon credential detector DEFERRED (A3) | v1 = enumeration extension of the v0.32.23 pytest sweep only. Seam: `tests/unit/test_credential_literal_scan.py` `tracked_files()` `:545-548` (second enumeration for the untracked `.ephemeral/` tree), `scan_tree()` `:557` ingest, `password_candidates()` `:894` admission. The write-time refusal is a **NAMED FOLLOW-UP** whose FIRST TASK is moving the classifier out of the TEST module into a daemon module (a runtime consumer cannot import a test module). | §1 R5 (write-time detection option — reaffirmed deferred); OQ-8/OQ-10 (still deferred — now with the module-move precondition stated) | design.md §6.3; plan-overview Phase 4 T4.1; test-strategy §4 (2.7); guideline-plan §? | **UNCHANGED in substance, sharpened** — the deferral now names its precondition. |
| **A4** | OQ-4 repo-root legacy RESULTS/ OUT OF SCOPE (A4) | No history rewrite, no moves (R7). Named follow-up only. | OQ-4 (still out of scope — reaffirmed) | design.md §7.2; plan-overview Phase 0; guideline-plan §? | **UNCHANGED** — reaffirmed. |
| **A5** | [OPEN-STAGE-LEG-SHAPE] RESOLVED (A5) | The stage leg is a **GITER BRIEF, not code**. Slot resolved AT PUSH TIME (never v0.32.26 — the sibling's), tag verified absent immediately before creation, explicit refspec, never force-push, NO promote. The plan must not claim the split is live before a promote (the daemon change only takes effect at a release). | §3 (stage-only release phase); §6 (verification commands); OQ for stage leg shape | design.md §7.1 (Phase G); plan-overview Phase 7; test-strategy §6; guideline-plan §? | **MODIFIED** — the stage leg is now a brief, not a code artifact; the no-promote rule is binding.  [HISTORICAL marker — retained as record; not a live open] |
| **A6** | Receipts path RESOLVED, NO NEW PATH CLASS (A6) | The durable receipt class **IS** the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB, gate verdicts). The manifest splits `RESULTS/` **BY SHAPE**: direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral. The prompt rule (bulk output → the run dir; the report links to it) covers the "a verdict can embed bulk" case — a path router **CANNOT split a file**. Size-based demotion of oversized reports = **NAMED FOLLOW-UP**, not v1. | §2.3 (manifest schema — receipts class redefined: no separate `receipts/` class); §1.6 (sharp edge — receipts are now a SHAPE within `RESULTS/`, not a separate class); OQ-3 (partly); prompt-notes.md row 3/4/7/14 (receipts-by-instrument wording updated to the shape-split) | design.md §1.5/§1.6; plan-overview Phase 2 T2.1; test-strategy §2 (A-1); guideline-plan §? | **MODIFIED** — the `receipts/` class is retired; `RESULTS/` is split by shape. The prompt rule (bulk → run dir, report links) is the mechanism; size-based demotion is deferred. |
| **C1** | R4's modification CONFIRMED (C1) | The shared-context store is `{tempdir}/ensemble/context/<key>/` (`daemon/services/context_tools.py:24-40`), **NOT** `.agents/shared/` ⇒ no `.ephemeral/shared/` **LOADER** question; the read-through/union belongs to the filesystem tools; the `shared/` mirror is for **WRITES ONLY**. Keep the mirror (the Emperor asked for the same dir structure) but state plainly that the shared-context loader is unaffected. | §1 R4 (MODIFIED row — now confirmed by two independent investigators, not just premised); §2.6.4 (R4 loader question — answered, no loader change) | design.md §2.6.4; plan-overview Phase 2 T2.8; test-strategy §2; guideline-plan §? | **UNCHANGED in substance, confirmed** — the R4 modification is now verified by two investigators, not just the research digest. |
| **C2** | Decisive policy line (C2) | `agents/giter/workflow.md:102` (Close Gate G2 CLEAN) tells the giter to **COMMIT `.agents/tester/RESULTS/*` at lane clearance** — that single line is why bulk reaches git. The prompt line must change, but it is a **SEALED, BASELINED prompt artifact** (`agents/.prompt-artifacts.sha256` + `SEALED_SHA_BASELINES`) ⇒ house baseline regeneration + seal re-pin ceremony **REQUIRED**; source: `scripts/protection/generate_prompt_artifact_baseline.py`; if the seal mechanism cannot be located, mark **[PENDING-BASELINE-CEREMONY]**. It must appear in the plan with its owning phase and the exact generator invocation. | §2.7 (gate surfaces — adds the prompt-line change as a required, owned step); §3 (migration — the prompt-line change is a migration step); §2.11 (coverage) | design.md §3.4/§7.1; plan-overview Phase 3 T3.1 + new baseline task; test-strategy §3; guideline-plan §4 | **MODIFIED** — the giter prompt line is now a required edit with a sealed-artifact ceremony attached; the ceremony must be planned, not improvised. |

### 2B.7 Net effect on the ledger (post-fold)

| Ledger entry | Post-fold status |
|---|---|
| §0 measured baseline (5,756 / 143.60 MiB; 15,921 / 318.54 MiB) | **SUPERSEDED by R8'** — use TIP numbers (18,110 / 370.24 MiB; .agents/ 7,274 / 179.60 MiB); brief's numbers are the older reading at bf4bfde6e, presented with both timestamps. |
| §1 R1 (write-time redirect) | **MODIFIED by R1'** — bash gains a tripwire + reconciler; the router alone is no longer sufficient. |
| §1 R2 (manifest) | **MODIFIED by R2'** — two manifest layers; UNMATCHED → DURABLE reaffirmed as fail-safe. |
| §1 R3 (gitignore + gates) | **UNCHANGED** — the anchored `/.ephemeral/` rule stands; R3' adds `.ephemeral` arms to allowlists, never a swap. |
| §1 R4 (mirror + loader question) | **CONFIRMED by C1** — no loader change; mirror is for writes only. |
| §1 R5 (credential gate) | **MODIFIED by R5'** — adds the four code writers (re-point or exempt). [CORRECTED iteration 002 — the count is ONE re-pointed + THREE exempt (tool_usage_digest EXEMPT — already ignored, `.gitignore:96`)] |
| §1 R6 (janitor class) | **MODIFIED by R6' + M2 + BL-3 (cap fold)** — 3-file patch in sibling's files; merge-order is OBSOLETE — the registration DECLARATION lands IN-BRANCH atomically with the module at Phase 5 (census green, "net-new reds = 0"); long-lived roots only. |
| §1 R7 (no history rewrite) | **UNCHANGED** — reaffirmed by A4 (legacy RESULTS/ out of scope). |
| §1 R8 (measurement commands) | **MODIFIED by R8'** — BEFORE basis is the TIP numbers. |
| §2.3 manifest location + schema | **MODIFIED by R2' + A6** — two layers; receipts class retired in favour of a shape-split within `RESULTS/`. |
| §2.6 `WALK_ALLOWED_HIDDEN_DIRS` | **MODIFIED by R3'** — gains an `.ephemeral` arm. |
| §2.7 stray-write gate surfaces | **SUPERSEDED by D-4 + A1** — bash-seam commit guard is the commit authority; constraints attached. |
| §2.8 exemption mechanism | **UNCHANGED** — no per-commit exemption; the operator flag downgrades both behaviours (D-7). |
| §2.9 janitor module + registration | **MODIFIED by R6' + N-2 + M2 + BL-3 (cap fold)** — 3-file patch; merge-order is OBSOLETE — the STAMP/FLOOR RE-PIN (`PIPELINE_SCRIPTS_REV` in `scripts/upgrade/lib.sh` + `PIPELINE_SCRIPTS_FLOOR_COMMIT` in `daemon/tools/upgrade_tools.py`, BOTH = the MERGE commit sha) is the Phase-7 post-merge floor-bump (precedent floor_bump `e71a66e55` = merge `2147c0298`; the architect's ruling 8); long-lived roots. |
| §2.11 coverage boundary | **MODIFIED by A2** — doc_write + comment_edit move into scope. |
| §2.12 root determination | **UNCHANGED** — per-checkout by construction; `.ephemeral/` skills legality is now a deliberate decision (R3'). |
| §2A D-1…D-7 | **STAND** — all seven adopted; A1–A6 attach constraints/resolutions on top. |
| §3 sequencing spine | **MODIFIED by D-5** — manifest v1 in Phase A; A5 makes the stage leg a giter brief; C2 adds the sealed-baseline ceremony to Phase 3. |
| §4 OQ-1…OQ-11 | **See §2C below** — each disposition recorded. |
| §5 A1–A14 | **A1 modified by R8'** (numbers); others stand. |
| §6 verification commands | **MODIFIED by A5** — stage leg is a brief, not code. |

---

## 2C. Full disposition of every open question

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[PENDING-INTERFACE-CONFIRM]` / `[PENDING-CLASSIFICATION]` / `[PENDING-BASELINE-CEREMONY]` / `[PENDING-ARCHITECTURE-VERDICT]` / `[OPEN-STAGE-LEG-SHAPE]` / `[PENDING-INVENTORY]` markers appear in the rows below.)

One row per open item across the doc set. DISPOSITION ∈ {RESOLVED, RESOLVED-PARTIALLY, DEFERRED, OUT OF SCOPE, STILL OPEN}.

| ID | Item | Source | DISPOSITION | Disposition text (with evidence) | Owner of residue | Marker |
|---|---|---|---|---|---|
| OQ-1 | Inventory (per-agent file/byte counts; path classes; per-sub-class evidence split) | decisions.md §4; inventory.md (pending on disk) | **RESOLVED** | The wanderer report landed (measured 2026-12-05T12:28Z–12:56Z). Placeholder replaced by the verbatim report + reconciled class list (inventory.md to be rewritten by the design worker this minute). TIP numbers: tree 18,110 / 370.24 MiB; `.agents/` 7,274 / 179.60 MiB (48.5 %); ephemeral-candidate ≈3,775 / ≈113 MiB (52 % of `.agents/` files, 63 % of its bytes). | — | cleared |
| OQ-2 | Sibling D4 protect-class vocabulary + how a class with sub-units is represented | decisions.md §4; sibling `disk_reclaim_eligibility.py` | **STILL OPEN** | The D4 vocabulary was not surfaced by a constant-level grep of the sibling's module. Merge order is now binding (R6'): our module + tests + docs land in THIS lane; the registration patch is left as a documented patch for whoever merges second. **[RETIRED (cap fold BL-3): the after-merge placement of the registration patch is superseded by M2 — the DECLARATION lands IN-BRANCH atomically with the module at Phase 5; the STAMP/FLOOR RE-PIN is the Phase-7 post-merge floor-bump (both stamps = the MERGE commit sha); the quoted R6' sentence is the retired form.]** | sibling lane | `[PENDING-INTERFACE-CONFIRM]` |
| OQ-3 | `.agents/shared/planning/<feature>/evidence/` — durable or ephemeral? | decisions.md §4; inventory S4/S5/S6/S2 | **RESOLVED-PARTIALLY** | **Inventory S4 classified the named planning-evidence subdirs ephemeral — but that is SUPERSEDED on the served-set question by the M4 correction (2026-12-05):** the `planning` live_views root serves the **ENTIRE `.agents/shared/planning/` subtree** (`daemon/config.py:5594-5661` — `project_scoped` at `.agents/shared/planning`, **no `required_rel_subpath`, no `allowed_extensions`**; `daemon/services/live_views.py:60-70` URL shape, `:1099-1100` dispatch, `:1141`, `:1205-1208`), and with **no `.ephemeral` fallback root** in v1 (leader M4) **NOTHING under that served root may be redirected** ⇒ **the whole `shared/planning/**` subtree is DURABLE in manifest v1**. Accepted cost: **749 files / 19.22 MiB + 1,663 files / 48.90 MiB stay committed**, with the **~2.9 MiB of pixels a sub-line, not the whole cost**. The gray shapes (S5, S6, S2) shipped DURABLE with `pending: true` (leader L4 — the first-manifest-review-candidates table). A6 (receipts = shape-split within RESULTS/, no new path class) still resolves the verdicts case. | leader (+ architect input) | `[PENDING-CLASSIFICATION]` (gray shapes)  [HISTORICAL marker — retained as record; not a live open] |
| OQ-4 | Repo-root legacy `RESULTS/` (3 committed files, 2026-06) disposition | decisions.md §4; leader A4 | **OUT OF SCOPE** | No history rewrite, no moves (R7). Named follow-up only. The stray-write gate does not cover them. | — (named follow-up) | — |
| OQ-5 | `doc_write` / `comment_edit` coverage | decisions.md §4; leader A2 | **RESOLVED** | IN SCOPE (A2). `daemon/tools/doc_write.py:57-64`, `daemon/tools/comment_edit.py:64-71`, `daemon/services/doc_commit_service.py:99` deny `.agents/`; they must deny `.ephemeral/` too, or those agents gain write access to the ephemeral tree. | — | cleared |
| OQ-6 | Default retention budgets for `.ephemeral/<agent>/` subtrees | decisions.md §4 | **STILL OPEN** | Values come from the sibling's policy doc v1.3.0 (`agents/ari/skills-template/resource-threshold-response.md`); this commission authors none. | sibling lane | `[PENDING-INTERFACE-CONFIRM]` |
| OQ-7 | `.ephemeral/` per-worktree vs per-project | decisions.md §4; leader (adopted) | **RESOLVED** | Per-checkout (adopted). The mirror root is derived from the path's `.agents` anchor; a worktree carries its own `.agents/` and therefore its own `.ephemeral/`; removing the worktree loses its `.ephemeral/` content. | — | cleared |
| OQ-8 / OQ-10 | Write-time daemon credential detector | decisions.md §4; leader A3 | **DEFERRED** | v1 = enumeration extension of the v0.32.23 pytest sweep only. Write-time refusal is a NAMED FOLLOW-UP whose FIRST TASK is moving the classifier out of the TEST module into a daemon module (a runtime consumer cannot import a test module). Seam: `tracked_files()` `:545-548` (second enumeration), `scan_tree()` `:557`, `password_candidates()` `:894`. | future commission | — |
| OQ-9 | Gate wiring authority (giter Close Gate prompt amendment timing) | decisions.md §4; leader A5 + C2 | **RESOLVED** | Bash-seam commit guard is authoritative at COMMIT; `stage.sh` exit-78 is authoritative at RELEASE; the Close Gate is demoted to detector/re-run. The giter prompt-line change (`agents/giter/workflow.md:102`) is a SEALED-artifact edit requiring the baseline regeneration + seal re-pin ceremony (C2) — mark `[PENDING-BASELINE-CEREMONY]` if the seal mechanism cannot be located. | — (with `[PENDING-BASELINE-CEREMONY]` on the prompt-line change) | cleared (ceremony pending)  [HISTORICAL marker — retained as record; not a live open] |
| OQ-11 | BudgetEntry age/per-subtree gap | decisions.md §2A.6; leader R6' | **STILL OPEN** | Interim posture stands: our module owns per-subtree allocation; the class row is honest UNMEASURED (`measured_bytes=None` → `measured=False`/`UNMEASURED`, `byte_budget=0`); fail-closed; D4 protect class stands. R6' confirms the 3-file patch + merge-order rule. | sibling lane + architect | `[PENDING-INTERFACE-CONFIRM]` |
| design Q-A | Bash commit-intent guard needs the execution-position scanner (private in `_systemctl_guard.py`) | design.md §11.2 | **STILL OPEN** | Extract-and-share vs new scanner vs narrower matcher — touches a file the bash seam owns. | architect + bash-seam owner | — |
| design Q-B | Executor-family merge conflict (both commissions add members to the same heredoc) | design.md §11.2; leader R6' | **STILL OPEN** | A conflict is certain; resolution order + single re-pin must be decided. | leader (merge order) | — |
| design Q-C | A checkout with no `.agents/` anchor | design.md §11.2 | **STILL OPEN** | Redirect is a no-op; the gate refuses any commit carrying `.agents/` paths it cannot classify. | architect | — |
| design Q-D | Walk-root union (should a walk under `.agents/` also enumerate the mirror?) | design.md §11.2 | **STILL OPEN** | v1 ships the allowlist extension; the walk-root union is a follow-up unless ruled in. | architect | — |
| design Q-E | Durable receipts path name | design.md §11.2; leader A6 | **RESOLVED-PARTIALLY** | A6: NO new path class. The durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB). Manifest splits `RESULTS/` BY SHAPE: direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral. The prompt rule (bulk → run dir; report links to it) covers "a verdict can embed bulk"; a path router CANNOT split a file. Size-based demotion of oversized reports = NAMED FOLLOW-UP, not v1. | leader (+ architect) | cleared (follow-up noted) |
| design Q-F | Edit-of-committed: seed vs refuse | design.md §11.2 | **RESOLVED** | Seed atomically from the committed original's bytes, then edit the mirror; the committed original stays byte-identical (R-a). | architect | — |
| design Q-G | Repo-local git hook as hardening | design.md §11.2 | **OUT OF SCOPE (v1)** | Not adopted in v1; the daemon-side guard + the giter pre-merge leg are the v1 answer (the stage-time sweep in `stage.sh` is a NAMED FOLLOW-UP, not a v1 leg — §2O B4). A new repo infra class needs a leader ruling. | leader | — |
| design Q-H | Planning-evidence class (durable or ephemeral?) | design.md §11.2; inventory S4 | **RESOLVED-PARTIALLY** | Same as OQ-3: inventory S4 makes the named subdirs ephemeral; gray shapes carry `[PENDING-CLASSIFICATION]`. | leader (+ architect) | `[PENDING-CLASSIFICATION]`  [HISTORICAL marker — retained as record; not a live open] |
| design Q-I | Walk-root union vs scoped grep anchoring to the stale main checkout | design.md §11.2; POK `skill-scope-01-anchor-is-stale-tree` | **STILL OPEN** | Pre-existing tool-scope hazard that the mirror makes more visible; out of scope for this commission. | architect | — |
| test-strategy A-1 | Receipts go to `.agents/tester/receipts/` from Phase 1 (not Phase 2) | test-strategy.md §9 | **RESOLVED** | A6 resolves it: NO new path class. Receipts are the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (durable shape within `RESULTS/`). The gate's Phase-1 activation no longer needs an earlier receipts path. | — | cleared |
| test-strategy A-2 | `disk_class_ephemeral.py` exposes injectable verdict seams | test-strategy.md §9 | **STILL OPEN** | Implementation-phase shape decision; the PROTECTION pins do not depend on it. | implementation phase | — |
| test-strategy A-3 | New packs under `tests/packs/` while the credential pack stays at `test/packs/` | test-strategy.md §9 | **STILL OPEN (accepted)** | The two-directory split predates this commission; unifying it is out of scope. | — | — |
| test-strategy A-4 | `rule.md:19` attribution for `RESULT: PASS/FAIL/TIMEOUT` | test-strategy.md §9 | **RESOLVED (correction)** | The literal is at `test-pack-execution.md:57`; `rule.md:19` carries one-pack-per-worker + dual-layer timeout. Same discipline; citation corrected in the test strategy. | — | cleared |
| test-strategy A-5 | Mutation-matrix F/P/S counts are estimates | test-strategy.md §9 | **STILL OPEN (accepted)** | All counts are estimates; the binding contract per row is "exactly the named leg RED, all others green". | — | — |
| test-strategy O-1 | [OPEN-STAGE-LEG-SHAPE] — stage-time scan function module/name + stage.sh call site unpinned | test-strategy.md §9; leader A5 | **RESOLVED** | A5: the stage leg is a GITER BRIEF, not code. Slot resolved AT PUSH TIME (never v0.32.26), tag verified absent immediately before creation, explicit refspec, never force-push, NO promote. | — | cleared  [HISTORICAL marker — retained as record; not a live open] |
| test-strategy O-2 | Q-D walk-root union is v1-follow-up | test-strategy.md §9 | **STILL OPEN (accepted)** | Read-through tests assume the allowlist ONLY; union tests added only if ruled in. | architect | — |
| test-strategy O-3 | Post-router tightening of the ephemeral population assertion to `>0` | test-strategy.md §9 | **STILL OPEN (accepted)** | A deliberate LATER change, recorded as a comment; must not ship in the same phase as the extension. | — | — |
| test-strategy O-4 | Classification tests cover only classes decidable from the known shapes | test-strategy.md §9 | **STILL OPEN (accepted)** | The `raw-captures` patterns and per-agent breakdowns are `[PENDING-INVENTORY]`; when the wanderer's report amends the manifest (version bump), the corresponding cases are ADDED as part of that amendment's review evidence. | — | `[PENDING-INVENTORY]` |
| [OPEN-STAGE-LEG-SHAPE] | Stage-time scan shape (module/name + call site) | plan-overview/test-strategy; leader A5 | **RESOLVED** | A5: the stage leg is a giter brief, not code. | — | cleared  [HISTORICAL marker — retained as record; not a live open] |
| [PENDING-BASELINE-CEREMONY] | Sealed prompt-artifact baseline regeneration for the giter prompt-line change (C2) | leader C2 | **STILL OPEN** | Locate `scripts/protection/generate_prompt_artifact_baseline.py` and the seal mechanism; if it cannot be located, mark `[PENDING-BASELINE-CEREMONY]`. The ceremony must appear in the plan with its owning phase and the exact generator invocation. | architect (locating the mechanism) | `[PENDING-BASELINE-CEREMONY]` |

---

## 2D. Handoff to the architect

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired markers `[PENDING-INVENTORY]` / `[PENDING-INTERFACE-CONFIRM]` / `[PENDING-CLASSIFICATION]` / `[PENDING-BASELINE-CEREMONY]` / `[PENDING-ARCHITECTURE-VERDICT]` / `[OPEN-STAGE-LEG-SHAPE]` appear in the MUST-fill list and the exact-marker table below.)

### What the architect MUST fill (do not re-litigate the rest)

1. **The bash write-side mechanism verdict + cost/safety** (R1' instrument) — architect mandate item #1. The D-4 commit-intent guard verdict against the four constraints: (i) FAIL CLOSED when a staged path matches an ephemeral class; (ii) must NOT break the giter's Close Gate ceremony (the giter's tree must still be able to reach clean); (iii) INERT for correctly-routed files; (iv) the refusal must name the offending path + class + correct destination.
2. **The D4 protect-class vocabulary** (sibling lane) + **how a class with sub-units is represented** in the sibling's `BudgetEntry` table (OQ-2, OQ-11, OQ-6).
3. **The `[PENDING-CLASSIFICATION]` rows** (inventory S4/S5/S6/S2 gray shapes) — their deciding rules (OQ-3, design Q-H).
4. **The sealed-baseline ceremony invocation** (C2) — locate `scripts/protection/generate_prompt_artifact_baseline.py` and the seal mechanism; if not locatable, mark `[PENDING-BASELINE-CEREMONY]`. The ceremony must appear in the plan with its owning phase and the exact generator invocation.
5. **The receipts shape-split manifest entries** (A6) — direct `*.md` durable vs `raw/**` / `assets/**` / `evidence/**` / `<dated-run-dir>/**` ephemeral, as classes within `RESULTS/`.
6. **The two manifest layers** (R2') — daemon-shipped default + per-project override at `.agents/shared/ephemeral-manifest.yaml`; project override over daemon default; UNMATCHED → DURABLE.
7. **The bash instrument design** (R1') — command-text tripwire + post-call reconciler; cost/safety; if the reconciler is rejected, name the reason + the residual risk.
8. **The four code writers** (R5') — re-point or explicitly exempt: `install_audit.py:53` (**RE-POINT**), `tool_usage_digest.py:55/:104` (**EXEMPT — ALREADY-EPHEMERAL-BY-IGNORE (C-5)**: default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` = the leaf `.gitignore:96` ignores; the stage leg reads the committed `allowlists.json`/`tool-weights.json`, not the digests), `gen_tool_usage_allowlists.py:12` (**EXEMPT — durable by necessity**: a docstring example, `--out` required at `:369`/`:390-392`, and the committed snapshot is read by `stage.sh:506-509` and shipped as the release payload — NOT re-pointed), `checkpoint_metrics.py:420` (durable by necessity); `kms_lite_raw_row_migrate.py:63/:89/:233` re-pointed together. **[Approver iteration 002 C-5: ONE re-pointed + THREE exempt — `tool_usage_digest` EXEMPT — already ignored, `.gitignore:96`.]**
9. **The `.ephemeral/` skills legality decision** (R3') — `project_skill_source/manifest.py:150/:168` rejects `.ephemeral/` skills by containment; decide whether they are legal at all.
10. **The walk-root union** (design Q-D) and the **Q-I interaction** with scoped grep anchoring to the stale main checkout.

### What the architect does NOT need to re-litigate

- R1–R8 core rulings (adopted; only the superseding rulings R1'–R8' amend them).
- Manifest shape (versioned, reviewed, regenerability test with recorded generator command + input refs + subject liveness).
- Gate surfaces (bash-seam commit guard + stage.sh exit-78 + Close Gate detector + pack-level + credential sweep).
- Class list (manifest v1 ships with the known-shape classes from the inventory).
- Per-checkout root determination (§2.12 / §2.2 anchor).
- The no-history-rewrite / no-promote / no-sibling-touch constraints (R7, A4, A5).
- The no-exemption mechanism (§2.8) — only the operator flag downgrades both behaviours (D-7).

### Exact `[PENDING-*]` markers as they appear in the doc set

| Marker | Meaning | Owner |
|---|---|---|
| `[PENDING-INVENTORY]` | cleared — wanderer report landed; inventory.md to be rewritten by the design worker this minute | —  [HISTORICAL marker — retained as record; not a live open] |
| `[PENDING-INTERFACE-CONFIRM]` | D4 protect-class vocabulary + BudgetEntry sub-unit representation | sibling lane |
| `[PENDING-CLASSIFICATION]` | Gray shapes in inventory S4/S5/S6/S2 — their deciding rules | leader (+ architect) |
| `[PENDING-BASELINE-CEREMONY]` | Sealed prompt-artifact baseline regeneration for the giter prompt-line change (C2) | architect (locating the mechanism) |
| `[PENDING-ARCHITECTURE-VERDICT]` | A1 D-4 bash-seam guard (architect mandate item #1) | architect |

---

## 2E. Folding record (leader fold, 2026-12-05)

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The retired `[OPEN-STAGE-LEG-SHAPE]` marker appears in the A5 row below.)

Audit table: ruling/question → where it landed (doc + section) → verified by whom.

| Ruling / Question | Where it landed | Verified by |
|---|---|---|
| A1 D-4 bash-seam guard (IN SCOPE, 4 constraints) | decisions.md §2B (A1) + §2D (architect MUST #1); design.md §3.4 (guard + coverage matrix); plan-overview Phase 1 T1.3; test-strategy §3 (2.5); guideline-plan §4 | leader ruling (2026-12-05); code citations verified by decisions planner (`daemon/tools/bash.py:1315/:1506/:1516`; `daemon/tools/filesystem.py:909/:937`) |
| A2 OQ-5 in scope (doc_write / comment_edit) | decisions.md §2B (A2) + §2C (OQ-5 RESOLVED); design.md §2.8 (coverage table); plan-overview Phase 2 T2.7; test-strategy §2; guideline-plan (TBD) | leader ruling; code citations verified (`daemon/tools/doc_write.py:57-64`; `daemon/tools/comment_edit.py:64-71`; `daemon/services/doc_commit_service.py:99`) |
| A3 OQ-8/10 deferred (write-time detector) | decisions.md §2B (A3) + §2C (OQ-8/OQ-10 DEFERRED); design.md §6.3; plan-overview Phase 4 T4.1; test-strategy §4 (2.7); guideline-plan (TBD) | leader ruling; seam citations verified (`tests/unit/test_credential_literal_scan.py` `tracked_files()` `:545-548`; `scan_tree()` `:557`; `password_candidates()` `:894`) |
| A4 OQ-4 out of scope (legacy RESULTS/) | decisions.md §2B (A4) + §2C (OQ-4 OUT OF SCOPE); design.md §7.2; plan-overview Phase 0; guideline-plan (TBD) | leader ruling |
| A5 [OPEN-STAGE-LEG-SHAPE] resolved (giter brief) | decisions.md §2B (A5) + §2C ([OPEN-STAGE-LEG-SHAPE] RESOLVED); design.md §7.1 (Phase G); plan-overview Phase 7; test-strategy §6; guideline-plan (TBD) | leader ruling  [HISTORICAL marker — retained as record; not a live open] |
| A6 receipts path resolved (no new path class) | decisions.md §2B (A6) + §2C (design Q-E / test-strategy A-1/O-3 RESOLVED); design.md §1.5/§1.6; plan-overview Phase 2 T2.1; test-strategy §2 (A-1); guideline-plan (TBD) | leader ruling (1,071 files / 10.56 MiB) |
| B1 R2' (classification + fail-safe, two manifest layers) | decisions.md §2B (R2'); design.md §1.3/§2.7; plan-overview Phase 2 T2.1; test-strategy §2 (O-1); guideline-plan §1/§10 | leader ruling |
| B2 R1' (enforcement covers bash) | decisions.md §2B (R1'); design.md §2.9; plan-overview Phase 2/6; test-strategy §3 (2.5); guideline-plan §4 | leader ruling; code citations verified (`daemon/tools/filesystem.py:909/:937`; `daemon/tools/bash.py:1315/:1506/:1516`) |
| B3 R3' (allowlists gain `.ephemeral` arm) | decisions.md §2B (R3'); design.md §2.6/§2.10; plan-overview Phase 2 T2.5; test-strategy §2; guideline-plan §1/§10 | leader ruling; code citations verified (`daemon/tools/filesystem.py:142`; `tests/unit/test_filesystem_walk_guardrails.py:163-197`; `daemon/services/project_skill_source/manifest.py:150/:168`; `scripts/upgrade/stage.sh:506/:558`) |
| B4 R5' (credential gate + four code writers) | decisions.md §2B (R5'); design.md §6; plan-overview Phase 4 T4.1; test-strategy §4 (2.7); guideline-plan (TBD) | leader ruling; code citations verified (`daemon/services/install_audit.py:53`; `daemon/services/tool_usage_digest.py:55/:104`; `scripts/gen_tool_usage_allowlists.py:12`; `daemon/checkpoint_metrics.py:420`; `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233`). **[CORRECTED iteration 002 — the count is ONE re-pointed + THREE exempt (tool_usage_digest EXEMPT — already ignored, `.gitignore:96`)]** |
| B5 R6' (sibling integration) | decisions.md §2B (R6'); design.md §5; plan-overview Phase 5 T5.1–T5.4; test-strategy §5 (2.6); guideline-plan (TBD) | leader ruling + sibling interface facts from §1 R6 (read-only object reads) |
| B6 R8' (measurement basis corrected) | decisions.md §2B (R8'); design.md §8 (BEFORE commands + receipt set); plan-overview Phase 0 T0.2; test-strategy §1; guideline-plan (TBD) | leader ruling (wanderer measurement 2026-12-05T12:28Z–12:56Z) |
| C1 R4 confirmed (shared-context store is tempdir) | decisions.md §2B (C1); design.md §2.6.4; plan-overview Phase 2 T2.8; test-strategy §2; guideline-plan (TBD) | leader ruling (two independent investigators) + code verified (`daemon/services/context_tools.py:24-40`) |
| C2 decisive policy line (giter workflow.md:102) | decisions.md §2B (C2); design.md §3.4/§7.1; plan-overview Phase 3 T3.1 + new baseline task; test-strategy §3; guideline-plan §4 | leader ruling (`agents/giter/workflow.md:102`; `scripts/protection/generate_prompt_artifact_baseline.py`) |

---

*Addendum appended 2026-12-05 by the decisions planner (leader-fold continuation turn). Sections §1–§7, §2A and the citation-erratum markers are unchanged; this block folds the leader's superseding rulings (R1'–R8' + A1–A6 + C1–C2) and the landed inventory into the ledger as §2B–§2E. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — targeted receipts reconciliation)

> **Placement note.** The three markers inserted above (§1 ledger marker, §2.3 schema marker, §4 marker) are **additive only** — no existing byte of the ledger was altered or deleted. This block records the reconciliation itself (§2B.8 net-effect row, §2F occurrence inventory).

---

## 2B.8 Net-effect row — the manifest-schema example's `durable-receipts` entry

| Ledger entry | Post-fold status |
|---|---|
| §2.3 manifest-schema example — the `durable-receipts` entry (`id: durable-receipts`, `path_pattern: ".agents/<agent>/receipts/**"`) | **PARTLY SUPERSEDED (A6)** — the example's receipt entry is **illustrative-only** and must NOT be read as a path class. Under A6 there is **NO NEW PATH CLASS**: the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB), and `RESULTS/` is split **BY SHAPE** (direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral). The `written_by_instrument` field survives — the instrument still writes the receipt, and the agent never hand-writes a verdict into `RESULTS/`. The example block is **preserved verbatim**; a marker block sits directly below it (§2F occurrence #1). |

---

## 2F. Reconciliation record — every receipts-path occurrence in this ledger (2026-12-05)

> *Historical note (2026-12-05): the marker names used in this block were RETIRED on 2026-12-05 and are mapped old→new in §2I.1's migration table; the live marker set is `[EMPEROR-DECISION]` ×2 + `[PENDING-SIBLING-CONFIRM]` ×7. These rows are the pre-fold record, kept for audit.*

(The occurrence table below QUOTES the retired `[PENDING-INVENTORY]` marker as it appears inside the §2.3 schema snippet — that quotation is the record of the string, not a live slot.) [HISTORICAL marker — retained as record; not a live open]

### 2F.1 Location correction (recorded, not asserted against the sweep)

The sweep reported the offending snippet as sitting in "§2.4". In this ledger the illustrative manifest-schema snippet is in **§2.3 "Manifest location + schema"** (the block spans the YAML example plus the "Each entry: …" prose). **§2.4 "Router module name + function" contains no receipts path at all.** The corrected locations are used below.

### 2F.2 Occurrence inventory (all occurrences found, and how each is marked)

| # | Location (pre-reconciliation line numbers) | What it says | Divergent under A6? | How it is marked now |
|---|---|---|---|---|
| 1 | §2.3 schema snippet — `id: durable-receipts` + `path_pattern: ".agents/<agent>/receipts/**"   # [PENDING-INVENTORY]` (line 86) | a separate durable receipts path class | **YES — DIVERGENT** | **Marker block inserted directly below the schema snippet** (blockquote: "⚠ SUPERSEDED EXAMPLE ENTRY … ILLUSTRATIVE ONLY"), naming A6, the correct durable receipt class, the shape split, and the governing cross-references. Snippet preserved verbatim.  [HISTORICAL marker — retained as record; not a live open] |
| 2 | §2.3 prose — "Durable receipts entries carry `written_by_instrument`." (line 92) | the field, in words | **PARTLY** — the field survives; the separate path does not | **Inline marker appended to the same sentence** (same note, per the instruction "mark it superseded in the same note"), pointing at the annotation directly above it and §2B (A6). |
| 3 | §1 R2 row — "must be written to a durable receipts path class BY INSTRUMENT" (line 34) | the doctrine + an implied separate class | **DOCTRINE STANDS**; the implied separate class is superseded | **Marker block inserted immediately after the §1 ruling-ledger table** (before `## 2.`), stating that the doctrine survives, the implied class is superseded by A6, and that `.agents/<agent>/receipts/**` is not a current path class anywhere in this ledger. |
| 4 | §1 R8 row — "PROVE new-write behaviour with receipts: simulated agent session writing to canonical `.agents/tester/RESULTS/...`" (line 40) | "receipts" in the general sense; names the canonical `RESULTS/` path | **NO — CONSISTENT** (that canonical path is exactly A6's durable receipt class) | Covered in the same §1 marker block, explicitly marked *consistent, not superseded*. |
| 5 | §4 OQ-3 row — "A durable `receipts/` path class written BY INSTRUMENT (gate tooling) is the home for gate PASS/FAIL receipts whose subject may vanish (R2)." (line 268) | names `receipts/` as a path class | **YES — DIVERGENT** | **Marker block inserted immediately after the §4 open-questions table** (before `## 5. Assumptions`): OQ-3's own interim posture stands, but the `receipts/` class named in that sentence is superseded by A6. |
| 6 | §2A D-5 row — "the instruments' receipt write-site relocation" (line 418) | the relocation's target | **PARTLY** — the target is now the dated report inside `RESULTS/`, not a `receipts/` directory | **This block** (§2F), because §2A is append-only and was not edited. §2A's D-5 row stands as written; the relocation target is governed by A6 (§2B A6 row; §2C design Q-E). |
| 7 | §2A.7 — "**Q-E** (durable receipts path name `.agents/<agent>/receipts/**`) is leader-owned and consistent with §2.3's `durable-receipts` class" (line 509) | asserts consistency with the superseded class | **YES — DIVERGENT** | **This block** (§2F), because §2A is append-only and was not edited. The statement is superseded: Q-E is **RESOLVED-PARTIALLY** under A6 (§2C), and §2.3's `durable-receipts` class is retired. §2A's sentence stands as the original text; **§2C's Q-E row is the governing disposition.** |
| 8 | §2A.8 — "design.md §8 supplies the same commands in receipt form plus the `git show --stat` diff-shrink receipt" (line 533) | "receipt" in the general sense (a proof receipt) | **NO** | No marker needed; recorded here for completeness. |
| 9 | §2B.7 — "§2.3 manifest location + schema … receipts class retired in favour of a shape-split within `RESULTS/`" | already correct | **NO** | No marker needed; this row already carries the supersession. |
| 10 | §2C — design Q-E row; test-strategy A-1 row | dispositions | **NO** | Already correct (Q-E RESOLVED-PARTIALLY; test-strategy A-1 RESOLVED) under A6. |
| 11 | §2D architect item 5; §2E A6 folding row | already correct | **NO** | No marker needed. |

**Net:** two genuinely divergent occurrences existed (the §2.3 snippet entry and the §4 OQ-3 sentence), both of which now carry a visible marker; two prose occurrences are qualified in place (§2.3 prose, §1 R2); two §2A occurrences are covered by this block because §2A is append-only; the remainder use "receipt(s)" in the general sense or are already correct.

### 2F.3 Cross-reference naming (recorded for the approver)

The same ruling is numbered **"A6"** in decisions.md §2B (leader fold, 2026-12-05) and **"A-1"** in design.md §1.6 (heading: "The sharp edge — VERDICTS ARE DURABLE, EVIDENCE IS EPHEMERAL (A-1: NO NEW PATH CLASS)") and in design.md's Folding record. Both numbers refer to the same ruling; no content difference.

### 2F.4 Observations for the design worker / architect (NOT edited — different file)

While reconciling, three receipts-path mentions were found **in `design.md`** (the design worker's file — read-only here, flagged only):

| design.md location | What it says | Suggested follow-up |
|---|---|---|
| §4.4 **I-7** (line 511) — "Whether any durable class needs a receipt sub-path distinct from `.agents/*/receipts/**`" | framed as an OPEN inventory marker | under A-1 the answer is **NO** — there is no new path class; the receipt class is a shape within `RESULTS/`. Amend or annotate. |
| §11.2 **Q-F** (line 968) — "The durable receipts path name: `.agents/<agent>/receipts/**`" | framed as an OPEN design question | now **RESOLVED-PARTIALLY** by A-1 (shape split); amend to point at §1.6. |
| "Handoff to the architect" item 10 (line 1004) — "The receipts path name — `.agents/<agent>/receipts/**`" | listed as an architect MUST-fill | under A-1 this item is answered by the shape split; amend to the manifest entries (§1.5 / §1.6). |

These are observations only. No design.md byte was touched by this turn.

---

*Addendum appended 2026-12-05 by the decisions planner (targeted receipts reconciliation turn). The three markers inserted in §1 / §2.3 / §4 are additive only — no existing ledger text was altered or deleted. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — architect fold; the ledger of record for review)

> **Placement note.** §1–§7, §2A–§2F are unchanged. This block folds the **architect's 8 rulings** and the **leader's L1–L7 rulings** into the ledger as §2G–§2J, plus the §2D.1 post-architect status block. `architecture-recommendation.md` (411 lines, 2026-12-05T14:10Z) is **BINDING where it rules**; its rulings are cited by its own section numbers.
>
> **Anchor state that governed that fold** (HISTORICAL — superseded by §2K / design.md §14: the fast-forward has since landed, our HEAD is `6e27995e`, the sibling files are IN our tree, and every sibling anchor is re-pointed with an `@6e27995e` suffix). At the time of the architect fold our HEAD was still `5a4fc688b` (v0.32.25); the giter's fast-forward to `origin/latest` had NOT yet landed (our local `origin/latest` was `6e27995e`, then not yet containing the architect's `772d1e8cb`; `scripts/maintenance/disk_class_budget.py` was ABSENT here). Every sibling anchor the architect verified at `origin/latest` **was therefore written** `<anchor> @ origin/latest 772d1e8cb` **+ the rebase marker** — the architect's value was kept, the marker having been appended, and nothing was re-verified against our tree at the time. **[Superseded 2026-12-05: the fast-forward LANDED — our HEAD is `6e27995e`; every sibling anchor was re-verified by read against our tree, re-pointed with an `@6e27995e` suffix, and the `[PENDING-REBASE]` marker is CLEARED per §2K / design.md §14. This note is a historical record of the pre-rebase state.]** [HISTORICAL marker — retained as record; not a live open]

---

## 2G. Architect verdict + leader rulings (2026-12-05)

### 2G.1 The architect's eight rulings

| # | Architect ruling | Decision | What it SUPERSEDES in this ledger | Where it landed | Marker |
|---|---|---|---|---|---|
| **A-1** | **D-4 sound as PRIMARY, NOT as designed** | The defensible combination is **A-extended + D**, with **C-reduced** for ergonomics: (i) **settled-index rule** (refuse a commit intent paired in the same command with an index-mutating verb — `add`/`rm`/`mv`/`update-index`/`apply --index`/`reset`/`restore --staged`/`checkout --`); (ii) **merge-family range check** (`git merge --no-ff`, `cherry-pick`, `revert`, `rebase`, `pull`, `am` carry no `commit` token — the giter's landing path, the only PRE-origin point); (iii) **manifest-INDEPENDENT `.ephemeral/**` hard rule** (first path segment `.ephemeral` ⇒ refuse); (iv) **FOUR seams**: bash string + argv, `proc_run` (**fail-closed** — do not inherit the N9 fail-open), `service_start`, `doc_commit_service` denylist. **D**: `stage.sh` exit-78 authoritative at RELEASE, Close Gate = detector. **C-reduced**: the tripwire is the TRIGGER for the post-call check, not a preventer; the reconciler relocates **NEW untracked** ephemeral-shaped files only; **MODIFIED tracked** files are **report-only**. 26 holes enumerated (architecture §1.2) — referenced, not restated. | The §2A **D-4** row (ADOPT design.md's position) and the §2B **A1** row (D-4 accepted with four constraints) — both now hold the ADOPTED design, **not** the architect's extension. Also §2.7 (gate surfaces) and the "leak gate is the backstop" framing: for leak **PREVENTION** the gate is the **only** daemon-side mechanism; the router prevents *creation*, the gate prevents *commit* (architecture §1.1). | `architecture-recommendation.md` §1.1–§1.3, §9(a), §10 (risks); the design/test-strategy/guideline/plan docs still carry the leader fold (REV-2) — **REV-3 fold owed by their owning workers** (§2I.3). | — (ruled) |
| **A-2** | **Pending slots filled** | `[PENDING-INVENTORY]` **FILLED** from `inventory.md` (landed 14:00Z): the leader's folded **Manifest class list v1** (`inventory.md:288-345`) is the canonical content for BOTH manifest layers; the dated verdict `tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (T1, 1,071 files) is **DURABLE**; D4 PROTECT vocabulary + `BudgetEntry` shape extracted **at `origin/latest`**; 7 × `[PENDING-SIBLING-CONFIRM]` S1–S7 posed with the unconfirmed assumption our module works under. | §4 **OQ-1** (RESOLVED, now with the class list) and §2C's OQ-1 row; §2.3 (manifest schema — the folded class list replaces the illustrative classes). | `architecture-recommendation.md` §2.1–§2.3; `inventory.md` §0.3/§1/§A.7 + "Manifest class list v1" | `[PENDING-REBASE]` — **CLEARED** (re-anchored @6e27995e per §2K); `[PENDING-SIBLING-CONFIRM]` S1–S7 (live) |
| **A-3** | **The janitor as a class** | **ONE class key `ephemeral-dir`, EDITED IN PLACE** (never a second key). Equal-share derived allocation (`share_i = floor(B/n)`, `B` read at runtime from `entry_for("ephemeral-dir").byte_budget`; remainder = class headroom). Age = `now − max_descendant_mtime(root)` / `st_btime(unit)`, floors **aliased to sibling constants** (6 h universal floor; 24 h class threshold; scratch keep-3). Reclaim unit = the **deepest classified leaf**; **oldest-first**; excess only. Five sibling legs (ownership / liveness via the OWNER / unpushed / cleanliness-trackedness / registration) + a **narrow local registration override** under six recorded conditions. Tap = the owner's terminal event. **`--apply` REFUSES while `byte_budget == 0` ⇒ v1 ships MEASURE-ONLY.** One event kind: `run-residue`. Full census edits with exact diff text + the merge-order rule. | §2A.5/**N-2** and §2A.6/OQ-11 (registration form + per-subtree allocation — now the EDIT of the reserved row, plus the `byte_budget == 0` interlock and the six-condition override); §2B **R6'** (the 3-file patch) — its "insert a second key" shape is **REJECTED** (architecture §3.1: a second class for one thing is a second spec). | `architecture-recommendation.md` §3.1–§3.8, §9(d) | `[PENDING-SIBLING-CONFIRM]` S1–S7; `[EMPEROR-DECISION]` (byte budget) |
| **A-4** | **The manifest: two layers + fail-safe** | Merge = **class-keyed overlay on `id`** over ONE merged rule list, then most-specific-wins (segments → literal-prefix length; exact tie → **project over default**; a differing-durability tie inside one layer ⇒ fail loud). A project entry with a known `id` **REPLACES** the default entry **field-wise** (omitted fields inherit); an unknown `id` ADDS a class; **omitting a default class leaves it in force — omission is never a disable**. **UNMATCHED → DURABLE** in both layers. Opt-out is explicit (`class: durable` re-declaration, or `class: disabled` + `reason:`/`disabled_by:` with the loader verifying no other effective pattern re-matches with differing durability). **The DEFAULT ships inside the daemon binary** as `daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION` (one parser for both layers; zero `stage.sh` change; zero executor-family impact). Doc-parity drift tripwire `tests/unit/test_ephemeral_default_manifest_doc_parity.py` (id SETS equal, durability MAPS equal, versions equal). **Broken project layer ⇒ the router routes NOTHING and the gate REFUSES every anchored path it cannot classify, LOUDLY.** | §2B **R2'** (two layers — now with the overlay mechanics, the daemon-shipped default and the explicit opt-out) and §2.3 (manifest location — the per-project file remains; the default layer is new); §2.4's cache posture (D-3) is unaffected. | `architecture-recommendation.md` §4 (also answers design Q-C/Q-D: no `.agents` anchor ⇒ no manifest ⇒ redirect no-op **and no refusal**) | — (ruled) |
| **A-5** | **Kill-switch semantics corrected** | **NO value of the switch may yield report-only.** `ENSEMBLE_EPHEMERAL_REDIRECT` absent/`"1"` ⇒ router + tripwire + reconciler ON, gate ENFORCING. `"0"` ⇒ router/reconciler OFF, **gate STILL ENFORCING and LOUDER** (startup ERROR `redirect=off, operator acknowledgement, gate=enforcing`; health field `ephemeral_redirect:"off"` on the status surface; per-violation refusal + journal row + WARNING; the fix line switches to manual `mkdir -p .ephemeral/<rest> && mv …`). Garbage (`yes`/`off`/`false`/` 0`/`00`) ⇒ treated as **ON** + ERROR naming the literal. Default ON. Read **once at daemon start from the daemon process env** (the bash tool-call `env` overlay is **not** a channel). | The §2A **D-7** row (ADOPT design.md's coupling) and the §2.4 kill-switch wording — **D-7's report-only clause is STRUCK**; §2.8's "no exemption mechanism" now reads with it: the ONLY downgrade is the operator flag, and it downgrades the ROUTER, never the gate. | `architecture-recommendation.md` §5, §9(c), §10 (the 🔴 risk "Kill-switch §9.2 prose disarms the gate via env — REJECT") | — (ruled) |
| **A-6** | **Credential-gate integration** | The classifier and the `.ephemeral/` enumeration **move to a daemon module** (`daemon/services/credential_literal_scan.py`); the test imports it — ONE truth; the nine shapes stay byte-identical. **Nothing in the release lane runs the pack today** ⇒ (a) giter **pre-merge leg** (the quiescence slot), (b) **stage-time tracked sweep** in `stage.sh` **[SE-1 PARTIAL (leader): (b) = NAMED FOLLOW-UP, not v1; the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg — plan-overview.md:144.]** (~54 s; the stage tree has no `.ephemeral/`, so the ephemeral enumeration is vacuous there by construction), (c) a **named residual**. The write-time refusal's precondition (classifier importable as daemon code) is then met. | The §2B **A3** row (deferral) — **unchanged in substance, now with the module move as the named precondition**; §2B **R5'** (four code writers) stands. | `architecture-recommendation.md` §6, §9(e) | `[PENDING-BASELINE-CEREMONY]` → resolved by **L7** (one ceremony) |
| **A-7** | **The read side + the walk allowlist** | **`read_file` shadows by NEWER (`st_mtime_ns`), not by presence** — M absent ⇒ read C; M present, C absent ⇒ read M; both present ⇒ newer wins; tie ⇒ read M (mirror) + a `shadow_tie` diagnostic log line (leader ruling — the architect §7 'tie ⇒ read C' is SUPERSEDED on the tie-break; design.md §2.6.1 :253/:255; §2O Note (i)). Header states which copy won. **The `+` listing marker follows the same rule.** **Copy-on-write for `edit_file` CONFIRMED with three amendments** (seed the mirror AT THE REDIRECT HOOK — before `check_write` AND before record capture, else every edit raises `STALE_CONTENT`; rollback restores the MIRROR's pre-edit bytes, never the committed original; a durable write over an existing mirror bumps the committed mtime ⇒ the read rule prefers the committed copy, and the orphaned mirror is reclaimed by the janitor). **`.ephemeral` is walkable ONLY as the SIBLING of a `.agents` directory** (`(current / ".agents").is_dir()`) — `<checkout>/.ephemeral` walkable, `<checkout>/src/.ephemeral` not — **plus a REQUIRED mirror sub-budget** (files + bytes) with its own `stopped_reason` (`ephemeral_budget`). glob/grep v1 = **allowlist only, no walk-root union**. | The §2A **D-6** row (ADOPT design.md's shadow-by-PRESENCE) — **superseded**: shadow by NEWER. §2.5's shadow rule and §2.6's flat allowlist extension are superseded accordingly; the union semantics of `list_directory` and the §2.3 manifest/§2.1 hook order stand. | `architecture-recommendation.md` §7 (design §2.6.1 / §2.6.3 superseded per architecture §13) | — (ruled) |
| **A-8** | **The stage-only release leg** | Exact sequence: **branch at `origin/latest` FIRST** → resolve the executor-family conflict **once** in the merge → `bump-pipeline-floor` → `bump_version.py` BUMP commit → **slot at push time** (never `v0.32.26` — TAKEN) → **annotated tag AT the bump commit** → **explicit refspecs only** → stage, **NO promote**. **The diff shrinks for NEW writes only, and only after a promote.** | §3 (stage-only release phase) and the §2B **A5** row (stage leg = giter brief) — now with the merge-first ordering and the "may not claim the split is live" boundary. | `architecture-recommendation.md` §8, §13 (plan-overview T7.1–T7.3 amended) | `[PENDING-REBASE]` — **CLEARED** (the fast-forward receipt LANDED; re-anchored @6e27995e per §2K)  [HISTORICAL marker — retained as record; not a live open] |

### 2G.2 The leader's seven rulings (L1–L7)

| # | Leader ruling | Decision | What it SUPERSEDES in this ledger | Where it landed | Marker |
|---|---|---|---|---|---|
| **L1** | Git hook (option B) → **ACCEPT v2** | Repo-local pre-commit hook, `core.hooksPath` + `.githooks/`, **installed by the leader/giter lane, NOT this lane**; one `core.hooksPath` line in the shared `.git/config` (covers all 64 worktrees under `extensions.worktreeConfig=true`). A **NAMED v2 follow-up**. | The §2C **design Q-G** row (OUT OF SCOPE v1) and §2D's "does not need to re-litigate" list — Q-G becomes a **v2 follow-up**, not an open ruling. The architect's §11.1 decision 1 is answered. | `architecture-recommendation.md` §1.1 (option B row) + §11.1; the design/plan/test-strategy/guideline docs still say "OUT (v1)" — **REV-3 fold owed** (§2I.3). | — (named v2 follow-up) |
| **L2** | Break-glass → **NONE at runtime** | The only lawful reclassification is an **explicit, reviewed manifest override at project level** — never a runtime toggle. | The §2A **D-7** row's report-only clause **and** the architect §5's conditional "break-glass DB surface if the leader insists" — the leader said NONE; the escape hatch is **disk-first** (fix the manifest in the worktree, commit the fix). | `architecture-recommendation.md` §5 (break-glass paragraph) + §11.2; §2B A1/D-7 rows superseded by this | — (ruled) |
| **L3** | `ephemeral-dir` byte budget → **EMPEROR'S DECISION** | The janitor ships **MEASURE-ONLY** (`--apply` refuses while `byte_budget == 0`); the **four-file policy bump** follows the Emperor's ruling (doc frontmatter + `agents/ari/skill-set.yaml` version + `EXPECTED_POLICY_VERSION` + the guard's pinned budgets dict — together, or the drift tripwire silently stops guarding). | §4 **OQ-6** (STILL OPEN; "values come from the sibling's policy doc v1.3.0") — now routed to the **Emperor**, and the janitor's activation is gated behind that ruling. | `architecture-recommendation.md` §3.6 (interlock) + §3.7(b) (version ruling) + §11.3; the policy doc edit is a prompt artifact (DB-versioned, human-session-only approval lane) | `[EMPEROR-DECISION]` — **exact question:** *what byte budget does the `ephemeral-dir` class carry, and what per-agent-subtree share does it authorise?* (until ruled: `byte_budget = 0`, `measured_bytes = None`, `measured_label = "UNMEASURED"`, janitor measure-only) |
| **L4** | The five `[PENDING-CLASSIFICATION]` rows → **ACCEPT durable-by-default** | R2' fail-safe applies; a **"first manifest review candidates"** table replaces the marker; **no marker remains**. | §2C **OQ-3** (RESOLVED-PARTIALLY) and §2C **design Q-H** — both now RESOLVED; the `[PENDING-CLASSIFICATION]` marker is **retired**. | `architecture-recommendation.md` §2.1 ([PENDING-CLASSIFICATION] rows S2/S5/S6/S11/R4/T1-size default to DURABLE) + §4 (ship as `durable` with `pending: true`); the retirement is recorded in §2I.1 below | — (retired; table replaces it)  [HISTORICAL marker — retained as record; not a live open] |
| **L5** | Router-written marker sidecar → **ACCEPT, deferred to v1.1** | A named v1.1 follow-up. v1 keeps "no marker ⇒ not reclaimable" (inert under measure-only). | The §2B **A3**/architect §3.8-adjudication-2 position — confirmed, no change in substance; recorded as a v1.1 follow-up rather than a v1 deliverable. | `architecture-recommendation.md` §3.8 (2) + §11.5; §2A.6's "no marker ⇒ not reclaimable" interim stands for v1 | — (v1.1 follow-up) |
| **L6** | Guard trigger → **BOTH** | The **settled-index rule is MANDATORY and authoritative**; the **`add`-under-`.agents/` trigger is ALSO v1**, as early feedback, gated by the same tripwire regex. | Answers architect §12 open question #1; extends the §2B **A1** row's constraints (the trigger set is now two-part, not commit-token-only). | `architecture-recommendation.md` §1.2 (holes 1/2/6/7 + rule 1) + §12; the trigger set must be reflected in the gate's test pins — **REV-3 fold owed** (§2I.3) | — (ruled) |
| **L7** | Giter pre-merge credential leg → **ONE sealed-prompt amendment ceremony** | **ONE** baseline regeneration + **ONE** seal re-pin covering BOTH the G2-line rewrite (`agents/giter/workflow.md:102`) and the pre-merge credential obligation — **not two ceremonies**. | §2B **C2** (single-purpose ceremony) — widened, not contradicted; §2C **OQ-9** and the `[PENDING-BASELINE-CEREMONY]` marker are **RESOLVED**. | `architecture-recommendation.md` §6 (step a) + §12 (question 2 answered by the leader); the ceremony mechanism itself is verified (generator + `--check` 0/1 + `SEALED_SHA_BASELINES` content-sha256 + the getter) | — (resolved)  [HISTORICAL marker — retained as record; not a live open] |

### 2G.9 Net-effect table (post architect + leader fold)

| Ledger entry | Post-fold status |
|---|---|
| §0 measured baseline | **UNCHANGED** — the tip numbers (18,110 / 370.24 MiB; `.agents/` 7,274 / 179.60 MiB) stand as the BEFORE basis (R8'); the architect re-verified them at `5a4fc688b` (`[AV]`). |
| §1 R1 / R1' | **MODIFIED by A-1** — the bash lane gets a tripwire (trigger only) + a reduced reconciler (NEW untracked relocated; MODIFIED tracked report-only); the four seams are named. |
| §1 R2 / R2' | **MODIFIED by A-4** — overlay semantics, daemon-shipped default, explicit opt-out, broken-layer ⇒ route nothing + refuse loudly. |
| §1 R3 / R3' | **MODIFIED by A-7** — the allowlist arm becomes **contextual** (sibling of a `.agents` directory) plus a required mirror sub-budget. |
| §1 R4 | **UNCHANGED** (C1-confirmed). |
| §1 R5 / R5' | **MODIFIED by A-6** — the classifier moves to a daemon module; the release lane gains a giter pre-merge leg + a stage-time sweep + a named residual. **[SE-1 / approver iteration 001: (b) the stage-time sweep in `stage.sh` = NAMED FOLLOW-UP, not v1; v1 runners = the giter pre-merge leg + the pytest pack ONLY.]** |
| §1 R6 / R6' | **MODIFIED by A-3** — one key `ephemeral-dir`, **edited in place**; `byte_budget == 0` interlock; merge order DECIDED (sibling first). |
| §1 R7 | **UNCHANGED** — no history rewrite (A4). |
| §1 R8 / R8' | **UNCHANGED** (baseline re-verified by the architect). |
| §2.1 hook ordering | **STANDS** — and is now load-bearing in A-7's amendment 1 (seed the mirror before `check_write` **and** before record capture, else every edit raises `STALE_CONTENT`). |
| §2.2 edit-of-tracked-ephemeral | **MODIFIED by A-7** — copy-on-write confirmed with three amendments (seed timing, mirror-only rollback, durable-over-mirror ⇒ committed copy preferred). |
| §2.3 manifest location + schema | **MODIFIED by A-4 + A-2** — two layers, the default inside the daemon binary, the folded class list as canonical content, overlay semantics. |
| §2.4 router module + function | **UNCHANGED in substance** (D-1/D-2/N-1 stand); the kill-switch wording is superseded by A-5. |
| §2.5 read-through + listing | **SUPERSEDED by A-7** — shadow by **NEWER** (`st_mtime_ns`), not presence; the `+` marker follows the same rule. |
| §2.6 `WALK_ALLOWED_HIDDEN_DIRS` | **SUPERSEDED by A-7** — contextual sibling-of-`.agents` + required mirror sub-budget; no walk-root union in v1. |
| §2.7 stray-write gate surfaces | **MODIFIED by A-1** — the gate is the only daemon-side prevention mechanism; settled-index rule + merge-family range check + `.ephemeral` hard rule + four seams; `stage.sh` exit-78 authoritative at release, Close Gate = detector. |
| §2.8 exemption mechanism | **UNCHANGED** — no per-commit exemption; A-5 + L2 remove the runtime downgrade entirely. |
| §2.9 janitor module + registration | **SUPERSEDED by A-3 + N-2's correction** — the registration is an **EDIT of the reserved `ephemeral-dir` row**, not an insertion of a new key; the exact diff text lives in architecture §3.7(a)/(b)/(c). |
| §2.10 observability line format | **EXTENDED by A-1** — the reconciler adds `[ephemeral-reconciled] <orig> → <mirror>` to the tool result; the refusal gains "relocate with `mv`, never `rm`" (G2 says "discard your own scratch"). |
| §2.11 coverage boundary | **MODIFIED by A-2/L6/A-7** — the four code writers stay in scope (gate + sweep only); the bash seam gains tripwire + reconciler. |
| §2.12 root determination | **UNCHANGED** — anchor-derived; the architect reaffirms that the mirror root must stay anchor-derived, never `project.main_directory`-derived. |
| §2A D-1…D-7 | **D-1/D-2/D-3/D-5 STAND; D-4 EXTENDED (A-1); D-6 SUPERSEDED (A-7); D-7 SUPERSEDED (A-5 + L2).** |
| §2B A1–A6, R1'–R8' | **STAND** except where A-1…A-8 / L1–L7 supersede a clause (recorded per row in §2G.1/§2G.2). |
| §3 sequencing spine | **MODIFIED by A-8** — merge `origin/latest` FIRST; the family conflict resolved once; then floor → bump → slot → tag → push → stage; no promote. |
| §4 OQ-1…OQ-11 | **See §2I** — dispositions updated: OQ-6 → the Emperor's decision (L3); OQ-9 → resolved (L7). |
| §5 A1–A14 | **A1 MODIFIED by R8'** (tip numbers, architect-re-verified); the rest stand. |
| §6 verification commands | **MODIFIED by A-8 + F5** — L2 (`git ls-files -- .ephemeral` empty) becomes a **STANDING** leg, and the release leg is the giter brief. |
| §2C disposition table | **SUPERSEDED in part by §2I.2** — the final marker inventory governs. |
| §2D handoff | **EXTENDED by §2D.1** below. |

---

## 2H. Errata reconciled (architect §13 + findings F1–F6)

| Ref | What was wrong | What the doc set now says | Where |
|---|---|---|---|
| **F1** | The sibling lane was believed to be an unmerged local ref (`d50e47a22`) whose anchors the doc set pinned by line number. **It has ALREADY MERGED and RELEASED as `v0.32.26`** (`49411714d`, 13:12Z) with a HANDOFF commit after it (`772d1e8cb`, 13:21Z) — **41 commits ahead of our base**. `d50e47a22` is an ancestor of `origin/latest`. | Every sibling anchor in design.md §5 / decisions.md §2A.5–2A.6 **was STALE** at the architect's read and was re-pinned at `origin/latest 772d1e8cb` — **re-anchored against our tree at `6e27995e` since, the `[PENDING-REBASE]` marker CLEARED per §2K**: `decide_reclaim_eligibility` `:1292`→`:1448`; `evaluate_liveness` `:880`→`:983`; `evaluate_lane_ownership` `:988`→`:1091`; `lane_ownerships_from_kv_rows` `:1099`→`:1255`; `census_read_is_complete` `:1088`→`:1244`; `compute_ceiling_budget` `:1191`→`:1347`; `select_by_bytes` `:1225`→`:1381`; `max_descendant_mtime` `:172`→`:1814`; `BudgetEntry` `:117`→`:178`; `BUDGET_TABLE` `:171`→`:238`. `BUDGET_TABLE` **already carries a RESERVED row `class_key="ephemeral-dir"`** (`:333-344` @ origin/latest): `measured_bytes=None`, `byte_budget=0`, `measured_label="UNMEASURED"`, guard "reserved — class name held for the `.ephemeral/` commission", needs "owned by the `.ephemeral/` commission (5f863964)"; the policy doc v1.3.0 carries Class 10 `.ephemeral/` UNMEASURED (`:202-206`) + the table row (`:301`); the revision guard pins `"ephemeral-dir": 0` and ten rows in order (`tests/unit/test_resource_threshold_response_revision.py:152-183`). **Merge order is DECIDED: the sibling merged FIRST; we are merge-second** and must merge `origin/latest` before landing (stage freshness guard L1 requires HEAD == the tip). Release slot `v0.32.26` is **TAKEN**. `retire_stage_trees.sh` at origin/latest: **`--ceremony-closed` is a legacy no-op — NOT required to act** (`:36-38`, `:66`). | architecture §0 F1, §1.2 F1 bullet, §2.2, §3.1, §3.7, §8 step 1/5; decisions.md §2G.1 (A-2, A-3, A-8), §2I.2  [HISTORICAL marker — retained as record; not a live open] |
| **F2** | The mandate said "16 bash-only writers". | 16 agents deny both `write_file` and `edit_file`; of those, **13 have `bash` in their allow-list** (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper) and **3 deny `bash` as well** — **`maintenancer`, `project-manager`, `skill-keeper`** — which therefore have **no file-write path at all** through the standard tools. The mandate over-counts by three. | architecture §0 F2, §1.4, §9(b); decisions.md §2G.1 (A-1) and the §2B A1/R1' row's "16 bash-only writers" list — **now 13 + 3** |
| **F3** | The plan's baseline numbers reproduced at `bf4bfde6e`, not at our base. | **Already folded as R8'** (§2B): tree 18,110 / 370.24 MiB; `.agents/` 7,274 / 179.60 MiB (48.5 %); ephemeral-candidate ≈ 3,775 / ≈ 113 MiB (52 % of `.agents/` files, 63 % of its bytes) — re-verified by the architect at `5a4fc688b` (`git ls-files` and `git ls-tree -r` both give 18,110 / 7,274). **The brief's `evidence/ 1,329 / 57.36` row is not reproducible** under three rules and its `.log 698 / 22.74` rule is unknown — report the gap, keep the numbers labelled as the brief's. | decisions.md §2B R8'; architecture §0 F3; inventory.md §1 |
| **F4** | "bash" was treated as the only execution seam. | **FOUR seams**: `bash` (string → shell; list → exec — `daemon/tools/bash.py:1315`, exec `:1506`, shell `:1516`, `input` = stdin; rogue-containment overlay only `:1388-1390`, applied to `command` AND `input`); **`proc_run`** (`daemon/tools/proc_tools.py:1721/:1731`; the same overlay `:2633-2651` — **FAIL-OPEN on import error (N9)**; must not be inherited); **`service_start`** (`daemon/tools/service_tools.py:61` → `service_spawner.py:196` Popen — **no command guard in that track**); **`doc_commit_service`** (daemon-internal git: `:422` `["add","--",*paths]`, `:444` `["commit","-m",msg,"--only","--",*paths]` via `subprocess.run(shell=False)` `:472-474`; its own `DOC_PATH_DENYLIST` `:98-104` lists `.agents/` but **not `.ephemeral/`** — never passes through the bash tool). Plus the four code writers into the project `.agents/` tree (`install_audit.py:53`; `tool_usage_digest.py:55/:104`; `gen_tool_usage_allowlists.py:12`; `checkpoint_metrics.py:420`). | architecture §0 F4, §1.2 holes 15/16/26, §1.4; decisions.md §2G.1 (A-1, A-6) |
| **F5** | "the `.gitignore` rule keeps `.ephemeral/` out of git" was read as a one-time proof. | `.gitignore:68` ignores `test-results/*` — yet **40 files under `test-results/` are tracked** (`git ls-files -- test-results \| wc -l` = 40; `git check-ignore -v` names the rule for a tracked file). An ignore rule neither untracks nor prevents a later `-f`. Therefore **`git ls-files -- .ephemeral` empty must be a STANDING leg** (every gate run + every stage), never a one-time Phase-1 proof; and the gate must refuse ANY `.ephemeral/` path in the delta **regardless of manifest classification**. | architecture §0 F5, §1.2 hole 25, §3.4 leg 4; decisions.md §2G.1 (A-1 hard rule), §2G.9 (§6 row) |
| **F6** | Inventory-surfaced hard-fail gates any redirect/notes must satisfy were not in the ledger. | LCA family-separation classifier `tests/integration/test_lcancheck_family_separation.py:967/:969/:971/:1087` (unclassified ⇒ FAIL); prompt-section integrity regex `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273` (**prompts naming `.ephemeral/...` paths ⇒ FAIL** — the Phase 3 one-line notes must be checked against it, and it must be extended BEFORE any prompt names `.ephemeral/`); stage reads committed `.agents/shared/planning/tool-usage-metrics-p1/*.json` (`stage.sh:506/:558`); project-skill loader confinement (`daemon/services/project_skill_source/manifest.py:150/:168/:216`); deny-list symmetry (`doc_write.py:57-64`, `comment_edit.py:64-71`, `doc_commit_service.py:99` deny `.agents/` ⇒ `.ephemeral/` must be added). | architecture §0 F6, §1.2 hole 26, §13 last bullet; decisions.md §2B R3'/A2 rows; §2I.3 (the still-live prompt-integrity marker) |

---

## 2I. Marker migration + the FINAL `[PENDING-*]` inventory

### 2I.1 Marker migration (retired → replaced by)

| Retired marker | Replaced by | Authority |
|---|---|---|
| `[PENDING-ARCHITECTURE-VERDICT]` | **RULED** — architecture §1–§8 (the eight rulings in §2G.1). | architect |
| `[PENDING-INTERFACE-CONFIRM]` | **`[PENDING-SIBLING-CONFIRM]` S1–S7** (architecture §2.3, each with the unconfirmed assumption our module works under) | architect §2.2–§2.3 |
| `[PENDING-CLASSIFICATION]` | The **"first manifest review candidates" table** — durable-by-default (R2' fail-safe), **no marker remains** | leader L4 |
| `[PENDING-BASELINE-CEREMONY]` | **Resolved** — ONE sealed-prompt amendment ceremony covering BOTH the G2-line rewrite and the pre-merge credential obligation | leader L7 |
| `[PENDING-INVENTORY]` | **Historical only** — the wanderer report landed (inventory.md, 14:00Z) and the folded Manifest class list v1 is canonical | architect A-2 |
| *(new)* `[PENDING-REBASE]` | **CLEARED 2026-12-05** — the giter's fast-forward landed (HEAD `6e27995e`, 66 commits, contains `772d1e8cb`); every sibling anchor re-verified by read against OUR tree and re-pointed (**§2K**); all live occurrences removed from design.md | architect F1 / A-8 → §2K |
| *(new)* `[EMPEROR-DECISION]` | The `ephemeral-dir` byte budget — the janitor's activation switch | leader L3 |

### 2I.2 FINAL inventory

| Marker | Count | Item | Owner |
|---|---|---|---|
| `[EMPEROR-DECISION]` | **×2** | **(1)** The `ephemeral-dir` byte budget — *what byte budget does the `ephemeral-dir` class carry, and what per-agent-subtree share does it authorise?* Until ruled: `byte_budget = 0`, `measured_bytes = None`, `measured_label = "UNMEASURED"`, the janitor ships **measure-only** (`--apply` refuses, rc=2, while `byte_budget == 0`), and the four-file policy bump (doc frontmatter + `agents/ari/skill-set.yaml` version + `EXPECTED_POLICY_VERSION` + the guard's pinned budgets dict) follows the ruling **together** — bumping the doc without the constant makes the drift tripwire skip silently. | **Emperor** (leader L3) |
| `[PENDING-SIBLING-CONFIRM]` | **×7** | **S1** — narrow LOCAL registration override (six conditions) vs a class-scoped "registered managed root" concept in `resolve_registration`; assumption: local override, never for a registered non-canonical worktree. **S2** — liveness scope (ownership leg + OWNER liveness + creator-PID marker; `evaluate_liveness()` NOT applied to residue units); assumption: accepted scope, an unmarked unit is never reclaimed. **S3** — removal order (ours oldest-first over the set `select_by_bytes()` returns; theirs largest-first); assumption: oldest-first over the returned set. **S4** — event transport/append shape (`$XDG_STATE_HOME/ensemble/disk-events.json`? append-only correct?); assumption: append in the `DiskEvent.as_dict()` shape. **S5** — how a `scripts/maintenance/` module obtains the `wt.active.*`/`wt.claim.*` census rows (a census reader DOES exist outside the daemon — `scripts/maintenance/retire_stage_trees.sh:39-42` / `:282-295`; the stated assumption is FACTUALLY WRONG but CONSERVATIVE — the class errs toward reclaiming NOTHING — fail-closed); assumption: that fail-closed posture (blocks removal, not measuring). **S6** — exit code 3 = census-incomplete; assumption: 3 accepted, reserved for census-incomplete. **S7** — the registration is an **in-place EDIT of the reserved `ephemeral-dir` row** with `byte_budget` left at 0 until ruled; assumption: in-place edit accepted. | **Sibling lane** (`sonic/disk-auto-mgmt`, now merged as `v0.32.26`) |
| `[PENDING-REBASE]` | **×0 — CLEARED** | Every sibling anchor the architect verified at `origin/latest 772d1e8cb` (41 commits ahead of our `5a4fc688b`): `decide_reclaim_eligibility` `:1448`; `evaluate_liveness` `:983`; `evaluate_lane_ownership` `:1091`; `lane_ownerships_from_kv_rows` `:1255`; `census_read_is_complete` `:1244`; `compute_ceiling_budget` `:1347`; `select_by_bytes` `:1381`; `max_descendant_mtime` `:1814`; `BudgetEntry` `:178`; `BUDGET_TABLE` `:238`; reserved row `:333-344`; `BUDGET_TABLE_BY_KEY` `:376`; `entry_for()` `:380`; `evaluate_class()` `:425`; `select_for_action()` `:462`; `EXPECTED_POLICY_VERSION` `:111`; `DEFAULT_POLICY_PATH` `:114`; ownership values `:238-241`; registration values `:194-210`; liveness `:212-214`; verdicts `:300-302`; `NO_OWNERSHIP_CLASSES` `:152`; `LANE_OWNED_CLASSES` `:371-373`. **CLEARED 2026-12-05:** the giter's fast-forward landed — HEAD `6e27995e2b16e7aa64d0a1132b670d1554301b71` (66 commits past `5a4fc688b`, contains `772d1e8cb`, tip = the sibling's HANDOFF "re-dispatch #1 (v0.32.27)"). The sibling files are now IN our tree; every anchor was re-verified by read and re-pointed — the canonical map is **§2K** (design.md §14 carries the compact map). | **—** (cleared) |
| `[EMPEROR-DECISION]` (2nd) | **×1** | **(2)** Whether the **A3 write-time credential refusal** enters scope — the plain sentence for the Emperor: *the split ALONE does not stop the incident class* (all three historical exposures are durable-class files the split leaves committed); value-level protection comes from the credential sweep's **runners** (the giter pre-merge leg + the pytest pack), which are **REQUIRED deliverables of this lane**; the write-time refusal **stays deferred unless the Emperor rules otherwise**, and its precondition — the classifier module move — **is met by this lane**. | **Emperor** (review cycle 1, 2026-12-05) |
| **Total live markers** | **9** (2 + 7 + 0) | `[EMPEROR-DECISION]` ×2 · `[PENDING-SIBLING-CONFIRM]` ×7 · `[PENDING-REBASE]` ×0 (cleared). The retired-marker rows in §2I.1/§2I.3 stay as they are — **the migration table is a record, not a live count**. | — |

### 2I.3 Live markers found in the doc set that should have been retired → DEFECTS for the owning workers

Counted across the planning dir at the time of this fold (`[PENDING-INVENTORY]` occurrences): design.md 6, test-strategy.md 1, plan-overview.md 1, prompt-notes.md 1; (`[PENDING-INTERFACE-CONFIRM]`): design.md 8, test-strategy.md 1, plan-overview.md 3, guideline-plan.md 2; (`[PENDING-CLASSIFICATION]`): inventory.md 11, design.md 12, test-strategy.md 5, plan-overview.md 4, guideline-plan.md 2, prompt-notes.md 4; (`[PENDING-BASELINE-CEREMONY]`): design.md 2, test-strategy.md 3, plan-overview.md 5, guideline-plan.md 3, prompt-notes.md 3; (`[PENDING-ARCHITECTURE-VERDICT]`): design.md 6, test-strategy.md 2, plan-overview.md 3, guideline-plan.md 3; (`[OPEN-STAGE-LEG-SHAPE]`): test-strategy.md 2, plan-overview.md 2.

| # | Marker still live | Owner | What must change |
|---|---|---|---|
| 1 | `[PENDING-INVENTORY]` ×9 across design/test-strategy/plan-overview/prompt-notes | design worker; plan-overview owner; prompt-notes owner | The inventory **landed** (inventory.md, 14:00Z) and the folded Manifest class list v1 is canonical ⇒ the marker is **historical only**. Every occurrence becomes a reference to the landed class list.  [HISTORICAL marker — retained as record; not a live open] |
| 2 | `[PENDING-INTERFACE-CONFIRM]` ×14 at fold-1 (measured now: 6 — design.md 3 + test-strategy.md 2 + plan-overview.md 1 + guideline-plan.md 0; case-sensitive `grep -c`, 2026-12-06) — the class is RETIRED; the live replacement is **`[PENDING-SIBLING-CONFIRM]`** S1–S7 | same owners | Replace with **`[PENDING-SIBLING-CONFIRM]` S1–S7**, each carrying the unconfirmed assumption our module works under (architecture §2.3). |
| 3 | `[PENDING-CLASSIFICATION]` ×38 across inventory/design/test-strategy/plan-overview/guideline-plan/prompt-notes | same owners + inventory owner | Replace with the **"first manifest review candidates"** table — durable-by-default (R2' fail-safe), **no marker remains** (leader L4). The five rows: S2 `shared/planning/*/*.{json,tsv,csv,jsonl}`; S5 `{implementation-plan,research}/**`; S6 other-deeper; S11 `shared/metrics/pok-metadata-cap-*.md`; R4 `designer/specs/**`; T1-size (bulk embedded in dated verdicts — size-based demotion is a named follow-up).  [HISTORICAL marker — retained as record; not a live open] |
| 4 | `[PENDING-BASELINE-CEREMONY]` ×16 across design/test-strategy/plan-overview/guideline-plan/prompt-notes | same owners | **Resolved by L7** — ONE ceremony (G2-line rewrite + the pre-merge credential obligation; one baseline regeneration + one seal re-pin).  [HISTORICAL marker — retained as record; not a live open] |
| 5 | `[PENDING-ARCHITECTURE-VERDICT]` ×14 across design/test-strategy/plan-overview/guideline-plan | same owners | **RULED** — replace with the architect's §1–§8 outcomes (architecture §12 also asks two questions the leader answered: L6 and L7).  [HISTORICAL marker — retained as record; not a live open] |
| 6 | `[OPEN-STAGE-LEG-SHAPE]` ×4 across test-strategy/plan-overview | test-strategy owner; plan-overview owner | **Resolved by A5** — the stage leg is a **giter brief, not code** (test-strategy §6 is already rewritten for it; plan-overview Phase 7 still carries the marker).  [HISTORICAL marker — retained as record; not a live open] |
| 7 | `[PENDING-REBASE]` — **RESOLVED 2026-12-05** | — | **CLEARED**: the fast-forward landed (HEAD `6e27995e`, contains `772d1e8cb`), every sibling anchor was re-verified by read against OUR tree and re-pointed with an `@6e27995e` suffix (design.md §5 + §14; canonical map in **§2K**), and all live marker occurrences were removed from design.md. The two remaining mentions in design.md are the historical retirement heading and the "is CLEARED" statement.  [HISTORICAL marker — retained as record; not a live open] |
| 8 | `[EMPEROR-DECISION]` — **0 occurrences in the doc set** | leader / plan-overview owner | The byte-budget question must carry the marker **and its exact question** (leader L3). |
| 9 | `[PENDING-SIBLING-CONFIRM]` — **0 occurrences outside `architecture-recommendation.md`** | same owners as #2 | S1–S7 must be spread into the design/test-strategy/plan-overview/guideline docs, or the sibling never sees them. |
| 10 | The design/test-strategy/plan-overview/guideline docs carry the **leader fold (REV-2) but NOT the architect's 8 rulings** (their `grep -c architect` hits are anticipatory references, not adopted rulings) | design worker; test-strategy owner; plan-overview owner; guideline-plan owner | A **REV-3 fold** is owed: A-1 (settled-index rule + merge-family range check + `.ephemeral` hard rule + four seams + C-reduced), A-3 (one key `ephemeral-dir` edited in place; `byte_budget == 0` interlock), A-4 (overlay semantics + daemon-shipped default + broken-layer rule), A-5 (kill-switch semantics — **D-7's report-only clause struck**), A-7 (shadow by NEWER + contextual allowlist + mirror sub-budget), A-8 (merge-first release order). |

---

## 2J. Reconciliation table (for the reviewer)

### 2J.1 The architect's eight rulings

| Architect ruling | design.md section | test-strategy section | guideline section | plan-overview phase |
|---|---|---|---|---|
| **A-1** D-4 A-extended + D + C-reduced | §3.4 (gate surfaces — the settled-index rule, merge-family range check, `.ephemeral` hard rule, four seams; §2.9 bash side) — **REV-3 owed** | §2.5 `test_git_commit_guard.py`; §4 mutation matrix (hole legs) — **REV-3 owed** | §4 "the rules that bite" (the bash seam and the four seams) — **REV-3 owed** | Phase 1 (guard) + Phase 2 (bash write-side) |
| **A-2** pending slots filled | §1.5 class list (→ the folded class list) + §4.4 markers — **REV-3 owed** | §2.1 classification cases (the canonical class list) — **REV-3 owed** | §1/§10 source-of-truth pointers — **REV-3 owed** | Phase 0 (inventory ingest — landed) + Phase 2 (manifest) |
| **A-3** the janitor as a class | §5 (module, one key, allocation, age, ordering, legs, tap, `--apply` interlock) — **REV-3 owed** | §2.6 `test_disk_class_ephemeral.py` — **REV-3 owed** | §6 evidence discipline — **REV-3 owed** | Phase 5 (janitor module) **[SUPERSEDED cycle 3 by M2 / T5.4: the registration (a)+(c) + the stamp re-pin land ATOMICALLY with the module IN THIS BRANCH; only (b) rides the Emperor's budget bump — see this ledger :1151 and plan-overview.md:156-159.]** |
| **A-4** the manifest (two layers, overlay, daemon default) | §1.3/§1.4/§2.7 (loader, precedence, fail-loud, cache) — **REV-3 owed** | §2.1 (overlay/precedence/opt-out cases) + a new doc-parity tripwire — **REV-3 owed** | §3 enablement steps (the manifest path + the default) — **REV-3 owed** | Phase 1 (manifest v1) + Phase 2 (loader) |
| **A-5** kill-switch semantics | §9.1–§9.3 (the three-row table; **§9.2's report-only clause STRUCK**) — **REV-3 owed** | §2.1/§2.4 kill-switch cases (M-GUARD-3 pins the old prose — **must be re-pinned**) — **REV-3 owed** | §2 states + §3 enablement steps (the three rows verbatim) — **REV-3 owed** | Phase 2 (config + kill-switch) |
| **A-6** credential-gate integration | §6 (the daemon module + the release-lane legs) — **REV-3 owed** | §2.7 extension legs (nine shapes + negative control, now importing the daemon module) — **REV-3 owed** | §5 verification & probe — **REV-3 owed** | Phase 4 (credential-gate extension) + Phase 3 (the giter pre-merge prompt amendment) |
| **A-7** read side + walk allowlist | §2.6.1 shadow-by-**NEWER**; §2.6.3 contextual allowlist + mirror sub-budget; §2.3.2 COW amendments — **REV-3 owed** | §2.3 read-side tests (shadow rule, `+` marker, sub-budget `stopped_reason`) — **REV-3 owed** | §4 (the read rule) — **REV-3 owed** | Phase 2 (read-through/listing + allowlist arms) |
| **A-8** the stage-only release leg | §7.1 (Phase G) + §8 (the receipt set) — **REV-3 owed** | §6 (the stage leg as a giter brief) — **REV-3 owed** | §7 rollback + §9 status — **REV-3 owed** | Phase 7 (giter brief, no promote) |

### 2J.2 The leader's seven rulings

| Leader ruling | design.md section | test-strategy section | guideline section | plan-overview phase |
|---|---|---|---|---|
| **L1** git hook → v2 | §11.2 Q-G (currently "OUT (v1)" → **v2 follow-up**) — **REV-3 owed** | §9 Q-G row — **REV-3 owed** | §1 doctrine / §10 pointers — **REV-3 owed** | Phase 7 / a named v2 follow-up |
| **L2** break-glass → none | §9.4 (no runtime escape hatch; disk-first) — **REV-3 owed** | §2.4 (no override mechanism) — **REV-3 owed** | §4 (the rule that bites) — **REV-3 owed** | Phase 2 (manifest override is the only lawful reclassification) |
| **L3** byte budget → Emperor | §5.2 (the honest interim values) — **REV-3 owed** | §2.6 (`--apply` refuses at 0) — **REV-3 owed** | §9 status — **REV-3 owed** | Phase 5 (measure-only) + the Emperor's ruling |
| **L4** `[PENDING-CLASSIFICATION]` → durable-by-default | §1.5 + §4.3 — **REV-3 owed** | §2.1 (the classification cases) — **REV-3 owed** | §1 doctrine — **REV-3 owed** | Phase 1/2 (the manifest ships `durable` + `pending: true`) |
| **L5** marker sidecar → v1.1 | §5.3 (no marker ⇒ not reclaimable in v1) — **REV-3 owed** | §2.6 — **REV-3 owed** | §9 status — **REV-3 owed** | Phase 5 (v1.1 follow-up) |
| **L6** guard trigger → both | §3.4 (the trigger set) — **REV-3 owed** | §2.5 + §4 (the trigger legs) — **REV-3 owed** | §4 — **REV-3 owed** | Phase 1 (guard) |
| **L7** ONE sealed-prompt ceremony | §3.4 + §7.1 step 3 (the ceremony now covers both obligations) — **REV-3 owed** | §9 (the ceremony row) — **REV-3 owed** | §3 enablement steps — **REV-3 owed** | Phase 3 (prompt/doc notes + the ONE ceremony) |

---

## 2D.1 Post-architect status (appended — §2D above is unchanged)

**What the architect filled (8 items, all ruled):** the bash write-side mechanism (tripwire = trigger; reconciler relocates NEW untracked only, report-only for MODIFIED tracked; measured cost 60–130 ms per triggered call); the commit-intent guard's verdict against the four A1 constraints — now settled-index rule + merge-family range check + a manifest-independent `.ephemeral/**` hard rule + four seams, with 26 holes named; the sibling interface (D4 PROTECT vocabulary + `BudgetEntry` shape extracted at `origin/latest 772d1e8cb` — **re-anchored against our tree at `6e27995e`, the `[PENDING-REBASE]` marker CLEARED per §2K**); the `[PENDING-CLASSIFICATION]` rows (durable-by-default, L4); the sealed-baseline ceremony (ONE, L7). [HISTORICAL marker — retained as record; not a live open]

**What remains — exactly TWO marker classes** (as of the rebase, 2026-12-05): `[EMPEROR-DECISION]` ×1 (the `ephemeral-dir` byte budget); `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7, each with the unconfirmed assumption our module works under). **The third class, `[PENDING-REBASE]`, is CLEARED** — the giter's fast-forward landed (HEAD `6e27995e`, 66 commits, contains the architect's `772d1e8cb`), the sibling files are now IN our tree, and every sibling anchor was re-verified by read and re-pointed (**§2K**; design.md §14). Everything else is now closed or is a named follow-up (L1 git hook v2; L5 marker sidecar v1.1; the write-time credential detector).

**What the reviewer must NOT re-litigate:** the R1–R8 core rulings and their superseding set (R1'–R8' + A1–A6 + C1–C2); the manifest shape (two layers, id-keyed overlay, field-wise inheritance, unmatched ⇒ durable, daemon-shipped default); the gate surfaces (bash-seam guard at commit + `stage.sh` exit-78 at release + Close Gate as detector + the credential sweep + the giter pre-merge leg); the class list (the folded Manifest class list v1, `inventory.md:288-345`); the per-checkout root determination (anchor-derived); the janitor's identity (ONE key `ephemeral-dir`, edited in place; measure-only until the Emperor rules); the kill-switch's three rows (absent/`1` ⇒ ON+ENFORCING; `0` ⇒ router OFF, gate STILL ENFORCING and LOUDER; garbage ⇒ ON + ERROR; no value yields report-only); no history rewrite / no promote / no sibling-file touching outside the documented registration patch.

**Reviewer focus (what IS newly open or changed):** the A-1 hole inventory (26 holes, accepted residuals: run-time payloads, stash/bundle/`push <url>` egress, out-of-daemon commits); the A-3 local registration override (the ONE place a sibling veto is relaxed — six conditions, receipt-recorded); the A-5 kill-switch row table; the A-7 shadow-by-newer rule and the mirror sub-budget; the A-8 merge-first release order; and §2I.3's ten defects owed by the doc owners.

---

*Addendum appended 2026-12-05 by the decisions planner (architect fold). Sections §1–§7, §2A–§2F are unchanged; this block adds §2G, §2H, §2I, §2J and the §2D.1 status block. `architecture-recommendation.md` is BINDING where it rules. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — re-anchor at HEAD `6e27995e`)

> **Placement note.** §1–§7, §2A–§2J are unchanged. The only edits inside earlier blocks are the two the commission named: the **§2I final-marker inventory** and the **§2D.1 status block**, both of which now record `[PENDING-REBASE]` as CLEARED. This block adds **§2K** — the canonical anchor map. [HISTORICAL marker — retained as record; not a live open]

---

## 2K. Re-anchor record (HEAD 6e27995e, 2026-12-05)

### 2K.1 The rebase facts (verified by read at HEAD)

| Fact | Value | Verification |
|---|---|---|
| Our worktree HEAD | **`6e27995e2b16e7aa64d0a1132b670d1554301b71`** | `git rev-parse HEAD` |
| Tip commit | `docs(sonic): HANDOFF — re-dispatch #1 (v0.32.27): both blockers fixed, the acceptance proof, and the new untested/risks` | `git log --oneline -1` |
| Distance from the design baseline | **66 commits** (`git rev-list --count 5a4fc688b..HEAD`) | fast-forward of our branch |
| Contains the architect's read point | **`772d1e8cb` IS an ancestor of HEAD** (`git merge-base --is-ancestor`) | the architect's anchors are reachable from our tree |
| The sibling's files | **now PRESENT** in our tree: `disk_class_budget.py`, `disk_reclaim_eligibility.py`, `disk_velocity.py`, `disk_inflight_detector.py`, `retire_stage_trees.sh` | `ls scripts/maintenance/` |
| Marker | **`[PENDING-REBASE]` CLEARED** — every sibling anchor re-verified by read against OUR tree and re-pointed with the `@6e27995e` suffix | §2K.2 + §2K.3  [HISTORICAL marker — retained as record; not a live open] |

### 2K.2 The canonical anchor map (sibling + own-tree)

Status values: **SAME** (value and line number unchanged), **MOVED** (line number moved, content unchanged), **CONFIRM-CHANGED** (content changed — read the note), **CONFIRM-ABSENT** (the anchor does not exist at our HEAD).

| # | Anchor | architect @772d1e8cb | **ours @6e27995e** | Status | Verified by read |
|---|---|---|---|---|---|
| 1 | `disk_class_budget.py` `EXPECTED_POLICY_VERSION` | `:111` | **`:123`** | MOVED | grep `^EXPECTED_POLICY_VERSION` |
| 2 | `disk_class_budget.py` `DEFAULT_POLICY_PATH` | `:114` | **`:126`** (first mention `:72`) | MOVED | grep `^DEFAULT_POLICY_PATH` |
| 3 | `disk_class_budget.py` `NO_OWNERSHIP_CLASSES` | `:152` | **`:164`** | MOVED | grep `^NO_OWNERSHIP_CLASSES` |
| 4 | `disk_class_budget.py` `resolve_ownership` | `:155-166` | **`:167`** | MOVED | grep `^def resolve_ownership` |
| 5 | `disk_class_budget.py` `class BudgetEntry` | `:178` | **`:222`** | **CONFIRM-CHANGED** (see §2K.3-B) | grep `^class BudgetEntry` |
| 6 | `disk_class_budget.py` `BudgetStatus` (WITHIN/OVER/UNKNOWN) | `:109-114` | **`:213-218`** | MOVED | grep `^class BudgetStatus` |
| 7 | `disk_class_budget.py` `BUDGET_TABLE` literal (open / close) | `:171` / `:257` | **`:285` / `:424`** | MOVED | grep `^BUDGET_TABLE`; `^]` |
| 8 | `disk_class_budget.py` reserved `ephemeral-dir` row | `:333-344` | **`:386-399`** (`class_key=` at `:387`) | **CONFIRM-CHANGED** (see §2K.3-B) | sed `:386-399` |
| 9 | `disk_class_budget.py` `LANE_OWNED_CLASSES` / `CLASS_KEYS` / `BUDGET_TABLE_BY_KEY` / `entry_for` | `:371-373` / `:374` / `:376` / `:380` | **`:428` / `:431` / `:433` / `:437`** | MOVED | grep |
| 10 | `disk_class_budget.py` `evaluate_class` / `select_for_action` | `:425` / `:462` | **`:482` / `:519`** | MOVED | grep `^def` |
| 11 | `disk_class_budget.py` ceiling wording / "never quote a percentage" | `:20-22` / `:42` | **`:20-22` / `:42`** | SAME | sed |
| 12 | `disk_class_budget.py` `__post_init__` UNMEASURED branch | `:130-134` | **`:238-242`** | MOVED | sed `:235-241` |
| 13 | `disk_class_budget.py` unmeasured-class precedent ("recorded HONESTLY") | `:250-256` | **`:421-422`** | MOVED | grep `recorded HONESTLY` |
| 14 | `disk_class_budget.py` unruled-class precedent | `:355-361` | **`:391-392`** | MOVED | grep `reserved` |
| 15 | `disk_reclaim_eligibility.py` REGISTRATION_* values | `:194-210` | **`:248-264`** | MOVED | grep `^REGISTRATION_` |
| 16 | `disk_reclaim_eligibility.py` LIVENESS_* values | `:212-214` | **`:266-268`** | MOVED | grep `^LIVENESS_` |
| 17 | `disk_reclaim_eligibility.py` OWNERSHIP_* VALUES | `:238-241` | **`:292-295`** | MOVED | grep `^OWNERSHIP_` |
| 18 | `disk_reclaim_eligibility.py` `NOT_APPLICABLE` | `:271` | **`:325`** (`OWNERSHIP_NOT_APPLICABLE`) | MOVED | grep |
| 19 | `disk_reclaim_eligibility.py` UNPUSHED_* values | `:297` | **`:350-352`** | MOVED | grep `^UNPUSHED_` |
| 20 | `disk_reclaim_eligibility.py` verdicts | `:300-302` | **`:384-386`** | MOVED | grep `^RECLAIMABLE\|^REFUSED` |
| 21 | `disk_reclaim_eligibility.py` `DEFAULT_STALE_AFTER_S` | `:308` | **`:392`** | MOVED | grep `^DEFAULT_STALE_AFTER_S` |
| 22 | `disk_reclaim_eligibility.py` `resolve_registration` | `:727` | **`:866`** | MOVED | grep `^def resolve_registration` |
| 23 | `disk_reclaim_eligibility.py` `evaluate_liveness` | `:983` | **`:1122`** | MOVED | grep `^def evaluate_liveness` |
| 24 | `disk_reclaim_eligibility.py` `evaluate_lane_ownership` | `:1091` | **`:1230`** | MOVED | grep `^def evaluate_lane_ownership` |
| 25 | `disk_reclaim_eligibility.py` `census_read_is_complete` | `:1244` | **`:1383`** | MOVED | grep `^def census_read_is_complete` |
| 26 | `disk_reclaim_eligibility.py` `lane_ownerships_from_kv_rows` | `:1255` | **`:1394`** | MOVED | grep `^def lane_ownerships_from_kv_rows` |
| 27 | `disk_reclaim_eligibility.py` `evaluate_unpushed_commits` | `:1297` | **`:1436`** | MOVED | grep `^def evaluate_unpushed_commits` |
| 28 | `disk_reclaim_eligibility.py` `compute_ceiling_budget` | `:1347` | **`:1552`** | MOVED | grep `^def compute_ceiling_budget` |
| 29 | `disk_reclaim_eligibility.py` `select_by_bytes` (+ largest-first sort) | `:1381` (sort `:1398`) | **`:1586`** (sort **`:1609`**, `key=lambda c: (-c.bytes, c.path)`) | MOVED | sed `:1605-1615` |
| 30 | `disk_reclaim_eligibility.py` `decide_reclaim_eligibility` | `:1448` | **`:1653`** | MOVED | grep `^def decide_reclaim_eligibility` |
| 31 | `disk_reclaim_eligibility.py` `protected: bool = False` | `:1456` | **`:1662`** | MOVED | sed |
| 32 | `disk_reclaim_eligibility.py` registration blocker | `:1481-1484` | **`:1694-1697`** | MOVED | sed `:1694-1697` |
| 33 | `disk_reclaim_eligibility.py` `protected:path_is_in_the_protected_set` blocker | `:1486-1487` | **`:1699-1700`** | MOVED | grep |
| 34 | `disk_reclaim_eligibility.py` `unpushed:<n>_commits` blocker | `:1516-1517` | **`:1730-1733`** | MOVED | sed |
| 35 | `disk_reclaim_eligibility.py` `resolve_registration` verdict docstring block | `:768-772` | **`:877-880`** | MOVED | sed |
| 36 | `disk_reclaim_eligibility.py` `max_descendant_mtime` (+ clobber note) | `:1814` (`:1817-1821`) | **`:2040`** (**`:2043`**) | MOVED | grep `^def max_descendant_mtime` |
| 37 | `disk_reclaim_eligibility.py` ceiling wording | `:72-75` | **`:79-82`** | MOVED | grep `CEILING` |
| 38 | `disk_velocity.py` contract / window / samples / sustained / cadence / peak / headroom / horizon / kinds / defaults / `evaluate_velocity` / `parse_event` / `parse_events` | `:161/:171/:173/:175/:177/:179/:181/:189/:210/:223/:797/:567/:610` | **SAME** (all) | SAME | grep |
| 39 | `disk_velocity.py` `DiskEvent.as_dict()` | `:542-564` | **`:542-563`** (the class is still `:542`; the `:373` match is `RateBand.as_dict` — a different dataclass) | SAME | grep `^class` + awk |
| 40 | `disk_inflight_detector.py` `ENGAGED_INSTANCE_STATES` / `TERMINAL_INSTANCE_STATES` / `DEFAULT_IDLE_GRACE_S` / `RECENT_LANE_WINDOW_HOURS` | `:535` / `:541` / `:589` / `:612` | **SAME** (all) | SAME | grep |
| 41 | `retire_stage_trees.sh` "ceremony" / "held" / `git worktree remove` | `:17` / `:45` / `:66` | **SAME** (all three) | SAME | grep |
| 42 | `retire_stage_trees.sh` legacy no-op note / `--ceremony-closed` arg / held check / removal | `:36-38` / — / `:122`, `:167-168` / `:189` | **`:72-74`** / **`:113`** / **`:343-364`** (method `:343`, docstring `:346`), AXIS 3 use `:401-402`, reasons `:431-437` / **`:581-582`** | MOVED | grep + sed |
| 43 | policy doc PROTECTED PATHS | `:100` | **`:100`** | SAME | grep `^## PROTECTED PATHS` |
| 44 | policy doc D4 Guard / THE TWO EXCEPTIONS | `:165` / `:169` | **`:157`** / **`:161`** | MOVED | grep |
| 45 | policy doc `.ephemeral/ commission (5f863964)` substring | `:149` | **`:201`** | MOVED | grep |
| 46 | policy doc **our class** heading + table row | "Class 10" `:202-206` + `:301` | **"Class 8 — the `.ephemeral/` class name — not-executable" `:198-203`** + table row **`:311`** | **CONFIRM-CHANGED** (see §2K.3-A) | grep `^### Class` |
| 47 | policy doc frontmatter version | `:2` | **`:2`** (`version: 1.3.0`) | SAME | sed |
| 48 | `test_disk_class_budget.py::test_drift_tripwire` (skip predicate) | `:281-323` (`:281-291`) | **`:372-429`** (skip predicate **`:354-361`**); **NEW** `test_drift_tripwire_executability` **`:430`** | **CONFIRM-CHANGED** | grep `^def test_drift` |
| 49 | `test_resource_threshold_response_revision.py` pins | `:152-183` | **`:48`** (`"ephemeral-dir": "not-executable"`), **`:65`** (class-key order), **`:280`** (`test_budget_table_has_ten_rows_and_the_pinned_budgets`), **`:297`** (`"ephemeral-dir": 0`), plus NEW executability tests `:301` / `:326` | MOVED + CONFIRM-CHANGED | grep |
| 50 | `test_disk_executor_family_declaration.py` `NEW_MEMBERS` / `NON_EXEC_NEW` | `:34-41` / `:43-47` | **`:33`** / **`:41`** | MOVED | grep |
| 51 | `executor_family.sh` `executor_family_paths()` / heredoc / strict-census comment / exec-path heredoc EOF | `:99` / `:99-122` / `:141-143` / — | **`:99`** / **`:99-126`** (EOF `:126`; `disk_inflight_detector.py` `:116`, `run_disk_inflight_detector.sh` `:121`) / **`:149`** / **`:179`** | MOVED | sed |
| 52 | `daemon/tools/upgrade_journal.py` `EXECUTOR_FAMILY_PATHS` | `:5276` | **`:5276`** | SAME | grep |
| 53 | `scripts/upgrade/lib.sh` `PIPELINE_SCRIPTS_REV` | `:105` | **`:105`** (value now `239dce4ff66d55ad8290224174f31633866664ae`) | SAME (line) | grep |
| 54 | `PIPELINE_SCRIPTS_FLOOR_COMMIT` | `:4932` | **`:4932`** — in **`daemon/tools/upgrade_tools.py`** (the architect's `scripts/upgrade/upgrade_tools.py` does NOT exist); value `239dce4ff…` | SAME (line) | grep |
| 55 | `daemon/tools/proc_tools.py` `_systemctl_guard` import | `:2633-2651` | **`:2623`** | MOVED | grep |
| 56 | `scripts/upgrade/stage.sh` `stage_scripts_pin_advance` call | `:1081-1121` | **`:1096`** (the function def moved `:653` → **`:659`** in `executor_family.sh`) | MOVED | grep |
| 57 | `scripts/upgrade/stage.sh` NO FLIP / describe / tool-usage / docs-guidelines / payload note | `:78` / `:203` / `:506`,`:558` / `:336` / `:487` | **SAME** (all five) | SAME | grep |
| 58 | `tests/unit/tools/test_prompt_section_reference_integrity.py` operational-path regex block | `:255-273` | **`:255-272`** (`OPERATIONAL_AGENTS_PATHS_RE` at `:255`; `_is_operational_agents_path` `:270-272`) — **SAME**, and it lists NO `.ephemeral/` arm ⇒ F6's "extend BEFORE any prompt names `.ephemeral/`" stands | SAME | sed `:250-272` |
| 59 | `tests/integration/test_lcancheck_family_separation.py` classifier sites / docstring / fail-set | `:967`/`:969`/`:971` / `:1087` | **SAME** (`:967`/`:969`/`:971` classifier; `:1087` fail-set); the DOCSTRING lines moved to `:944`/`:946`/`:948` | SAME (sites) | grep |
| 60 | `tests/unit/test_filesystem_walk_guardrails.py` allowlist trio test | `:160-197` | **`:160-197`** (assertion `:188`) | SAME | sed |
| 61 | `daemon/services/project_skill_source/manifest.py` naive join / expected_prefix / agents_dir | `:150` / `:168` / `:216` | **SAME** (all three) | SAME | sed `:144-216` |
| 62 | `agents/giter/workflow.md` landing-order sentence / Close Gate / ORDER / G2 CLEAN / landing Steps 6-7 / Step 8 | `:96` / — / — / `:102` / `:191-192` / — | **`:97`** / `:98` / `:100` / **`:102` (SAME)** / **`:191-192` (SAME)** / **`:193`** | MOVED (partly) | grep |
| 63 | `daemon/tools/_systemctl_guard.py` `__all__` / `_scan_segments` / `_scan` / `_is_shell_stdin_line` | `:180` / `:839` / `:950` / `:1051-1068` | **`:180`** / **`:839`** / **`:950`** / **`:1052`** | SAME (first three) | grep |
| 64 | `daemon/api.py` health surface | `~:7175` | **`:7174-7175`** (`@api_router.get("/health")` `:7174`, `health_check` `:7175`) | SAME | grep |
| 65 | `daemon/tools/filesystem.py` `:142/:909/:979/:1110/:1334/:1430/:1430/:1467/:1758/:1819/:1875/:1971/:1978/:1985/:1991/:2420/:2458/:2466` · `bash.py` `:1315/:1379/:1506/:1516` · `doc_commit_service.py` `:98/:422/:444` · `prompt_artifacts.check_write` `:265` · credential scan `:545/:557/:591/:894` · the four code writers `:53/:55/:420/:12` · `context_tools.py` `:24` · `.gitignore` `:58/:68` · `PACKS.md` credential row `:6328` | as cited | **SAME (all)** | SAME | grep |
| 66 | **The M4 CORRECTION — the served-set widening (the manifest's canonical classes changed)** | manifest v1: planning-evidence subdirs EPHEMERAL (inventory S4) | **manifest v1: the WHOLE `.agents/shared/planning/**` subtree is DURABLE** — the `planning` live_views root is `project_scoped` at `.agents/shared/planning` with **no `required_rel_subpath` and no `allowed_extensions`** (`daemon/config.py:5594-5661`; `daemon/services/live_views.py:60-70`, `:1099-1100`, `:1141`, `:1205-1208`), so the ENTIRE subtree is served; with **no `.ephemeral` fallback root** in v1 (leader M4) **nothing under that served root may be redirected**. Accepted cost: **749 files / 19.22 MiB + 1,663 files / 48.90 MiB stay committed**, with the **~2.9 MiB of pixels a sub-line, not the whole cost**. | **CONFIRM-CHANGED** — supersedes inventory S4's ephemeral class for the served subtree; design.md §1.7 M4 correction (`:144`) + §4.5; ledger §2C OQ-3 row and §2L M4 row corrected | grep `daemon/config.py` + `live_views.py` |

### 2K.3 CONFIRM-CHANGED rows (content changed — not a line shift)

**A — THE POLICY DOC RENUMBERED OUR CLASS: it is CLASS 8, not Class 10.**
At @6e27995e: `### Class 8 — the `.ephemeral/` class name — not-executable` (`resource-threshold-response.md:198`); the guard substring `.ephemeral/ commission (5f863964)` sits at `:201`; the table row is at `:311`; the table gained an **Executability** column (`:302`). **Class 9 is now the 36 /tmp clones** and **Class 10 is leak detection** (`:213`) — so the architect's registration patch (b) target "Class 10 (`:202-206`)" is **STALE** and is retargeted to **Class 8 (`:198-203`) + table row (`:311`)** in design.md §5.4(b). The heading suffix "not-executable" and the "keep `.ephemeral/ commission (5f863964)`" guard are recorded there. **A NEW reserved sibling class `leak-detection`** (not-executable, budget 0) now exists — a home for our deferred write-time credential detector (leader A3 / §2G A-6).

**B — `BudgetEntry` gained a NINTH FIELD: `executability: str = NOT_EXECUTABLE`** (`disk_class_budget.py:233`; validated in `__post_init__` `:235-237`; the reserved `ephemeral-dir` row carries `executability=NOT_EXECUTABLE` at `:394`). The architect's patch (a) diff **predates** the field ⇒ our in-place EDIT **must preserve** it (our janitor module is a non-exec `.py`, like `disk_inflight_detector.py` — hence `executor_family_paths()`, NOT `exec_paths()`); dropping it would raise `ValueError: invalid executability` in `__post_init__`. The sibling also added `test_drift_tripwire_executability` (`:430`) and the revision-guard pin `"ephemeral-dir": "not-executable"` (`test_resource_threshold_response_revision.py:48`). design.md §2.2's shape list, §5.4's patch (a) diff, the drift-tripwire description and the revision-guard description were all updated accordingly.

**C — SLOT HAZARD (confirmed locally): BOTH `v0.32.26` AND `v0.32.27` tags EXIST.** `v0.32.26` is the sibling's release; `v0.32.27` is its re-dispatch #1 — and our HEAD's tip commit IS that HANDOFF ("re-dispatch #1 (v0.32.27)"). **Both are TAKEN.** Our slot resolves **at push time** via `git ls-remote --tags origin` (POK `release-02-fetch-tag-clobber-two-locals`); **never assume either**. Recorded in design.md §7.6 and §14.4.

### 2K.4 Marker status after the re-anchor

| Marker | Before | After |
|---|---|---|
| `[PENDING-REBASE]` | ×1 (anchor set) | **×0 — CLEARED** (all live occurrences removed from design.md; the two remaining mentions are the historical retirement heading and the "is CLEARED" statement)  [HISTORICAL marker — retained as record; not a live open] |
| `[EMPEROR-DECISION]` | ×1 | ×1 — unchanged (the `ephemeral-dir` byte budget) |
| `[PENDING-SIBLING-CONFIRM]` | ×7 | ×7 — unchanged (S1–S7) |

**Total live markers: 9** (2 + 7 — `[EMPEROR-DECISION]` ×1 + `[EMPEROR-DECISION, NEW]` ×1 + `[PENDING-SIBLING-CONFIRM]` ×7). The design doc's own re-anchor record is **design.md §14** (compact map); the canonical map is this table.

---

*Addendum appended 2026-12-05 by the decisions planner (re-anchor turn). §1–§7 and §2A–§2J are unchanged except the two named edits (§2I inventory row + §2D.1 status). Every anchor in §2K.2 was re-verified by read at HEAD `6e27995e`. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — review cycle 1, fold 1/3)

> **Placement note.** §1–§7, §2A–§2K are unchanged, with the single named exception: the **§2I.2 final-marker inventory** now carries **TWO** `[EMPEROR-DECISION]` items and the corrected total (the retired-marker rows in §2I.1/§2I.3 stay as they are — **the migration table is a record, not a live count**). This block adds **§2L** — the dispositions of record for the reviewer's delta re-review.

---

## 2L. Review cycle 1 fold (2026-12-05) — dispositions of record

### 2L.1 The verdict, as filed

**Review artifact:** `plan-review.md` (423 lines — cycle-1/2/3 delta sections included; N-1…N-9 verified, D-1 carried) — reviewer v2 (controller), Mode 🔴 Deep-Review via the `plan-review` skill. **Council:** governor `5f696041-d2c6-48a8-a559-d05ca6ed1ce8` (`review-council-ephemeral-split`); councilors **`agentic`** (86 tool messages) and **`coding`** (73+); **2 rounds**; read-only conduct attested (`bash`/`read_file` only — no write/edit tools, no children, no git).

**VERDICT: 🔴 CRITICAL GAPS.** Withhold sign-off until the must-fix list lands in the docs. **Every item is a DOC EDIT — no redesign.** Both councilors judge the architecture **SOUND** and the core mechanisms **BUILDABLE** (the review's own one-liner: "a post-resolve router at the two write sites, a fail-closed commit guard with no report-only state, an anchored `/.ephemeral/` rule with a standing `git ls-files` leg, and a measure-only janitor that edits the sibling's reserved row in place — but it is **not ready for the approver**").

**The council label disagreement, surfaced as a FACT OF THE REVIEW (not a disagreement about our substance):** `agentic` → CRITICAL GAPS (7). `coding` → APPROVED-WITH-NOTES — **but `coding` itself confirmed CG-2 and CG-6 as new critical gaps and agreed CG-1/CG-5 are real; its label did not move with its findings.** On substance the council converged: **six items both confirm as must-fix**, plus **two the governor ruled must-fix (M6, M7)**. The reviewer concurs with CRITICAL GAPS.

### 2L.2 The review's five feasibility spot-checks (the evidence the next reviewer should re-use)

| # | Subject | The review's finding | Evidence the councilors actually read |
|---|---|---|---|
| 1 | **Bash-seam commit-intent guard** | **CONDITIONAL** (both) | Pre-spawn seams exist before any commit lands: `daemon/tools/bash.py:1505-1524` (exec `:1506` / shell `:1516`, after env assembly `:1472-1481`); `proc_run` (`daemon/tools/proc_tools.py` def `:2593`; spawn `:1719-1739` / `:2633-2651`; guard site `:2632-2647`, **fail-open today**); `service_start` (`daemon/tools/service_tools.py:200`, `:257-263` → `service_spawner.py:196-205`, **no command guard in that track**); `doc_commit_service.py` allowlist `:88-91`, denylist `:98-104`, add `:422`, `commit --only` `:444`, subprocess `:472-480`. The range check works for `merge --no-ff <rev>`; **not** for `pull` (M7); as specified it cannot see `.ephemeral/**` (M6). The scanner to reuse is private (`_systemctl_guard.py:180-196`, `_scan_segments` `:839`, `_scan` `:950`) ⇒ **Q-A before Phase 1**. The settled-index justification holds, but it is unconditional (SE-2). |
| 2 | **`_resolve_within_workdir` hook** | **The OVERVIEW claim is FALSE; the DESIGN placement is FEASIBLE** (both) | `filesystem.py:909-959`; callers `:1978`/`:2458`/`:1440`/`:1349`; glob `:1537` & grep `:2190` via `_resolve_search_root` `:979` (relative-only delegation `:1026-1027`); scoped branch `:935`. design §2.3's hooks verified against `check_write` `:1985`/`:2466`, mkdir `:1991`, lock `:1997`, atomic writers `:1819`/`:1875`. |
| 3 | **Classifier move** | **FEASIBLE with conditions** (both) | `PINNED_NET_SHAPES` `:164-177` (nine plain tuples); `scan_tree` `:557-588`; `tracked_files` `:545-554`; `REPO_ROOT` `:138` (location-derived ⇒ needs a parameter); TOKEN parts `:148`; digest `:156-158` ⇒ shipped code (disclose); control monkeypatch `:1311` ⇒ retarget; the parity test **exists** (`coding` retracted "no parity test") — test-strategy.md:349-355 + plan-overview.md:140. |
| 4 | **Janitor reuse + reserved row** | **FEASIBLE** (both) | `decide_reclaim_eligibility` `disk_reclaim_eligibility.py:1653-1663`; registration blocker `:1694-1697` (any verdict ≠ NOT_REGISTERED blocks ⇒ **confirms S1's override is needed**); D4 `:1699-1700`; unpushed `:1728-1735`; `select_by_bytes` `:1586-1591` (largest-first `:1609`, skips non-fitting); `max_descendant_mtime` `:2040`; `evaluate_liveness` `:1122`; `evaluate_lane_ownership` `:1230`; `census_read_is_complete` `:1383`; `compute_ceiling_budget` `:1552`. `disk_class_budget.py`: `BudgetEntry` `:222` (`executability` `:232`); reserved row `:386-399` (`class_key` `:387`, NOT_EXECUTABLE `:394`); `LANE_OWNED_CLASSES` `:428`; `entry_for` `:437`. **No sibling test pins the wording** (`test_resource_threshold_response_revision.py:48`, `:258`, `:277`, `:280-298`) ⇒ the in-place edit is safe. |
| 5 | **Kill-switch value space** | **FEASIBLE — no value reaches report-only, given exact-match parsing** (both) | unset ⇒ ON enforcing · `"1"` ⇒ ON · `"0"` ⇒ router + reconciler OFF, gate **STILL ENFORCING** + ERROR + health `ephemeral_redirect:"off"` · garbage (`yes`, `off`, `false`, `" 0"`, `00`) ⇒ ON + ERROR · `""` — **DISPUTED** (now ruled: garbage ⇒ ON + ERROR). The bash `env` overlay is not a channel (`bash.py:1379-1387`). **Every degradation row is REFUSE.** |

### 2L.3 The boundary the review did NOT verify (its own words — not findings)

The 40 tracked `test-results/` files (F5 trap), the taken slots v0.32.26/27, the HEAD sha, the baseline totals, commit `001aa21e3` — accepted from the plan text; `resolve_registration` / `evaluate_lane_ownership` bodies — grep-only, not read; PyInstaller packaging / import cost for the moved classifier; external CI for the credential pack; `daemon/api.py:7175` carries the endpoint, not yet the field. *"These are NOT findings; they are the boundary of what this review proved. Any of them may move a severity once checked."*

### 2L.4 Must-fix disposition table (M1–M8)

| ID | The gap (one line) + the review's evidence | The leader's ruling where a choice existed | WHERE IT LANDED | Marker |
|---|---|---|---|---|
| **M1** | **Router placement.** plan-overview T2.1 said "implement the router in `_resolve_within_workdir`" — a resolver shared with reads, no read/write discriminator; absolute glob/grep roots bypass it (`filesystem.py:909-959`; write `:1978`/`:2458`, read `:1440`, list `:1349`; glob `:1537`/grep `:2190` via `_resolve_search_root` `:979`, abs bypass `:1026-1027`; scoped `:935`; precedent `prompt_artifacts.py:18-19`). | **The ledger's position stands** (§2.1, §2A D-2): the redirect is a **post-resolve hook at the two WRITE call sites** (`:1978→:1985`, `:2458→:2466`); the resolver stays **resolution/boundary only**; the read side is §2.6. | **design.md:193** — "The design §2.3 placement is the correct one; plan-overview T2.1 was wrong and must be corrected against it" (design §2.3's site table `:188-189`). **[RE-STAMPED cycle 2 (2026-12-05): CLOSED — plan-overview.md:114 T2.1 REWRITTEN: "POST-RESOLVE HOOKS at the two WRITE call sites — `write_file` `:1978→:1985`, `edit_file` `:2458→:2466` — placed BEFORE `check_write`; `_resolve_within_workdir` stays RESOLUTION-ONLY". Planner re-read line 114.]** | — (settled) |
| **M2** | **Executor-family sequencing.** T5.1 creates `scripts/maintenance/disk_class_ephemeral.py`; T5.4 deferred the census declarations to "merge-second" ⇒ the STRICT census goes RED ⇒ "net-new reds = 0" unattainable (`tests/unit/test_disk_executor_family_declaration.py:103-113`; `executor_family.sh:146-155`). | **Ruled**: merge-order is obsolete (the sibling merged; **we are merge-second**) ⇒ land the declaration + the stamp re-pin **ATOMICALLY with the module in-branch**; **never** scope the census test to skip undeclared files (`coding`'s alternative "weakens a detector to fit a sequencing defect" — **REJECTED**). | **design.md:1433** (§5.4 rewritten — re-verify the landed-in cell reads the atomic in-branch posture; the designer is correcting it in this same fold). **[RE-STAMPED cycle 2: CLOSED — plan-overview.md:156 T5.4 "Land the census/registration edits (a)+(c) ATOMICALLY with the module in this branch ((b) is NOT in the ceremony — it rides the Emperor's budget bump)"; :159 "Planned file edits (atomic in-branch)"; the census test is NOT weakened (`assert not missing`). The retired merge-order clauses were NOT yet gone at this fold (plan-overview `:52`/`:226`/`:236`/`:279`/`:173` survived) — **RETIRED in the addendum fold**: every site now states the ATOMIC IN-BRANCH posture (the patch (a)+(c) lands with the module at Phase 5; (b) rides the Emperor's budget bump; the after-merge form would leave the executor-family member undeclared ⇒ strict census RED through Phase 6, and scoping the census is REJECTED). Planner re-read :156-:159.]** | — (settled) |
| **M3** | **Outcome (c) overclaimed.** Router/guard classify PATHS, not VALUES; **all three historical exposure files are durable-class** under manifest v1 ⇒ the split would have prevented none of them (`inventory.md:349`, `:368`; design §1.6/§1.7 keep dated result docs committed; §3.4; §6.4 defers the write-time refusal). | **Ruled (leader)**: reword outcome (c) + the closing statement; the split shrinks the diff and moves bulk out of git; **VALUE protection = the sweep RUNNERS** (T4.3 at test/pre-merge/stage) — a **required deliverable**; tell the Emperor plainly and ask whether A3 enters scope. | **design.md:747** (the plain sentence for the Emperor), **design.md:1156** (closing statement item 3), **design.md:1418** (disposition row). **[RE-STAMPED cycle 2: CLOSED — plan-overview.md:19 (c) now reads "HONESTLY (M3): the router and the guard classify **PATHS, not VALUES**. All three real historical exposure files are **durable-class** under manifest v1, so the split would have prevented **none** of them … VALUE protection comes from the credential sweep's runners — the giter pre-merge leg + the pytest pack — which are REQUIRED deliverables (T4.3)". Planner re-read line 19.]** | — (settled) |
| **M4** | **Dropped live_views finding.** `shared/planning/*/{pixels,screenshots,…}/**` classified ephemeral, but `/views/planning` serves only the committed tree ⇒ redirected screenshots 404; marked "planner's call" twice, never picked up (`daemon/config.py:5594-5639`; `daemon/services/live_views.py:64-66`, `:1099-1100`, `:1141`; 0 hits for `live_views` in design/decisions/overview/test-strategy before this fold). | **Ruled (leader), then CORRECTED by the M4 correction (2026-12-05)**: **reclassify the served subdirs DURABLE in manifest v1** (the smallest fix) — no `.ephemeral` fallback root in v1. **The correction widens the served set:** the `planning` live_views root has **no `required_rel_subpath` and no `allowed_extensions`** (`daemon/config.py:5594-5661`) ⇒ the **ENTIRE `.agents/shared/planning/` subtree is served** ⇒ **NOTHING under it may be redirected** ⇒ the whole `shared/planning/**` subtree is **DURABLE in manifest v1**. Accepted cost: **749 files / 19.22 MiB + 1,663 files / 48.90 MiB stay committed**; the **~2.9 MiB of pixels is a sub-line, not the whole cost**. | **design.md:144** (the M4 note in §1.7), **design.md:1419**, **design.md:1470** ("reclassify served subdirs durable in v1 (smallest fix)"). | — (settled) |
| **M5** | **Kill-switch test name.** `test_no_value_yields_report_only` reads as the STRUCK defect (name in test-strategy.md:230, :422, :436). | **Ruled**: rename at all three sites, e.g. `test_no_value_of_switch_yields_report_only_gate`, docstring "for every value the gate is ENFORCING". | **design.md:1032** (the rename instruction, §10). **[RE-STAMPED cycle 2: CLOSED — test-strategy.md:270 "`test_no_value_of_switch_yields_report_only_gate` — **RENAMED per review M5** (the old name read as the STRUCK defect)"; :129 the ruling; :510/:514 the mutation cells updated. The old name survives only in retired-quoted rows. Planner re-read :270/:129/:510/:514.]** | — (settled) |
| **M6** | **Merge-range pathspec.** `-- .agents/` can never return `.ephemeral/**` ⇒ hard rule #25 has no input at the pre-origin point; the docs disagree (plan-overview.md:102 has no limiter); the guard's index/untracked legs specify NO pathspec (`architecture-recommendation.md:117`, `test-strategy.md:219`); `TestMergeFamilyRangeCheck` has 5 tests, **none with a `.ephemeral` path**. | **Ruled must-fix (governor)**: **drop the limiter** (or use `-- .agents/ .ephemeral/`); **specify the index/untracked legs' pathspecs explicitly** (no limiter); add `test_merge_range_with_ephemeral_first_segment_is_refused`; **allow `D` status**. *`coding`'s defence ("gitignored, so tracked files cannot exist in a merge") is exactly the trap the plan's own L2 leg exists for (F5: 40 tracked despite an ignore rule).* | **design.md:447-455** (the M6 block: limiter dropped; pathspecs specified; the new test named; `D` allowed; F5 quoted). **[RE-STAMPED cycle 2: CLOSED — test-strategy.md:130/:157-162 (limiter DROPPED → `-- .agents/ .ephemeral/`; `test_merge_range_with_ephemeral_first_segment_is_refused` named; `D` allowed; index/untracked pathspecs explicit); the self-contradictory cell at :445 is GONE (O-2 landed). Planner re-read :157-162 and :445.]** | — (settled) |
| **M7** | **`git pull` + settled-index scope.** `pull` IS in the merge-family list (both confirmed) and the giter's sealed Step 3 runs `git pull origin latest` on every landing (`agents/giter/workflow.md:188`, `:97`, `:131-132`; 8 `git pull` + 12 `git add -A`/`.` refs across `agents/**/*.md`). The settled-index rule is unconditional and daemon-wide — absent from the §7.2 risk list. | **Ruled**: (a) the guard **REFUSES `git pull`** in a checkout carrying a project `.agents/`/`.ephemeral/` root, with the fix line **`git fetch origin latest && git merge --no-ff origin/latest`** — folded into the **ONE ceremony**; the ceremony's edit list **gains `agents/giter/workflow.md:188`**; (b) the settled-index rule is **active ONLY in checkouts with a project `.agents/`/`.ephemeral/` root** (⇒ **Q-C resolved**: INERT elsewhere), and **unconditional on index content within such checkouts**. | **design.md:456-462** (the M7 block, both (a) and (b); the scope rule at `:460`). **[RE-STAMPED cycle 2: CLOSED — plan-overview.md:129/:132-133 (the `pull` refusal + the `git fetch origin latest && git merge --no-ff origin/latest` fix line + the `:188` ceremony item); :186 "SE-2 (RULED): the settled-index rule is ACTIVE ONLY in checkouts with a project `.agents/` or `.ephemeral/` root"; :361/:367 RULED/INERT; design.md:458-460/:851. Planner re-read :129/:186/:361/:367.]** | — (settled) |
| **M8** | **Classifier module API.** The parity test EXISTS (`coding` retracted) but the plan is SILENT on: the `repo_root` parameter (`REPO_ROOT` is module-level, location-derived, `:138`), the control test's `tracked_files` monkeypatch retarget (`:1311`), the public function names (`:148` TOKEN parts-assembled; `:156-158` the pinned digest). | **Ruled (spec refinement)**: add to design §6 — **API names + a `repo_root` PARAMETER** replacing the module-level `REPO_ROOT`; the control test's monkeypatch retarget; **keep TOKEN parts-assembled**; **disclose** that the pinned digest moves into shipped code. | **design.md:464** (the §6 additions) + **design.md:1422** (disposition row). **[RE-STAMPED cycle 2: CLOSED — plan-overview.md:142 "T4.1 **N-1 (parameterised)**: … A `repo_root` ARGUMENT replaces the module-level `REPO_ROOT`"; design.md:1271-1274 "M8 — Classifier module API (executed; CG-2 CLOSED)": the public function names in `daemon/services/credential_literal_scan.py` + "`repo_root` is a PARAMETER, not a module constant"; :1280 the module move. Planner re-read :142/:1271-1274/:1280.]** | — (settled) |

### 2L.5 Must-add dispositions — the review's lower-severity list, PROMOTED to must-fix

| # | The item | WHERE IT LANDED | Status |
|---|---|---|---|
| 1 | **`.gitignore` rule committed and on the integration tip BEFORE any T2.x** (exit criterion; deliverable 7's "no window where a secret reaches the committed tree" needs the explicit ordering proof) | **design.md:482** — "**Exit criterion (must-add — reviewer lower-severity):** the `.gitignore` rule (`/.ephemeral/`) MUST be committed and on the …" | LANDED (design); the plan-overview Phase-1 exit criterion is **owed by the plan-overview owner** |
| 2 | **`pending: true` in the manifest schema** (used at 10+ sites, absent from design §1.5's schema) | **design.md:103** (schema now lists `class` ∈ {ephemeral, durable, disabled} …) and the class rows at **design.md:135-137** carry `durable (pending: true)` | LANDED |
| 3 | **Kill-switch `""` ⇒ garbage ⇒ ON + ERROR** (an explicit row) | **design.md:1430** (disposition row → §9.2) and **design.md:998** (the three-row kill-switch table) | LANDED |
| 4 | **Q1 — the kill-switch parsing (leader-ruled NO-STRIP; the row's original "Exact-match-after-strip" wording is SUPERSEDED by this ruling)** — exactly `0` ⇒ router/reconciler OFF (gate still ENFORCING + ERROR); **EVERY OTHER value — including `""`, `" 0"`, `0.0`, `false`, `off` — ⇒ ON + ERROR**; exact match on the RAW value (NO strip); read once at boot from the PROCESS environment (the bash tool-call `env` overlay is not a channel); the boot read site = the daemon's start path; the tripwire emits at `0` (the OFF row's fix line = manual `mkdir -p .ephemeral/<rest> && mv …`) | plan-overview.md:119 (T2.6 **"Q1 NO-STRIP RULE"**) + design.md:1009 (**"Kill-switch parsing (Q1, RULED NO-STRIP)"** — the same three-value table) | LANDED (design + plan-overview). **Planner re-read plan-overview.md:119 and design.md:1009.** |
| 5 | **Patch (a) rewritten** — change ONLY `guard`/`needs`/`provenance`; preserve `class_key` / `measured_bytes=None` / `byte_budget=0` / `executability`; **`needs` must not cite the row's own guard** (it cites `:391-392` today — the row's own guard line) | **design.md:1431** (the disposition row: "Patch (a) text — `executability=NOT_EXECUTABLE,` duplicates the kwarg; change ONLY guard/needs/provenance TEXT") + **design.md:1432** (→ §5.4) | **[RE-STAMPED cycle 2: CLOSED (CG-1 closed) — design.md:674 now shows `executability=NOT_EXECUTABLE,` as a CONTEXT line, not a `+` line (⇒ no duplicate kwarg ⇒ no SyntaxError); design.md:685 `needs` cites `disk_class_budget.py:421-422` — the sibling's real unmeasured-class precedent — no longer its own guard `:391-392`. Planner re-read design.md:674 and :685.]** |
| 6 | **`_atomic_write_bytes` needs `mkdir(parents=True)` on a fresh mirror + the `write_file(append=True)` COW seed rule** | **design.md:216** (mkdir) and **design.md:217** (the append COW rule) | LANDED |
| 7 | **`CROSS_AGENT_PATH_RE` widened (BOTH regexes) before any prompt edit** | **design.md:484** + **design.md:1034** + the plan-overview T3.1 ordering ("Extend the prompt-section-reference-integrity regex" **first**) | LANDED (design + plan ordering) |
| 8 | **`byte_budget == 0` tripwire until the Emperor rules** | **design.md:621** + the patch (a) text at **design.md:690** | LANDED |
| 9 | **Refusal text "REFUSED … mv, do NOT rm"** (G2 says "discard your own scratch") | **design.md:218** | LANDED |
| 10 | **F-21(b) sha pin → pin CONSTRUCTS, not shas** (the sha pin goes RED at stage after the Phase-7 merge) | **design.md:1036** + **design.md:1436** | LANDED |
| 11 | **~16 undefined mutation rows → define or drop with a note** (M-ALLOW-1 / M-LCA-1 / M-PROMPT-1 referenced in §7, absent from §4) | **test-strategy.md:526** (the mutation table now names them: `M-ALLOW-1, M-LCA-1, M-PROMPT-1` under `ephemeral_allowlist_arms_test`) | LANDED (test-strategy) |
| 12 | **V-13 vs F-17 / note (5) reconciled** | **test-strategy.md:32** (V-13 CHANGED at the rebase: the sibling's modules are now IN our tree at `6e27995e`) — but **test-strategy.md:451 (F-17) still says "the sibling's modules are absent on our base"** | **[RE-STAMPED cycle 2: CLOSED — test-strategy.md:535 F-17 now carries "**HISTORICAL NOTE (reconciled with V-13, review cycle 1):** at the design baseline `5a4fc688b` the sibling's modules were ABSENT from our tree; **the fast-forward landed, so at HEAD `6e27995e` they are present**". Planner re-read test-strategy.md:535.]** |
| 13 | **OI-11 — measure with ownership UNKNOWN; exit 3 only for apply** (no census reader ⇒ `census_read_is_complete` False ⇒ the whole pass is a no-op ⇒ nothing measured ⇒ acceptance (f) unmeetable) | **design.md:1054** (the leader's open-question rulings) + the S5 row in §2L.8 below | LANDED **[S5 rationale corrected (approver 002 C-1): a census reader DOES exist outside the daemon (`scripts/maintenance/retire_stage_trees.sh:39-42`, `:282-295`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply` (design.md:635; §2O B3).]** |
| 14 | **The `evidence/*` → `evidence/**` glob defect** (74 nested files would be unmatched ⇒ durable under `evidence/*`) | **design.md:114** (`raw/**`, `assets/**`, **`evidence/**`**, `<dated-run-dir>/**`) and **design.md:129** (`tester/RESULTS/evidence/**`) | LANDED (the manifest uses `**`); the "74 nested files" provenance note is **owed by the design worker** |
| 15 | **The live-marker count mismatch (9 vs 8)** | **decisions.md §2I.2** (updated this fold: **two** `[EMPEROR-DECISION]` items; total **9** = 2 + 7 + 0) | LANDED (this fold) |
| 16 | **design §3.4 "WARNING" paragraph vs the table's "REFUSE"** | **design.md:466** — "the fail-closed table (architect §1.3) is authoritative — every…" | LANDED |
| 17 | **`gen_tool_usage_allowlists.py:12` is a DOCSTRING; `--out` is required (`:369`, `:390-392`); the committed snapshot (`stage.sh:506-509`) ⇒ EXEMPT** | **design.md:771** (the §6.5 row now reads **EXEMPT** with the full evidence) + **design.md:1438** / **:1489** (the disposition rows) — **and this ledger is corrected in the same pass** (`:584`, `:674`) | **RESOLVED — the contradiction is closed on BOTH sides** (design.md §6.5 corrected; this ledger corrected). Verified by read: `scripts/gen_tool_usage_allowlists.py:12` is a **docstring example**; `--out` is **REQUIRED** (`:369`/`:390-392`, `error: --out is required`); `scripts/upgrade/stage.sh:506-509` reads the committed `allowlists.json` and ships it as the release payload ⇒ **EXEMPT, not re-pointed**. The other three writers stand: install-audit `daemon/services/install_audit.py:53` **RE-POINT**; tool-usage digest `daemon/services/tool_usage_digest.py:55/:104` **RE-POINT**; `daemon/checkpoint_metrics.py:420` `tool-categories.json` **EXEMPT** (missing ⇒ every category folds into the reserved bucket; `stage.sh` reads it committed at `:506`/`:558`). [CORRECTED iteration 002 — the count is ONE re-pointed + THREE exempt (tool_usage_digest EXEMPT — already ignored, `.gitignore:96`)] |
| 18 | **Shadow-by-NEWER tie-break → prefer the mirror + a `shadow_tie` log** | **design.md:249** (§2.6.1 — the tie row) + **design.md:1437** | LANDED |
| 19 | **Deliverable 8's "no single AFTER number" stated in §8.6** | **design.md:1440** (→ §8.6 revised) | LANDED |

**Pre-cycle-2 reading: 19 items — 16 LANDED, 3 OPEN** (no. 5 patch (a) text, no. 12 the F-17 residual conflict, no. 17 the §6.5 `gen_tool_usage_allowlists` contradiction) — each OPEN item named its owning worker. **[RE-STAMPED cycle 2: **19 items — ALL 19 LANDED, 0 OPEN** as of cycle 2 — no. 5 (patch (a) text) CLOSED at design.md:674/:685; no. 12 (V-13/F-17) CLOSED at test-strategy.md:535; no. 17 (the §6.5 `gen_tool_usage_allowlists` contradiction) CLOSED earlier (design.md:771 + this ledger's §2B R5' row / §2D item 8). Planner re-read design.md:674/:685, test-strategy.md:535 and design.md:771.]** [CORRECTED iteration 002 — the count is ONE re-pointed + THREE exempt (tool_usage_digest EXEMPT — already ignored, `.gitignore:96`)]

### 2L.6 CG-3 — LEADER RULED: the Phase-3 prompt-edit ownership split

**The review's disagreement, left standing and then ruled.** `agentic`: plan-overview T3.2/T3.3 lists `agents/*` notes + `agents/giter/workflow.md` + `agents/.prompt-artifacts.sha256` as edits **in this lane**, while prompt-notes says the tree "is never edited by a worker" and test-strategy leg BC-2 asserts a ceremony record only a human lane can produce (`filesystem.py:1985`/`:2466`; `prompt_artifacts.py:11-19`). `coding`: "the plan is consistent — Phase 3 applies the drafts via the prompt-versioning lane and the ONE sealed ceremony." **Governor judgment (the reviewer concurs):** unresolved on the text; the ACTION is identical under both readings.

**THE RULING — this lane DELIVERS:**
1. **The regex widening** (tests) — `CROSS_AGENT_PATH_RE` BOTH regexes, before any prompt names `.ephemeral/`;
2. **The guideline text** (`docs/guidelines/guideline-ephemeral-split.md`);
3. **The prompt-notes TEXT** — all 31 one-line notes, exact (prompt-notes.md is the draft register);
4. **ONE ceremony REQUEST** whose edit list = **`agents/giter/workflow.md:102`** (the G2 line) **+ `agents/giter/workflow.md:188`** (Step 3 `git pull` → fetch+merge, per M7) **+ the pre-merge credential obligation** (the runnable pack `test/packs/credential_literal_scan_test.sh`).

**THE PROMPT-VERSIONING LANE APPLIES (not this lane):** the `agents/**` edits themselves, the **baseline regeneration**, the **seal re-pin**, and the **DB approval** — the sealed tree refuses agent writes at `filesystem.py:1985`/`:2466` via `prompt_artifacts.py`. **Patch (b) (the policy-doc row) is NOT in the ceremony** — it rides the Emperor's budget bump.

**Consequences:** plan-overview **T3.2/T3.3 must list the two deliverable sets separately**; **BC-2 becomes a VISIBLE-SKIP until the ceremony lands** (test-strategy owner). **[RE-STAMPED cycle 2: LANDED — the reviewer's cycle-2 note "CG-3 appears in no planning doc" is no longer true: CG-3 (the SE-1 one-voice violation) was found in plan-overview/design/guideline and is CORRECTED in cycle 2 — plan-overview.md:144 (T4.3 "**CG-3 (one runner):** wire the giter pre-merge leg … The stage-time credential sweep is a **NAMED FOLLOW-UP** (SE-1: the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg)"); design.md:1280 (the module-move paragraph carrying the same one-runner posture); guideline-plan.md's §3/§4 text rewritten to the one-runner wording. The two deliverable sets are listed separately in plan-overview T3.2 (notes TEXT) vs T3.3 (the ONE ceremony). BC-2 = visible-skip. Planner re-read plan-overview.md:144 and design.md:1280.]**

### 2L.7 Scope rulings (SE-1…SE-4) — as the leader ruled

| Ref | The review's scope-expansion flag | The leader's ruling |
|---|---|---|
| **SE-1** | Classifier into `daemon/services/` + a stage-time sweep in `stage.sh` (+~54 s, a new stage failure mode) + the giter pre-merge ceremony — deliverable 6 asks only *whether* the gate scans `.ephemeral/`, while the plan elsewhere insists on **zero `stage.sh` change**. | **IN/OUT split, with "zero stage.sh credential change" stated consistently:** the classifier move and the **giter pre-merge leg** are IN; the **stage-time sweep in `stage.sh` is OUT** for v1 — so the plan must say "zero stage.sh credential change" in ONE voice. |
| **SE-2** | The commit-intent guard as daemon-wide git policy (every project / agent, including repos without `.agents/`). | **= M7(b)**: the settled-index rule is **active ONLY in checkouts with a project `.agents/`/`.ephemeral/` root** and **INERT elsewhere** (⇒ Q-C resolved) — daemon-wide only in wording, scoped in behaviour. |
| **SE-3** | The read-side + walk engine (shadow by mtime, listing union, contextual hidden-dir rule, `stopped_reason`) — the substrate from the 2026-09-23 16 GB walk incident (`filesystem.py:1191-1197`). | **Minimized for v1** (allowlist arm + shadow + union; the walk-root union stays **v1.1** per Q-D); the **v1.1 list** is: walk-root union (Q-D), the router-written marker sidecar (L5), the write-time credential refusal (A3, if the Emperor rules), **and — CG-5 (M4 v1.1 follow-up, MUST-ADD, cycle 2): v1.1: a **confined `.ephemeral` served root** — an `.ephemeral` fallback under the `planning` live_views root, project-scoped, serving only the mirror subtree behind its own passcode lane, never exposing ephemeral content publicly — recovers the 19.22 MiB planning-evidence cost. Deferred in v1 because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral — potentially secret-bearing — content behind the public passcode lane. Owner: leader/architect.** (Landed: design.md:855; plan-overview.md:55 item (viii). Planner re-read design.md:855 and plan-overview.md:55.) |
| **SE-4** | Janitor / executor growth — within deliverable 5; measure-only keeps the risk low. | **IN SCOPE** — measure-only keeps the risk low; the D4 protect class and the five legs are inherited, never reimplemented. |

### 2L.8 Open-question rulings (E) — one row each

| Ref | Question | THE RULING | Where it landed |
|---|---|---|---|
| **[EMPEROR-DECISION] (1)** | The `ephemeral-dir` byte budget | **Ship MEASURE-ONLY** (`--apply` refuses at `byte_budget == 0`); the Emperor is asked **ONCE the janitor can measure** — **OI-11 still holds — the pass measures with ownership UNKNOWN; exit 3 only on `--apply`** (approver 002 C-1 CORRECTS the rationale: a census reader DOES exist outside the daemon — `scripts/maintenance/retire_stage_trees.sh:39-42`, `:282-295` — so the pass is never a no-op; design.md:635; §2O B3). | design.md:1054 + **§2L.9** below |
| **[EMPEROR-DECISION] (2) — NEW** | Does the **A3 write-time credential refusal** enter scope? | **Recommendation: stay DEFERRED** — and tell the Emperor plainly that the split alone does not stop the incident class; its **precondition (the classifier module move) IS met by this lane**. | design.md:1054 + **§2L.9** below |
| **S1** | Registration verdict blocks reclaim | **Verify the verdict BY READ in a fixture before Phase 5**; the override is **inert under measure-only** (`disk_reclaim_eligibility.py:1694-1697`). | §2I.2 S1 row (assumption unchanged) |
| **S2** | Liveness scope | **ACCEPT** (an unmarked unit is never reclaimed). | §2I.2 S2 row |
| **S3** | Oldest-first | **ACCEPT** — and **document that `select_by_bytes` skips non-fitting entries** (`:1586-1591`, `:1609`). | §2I.2 S3 row (assumption unchanged) |
| **S4** | Append to `disk-events.json` | **ACCEPT**. | §2I.2 S4 row |
| **S5** | No census reader | **Measure proceeds with ownership UNKNOWN; exit 3 only for apply.** | design.md:1054 + §2I.2 S5 row |
| **S6** | Exit code 3 = census-incomplete | **ACCEPT**. | §2I.2 S6 row |
| **S7** | The registration is an in-place EDIT of the reserved row | **ACCEPT** — in place, `byte_budget` stays 0, **landed with the module** (= M2's atomic landing). | design.md:1417 (M2) + §2I.2 S7 row |
| **Q-A** | Bash scanner reuse | **Extract `_scan_segments` into a shared module, behaviour-preserving** (before Phase 1). | design.md §3.4 (the guard block) |
| **Q-B** | Executor-family merge conflict | **Combine both sets, re-pin once** (= M2). | design.md:1417 |
| **Q-C** | Checkout without `.agents/` | **INERT** — redirect no-op, no refusal (= M7(b) scope). | design.md:460 |
| **Q-D** | Walk-root union | **v1.1**. | §2L.7 SE-3 |
| **Q-I** | Scoped grep stale anchoring | **OUT OF SCOPE** — pre-existing hazard (POK `skill-scope-01-anchor-is-stale-tree`). | §2L.7 SE-3 |
| **Release slot** | v0.32.26 / v0.32.27 taken | **Resolved AT PUSH TIME, ≥ v0.32.28 — never planned against a number.** | design.md:1469 + §7.6 + §14.4 |

### 2L.9 The updated `[EMPEROR-DECISION]` list — NOW TWO ITEMS

**Item 1 — the `ephemeral-dir` byte budget.**
*Question, verbatim:* **"What byte budget (bytes) authorizes reclamation for the `ephemeral-dir` class, and what per-agent-subtree share does it authorise?"**
*Posture:* ship **MEASURE-ONLY** — `byte_budget = 0`, `measured_bytes = None`, `measured_label = "UNMEASURED"`, `--apply` refuses (rc=2) while `byte_budget == 0`; the four-file policy bump (doc frontmatter + `agents/ari/skill-set.yaml` version + `EXPECTED_POLICY_VERSION` + the guard's pinned budgets dict) follows the ruling **together**. OI-11: the janitor MEASURES with ownership UNKNOWN (never a no-op); exit 3 only on `--apply` (design.md:635; §2L.8; §2P.1). A census reader exists outside the daemon (`retire_stage_trees.sh:283-295`) — the 'no census reader ⇒ whole pass no-op' rationale is RETIRED (cap fold, BL-2). **The byte-budget question CAN be put to the Emperor as soon as the janitor's first measure pass has run** (not 'unmeetable'). *Owner: **Emperor**.*

**Item 2 — NEW: whether the A3 write-time credential refusal enters scope.**
*The plain sentence for the Emperor:* **the split ALONE does not stop the incident class.** All three real historical exposures are durable-class files the split leaves committed (`inventory.md:349`, `:368`); value-level protection comes from the credential sweep's **runners** — the **giter pre-merge leg** and the **pytest pack** — which are **REQUIRED deliverables of this lane**. The write-time refusal **stays deferred unless the Emperor rules otherwise**, and its precondition — the classifier module move — **IS met by this lane** (the classifier and the `.ephemeral/` enumeration move to a daemon module; the test imports it). *Owner: **Emperor**.*

**Marker bookkeeping:** §2I.2's inventory now reads **`[EMPEROR-DECISION]` ×2**, **`[PENDING-SIBLING-CONFIRM]` ×7**, **`[PENDING-REBASE]` ×0 (cleared)** — **total live markers 9**. The retired-marker rows in §2I.1 and the §2I.3 defect list stay as they are: **the migration table is a record, not a live count.**

### 2L.10 Review-cycle pointer — the delta the next reviewer reads

**[RE-STAMPED cycle 2 (2026-12-05): line counts re-measured — `architecture-recommendation.md` 411 · `decisions.md` 1289 · `design.md` 1516 · `guideline-plan.md` 549 · `inventory.md` 516 · `plan-overview.md` 442 · `prompt-notes.md` 162 · `research-findings.md` 101 · `test-strategy.md` 689 — plus the review artifact `plan-review.md` 246 — **re-measured by `wc -l` AT STAMP TIME; the doc set is live (the parallel owners keep folding), so re-measure before quoting** The fold-1 snapshot's counts (… `decisions.md` 1073 … `design.md` 1490 · `guideline-plan.md` 465 · `inventory.md` 455 · `plan-overview.md` 403 · `prompt-notes.md` 113 · `research-findings.md` 89 · `test-strategy.md` 583 … `plan-review.md` 154) are kept in this sentence as the fold-1 record.]**

**This fold touched:** decisions.md **§2L (new)** + **§2I.2** (inventory: two `[EMPEROR-DECISION]` items, total 9). **The parallel workers' folds (not mine) touched:** design.md §1.5/§1.7 (M4, `pending: true`), §2.3 (M1 note), §2.3.2 (mkdir + append COW), §2.6.1 (`shadow_tie`), §3.4 (M6/M7/Q-A, WARNING-vs-REFUSE), §5.4 (patch (a)/(b) retarget, Class 8, `executability`), §6 (M8 classifier API), §7.6 + §8.1 (slot), §8.6 (no single AFTER number), §9.2 (kill-switch rows), §10 (test pointers), §11.1 (E rulings), §12/§13 (disposition tables), §14 (re-anchor record); plan-overview.md T3.1/T4.x (regex-first, classifier API); test-strategy.md §2.5/§4 (kill-switch rename instruction, mutation rows).

**[RE-STAMPED cycle 2: the reviewer's cycle-2 list is STALE — as of cycle 2 there are **ZERO open M-items**: **M1** CLOSED (plan-overview.md:114 T2.1 REWRITTEN), **M2** CLOSED (:156-:159 atomic in-branch), **M3** CLOSED (:19 the PATHS-not-VALUES reword), **M4** CLOSED-in-v1 (§1.7 M4 correction; the v1.1 confined-`.ephemeral` served root is a NAMED FOLLOW-UP at plan-overview.md:55 (viii) / design.md:855 / this ledger's §2L SE-3 row), **M5** CLOSED (test-strategy.md:270 the rename), **M6** CLOSED (test-strategy.md:130/:157-162; the :445 self-contradiction gone), **M7** CLOSED (plan-overview.md:129/:132-133/:186/:361/:367), **M8** CLOSED (plan-overview.md:142; design.md:1271-1274/:1280). All three cycle-1 "OPEN must-adds" are CLOSED: patch (a) text (design.md:674/:685 — CG-1), the F-17 residual (test-strategy.md:535), the §6.5 `gen_tool_usage_allowlists` contradiction (design.md:771 + this ledger :584/:675). CG-3's two deliverable sets are LANDED (plan-overview.md:144 T4.3 one runner; T3.2/T3.3 split). **The two `[EMPEROR-DECISION]` items remain the only open decisions.** The cycle-2 verdict (🔴 CRITICAL GAPS REMAIN — 5 criticals, 2 notable) is addressed by this fold and the owners' cycle-2 edits; the delta reviewer should re-verify against **§2M below.]** [CORRECTED iteration 002 — the count is ONE re-pointed + THREE exempt (tool_usage_digest EXEMPT — already ignored, `.gitignore:96`)]

---

*Addendum appended 2026-12-05 by the decisions planner (review cycle 1, fold 1/3). §1–§7, §2A–§2K unchanged except the named §2I.2 inventory edit. `plan-review.md` and `architecture-recommendation.md` read in full and cited as given; every "WHERE IT LANDED" entry was verified by reading the current doc. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — review cycle 2, fold 2/3)

> **Placement note.** §1–§7, §2A–§2L are unchanged except the in-place re-stamps this fold made inside §2L (M1/M2/M3/M5/M6/M7/M8 rows; must-add rows #4/#5/#12; the must-add count line; the CG-3 consequences line; the SE-3 row's v1.1 list; the §2L.10 line-count and delta rows) — each re-stamp is a bracketed `[RE-STAMPED cycle 2: …]` clause appended INTO the cell, with the pre-fold text preserved. This block adds **§2M** — the cycle-2 fold record.

---

## 2M. Cycle-2 fold record (2026-12-05) **[N-numbers here are CYCLE-2 items — distinct from §2N's cycle-3 N-numbers; read by section]**

**Review input:** `plan-review.md:158-246` — "Delta re-review — cycle 1": fresh governor council `4c001aef-f6e0-463d-bb14-aa2b93c6fd0a` (`review-council-ephemeral-split-c1`), councilors `agentic` + `coding`, Round 0 + one targeted Round 1. **VERDICT: 🔴 CRITICAL GAPS REMAIN — 5 criticals (all text edits, no redesign), 2 notable must-fix, 8 optional.** Label disagreement surfaced again: `agentic` → "APPROVED-WITH-NOTES — four CRITICAL gaps must close before the approver signs"; `coding` → "CRITICAL GAPS REMAIN"; substance identical — *not signable as-is*; the governor adopted CRITICAL GAPS REMAIN. **Scope expansion vs SE-1..SE-4: none.** Integrity: both baseline md5s unchanged; the wanderer block (`inventory.md:7-230`) md5-matches; no file differed at review time.

Every row below: the cycle-2 item → where it landed (doc + final line) → the planner's verification (each cited line was re-read by this planner before recording) → status.

| Item | Where it landed (doc + final line) | Planner's verification | Status |
|---|---|---|---|
| **CG-1** — patch (a) diff adds a duplicate `executability=` kwarg (⇒ `SyntaxError`); `needs` cites its own guard | **design.md:674** — `executability=NOT_EXECUTABLE,` is now a **CONTEXT line** (no `+` prefix); **design.md:685** — `needs` cites `disk_class_budget.py:421-422` (the sibling's real unmeasured-class precedent), not `:391-392` | re-read design.md:674 and :685 | **CLOSED** |
| **CG-2** — three reconciliation rows certify fixes the text does not carry (`guideline-plan.md:281` must-add #5 re-close / `:279` M8 re-close / `:285` "CLOSED AS OF THIS FOLD" [re-pointed cycle 3 — cycle-2 insertions shifted the lines; `:284` is blank]; `design.md:1426`) | **design.md:1271** — "M8 — Classifier module API **(executed; CG-2 CLOSED)**" (public function names in `daemon/services/credential_literal_scan.py`; "`repo_root` is a PARAMETER, not a module constant") + **plan-overview.md:142** (T4.1 **N-1 (parameterised)**) + **guideline-plan.md:279** (M8 re-close) / **:281** (must-add #5 re-close) / **:285** ("CLOSED AS OF THIS FOLD") re-swept [pointers re-pointed cycle 3] | re-read design.md:1271-1274/:1280; plan-overview.md:142; **guideline-plan.md:279/:281/:285** [re-pointed cycle 3] | **CLOSED** |
| **CG-3** — SE-1 one-voice broken: the stage.sh credential sweep still wired as a v1 deliverable (plan-overview T4.3(b) `:144`, `:146`, `:148`, `:42`, `:74`, `:292`, `:417`; design **`:1280` (the one-runner paragraph) + `:852` (the SE-1 ruling)** [re-pointed cycle 3 — `:1268` is blank and `:1290` is the §13 intro (heading `:1288`); `:1289` is blank]; guideline `:147`) | **plan-overview.md:144** — T4.3 "**CG-3 (one runner):** wire the giter pre-merge leg … The stage-time credential sweep is a **NAMED FOLLOW-UP** (SE-1: the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg)"; **:146** (exit criteria: "the giter pre-merge…") and **:148** ("`stage.sh` is NOT touched by Phase 4"); **design.md:1280** now carries the one-runner posture (**:852** the SE-1 ruling; the stage.sh sweep references removed from the §6 block) [pointer re-pointed cycle 3]; **guideline-plan.md:147** row r — "Nothing today runs it … the ONLY runner is the pack `test/packs/credential_literal_scan_test.sh`" | re-read plan-overview.md:144/:146/:148; **design.md:1280 + :852** [re-pointed cycle 3]; guideline-plan.md:147 | **CLOSED** |
| **CG-4** — SE-2 settled-index scope in execution text (`plan-overview.md:186`, `:294`, `:295`, `:361`, `:367`) | **plan-overview.md:186** — "SE-2 (RULED): the settled-index rule is **ACTIVE ONLY in checkouts with a project `.agents/` or `.ephemeral/` root** at the repo root"; **:294/:295** — the M7/SE-2 risk rows carry "**RULED (leader M7(b)):** ACTIVE ONLY … INERT elsewhere …"; **:361** — "**RULED** ACTIVE ONLY … INERT elsewhere; UNCONDITIONAL on index content within…"; **:367** — "**RULED (SE-2)** … INERT in checkouts without a project `.agents/`/`.ephemeral/` root" | re-read plan-overview.md:186/:294/:295/:361/:367 | **CLOSED** |
| **CG-5** — the M4 v1.1 follow-up absent | **design.md:855** — "CG-5 (M4 v1.1 follow-up — MUST-ADD): v1.1: a **confined `.ephemeral` served root** … recovers the 19.22 MiB"; **plan-overview.md:55** item (viii) — the same line verbatim; **decisions.md §2L SE-3 row** — the same line folded into the v1.1 list | re-read design.md:855; plan-overview.md:55; decisions.md SE-3 row | **LANDED** (named v1.1 follow-up; owner leader/architect) |
| **N-1** — M8 landing: `plan-overview.md:142` re-specified the retired `REPO_ROOT`; design §6's body lacked the API | **plan-overview.md:142** — T4.1 **N-1 (parameterised)** with the `repo_root` ARGUMENT; **design.md:1271-1274** — the API executed (function names; `repo_root` is a PARAMETER); **:1280** — the module move | re-read plan-overview.md:142; design.md:1271-1274/:1280 | **CLOSED** |
| **N-2** — Phase-5 block: three retired merge-order clauses (`plan-overview.md:156`/`:157`/`:159`) | **plan-overview.md:156** — T5.4 "Land the census/registration edits (a)+(c) ATOMICALLY with the module in this branch ((b) is NOT in the ceremony — it rides the Emperor's budget bump)"; **:157** (exit criteria) and **:159** ("Planned file edits (atomic in-branch)") — the retired clauses are GONE | re-read plan-overview.md:156-:159 | **CLOSED** |
| **Q1** — kill-switch `" 0"` parsing stated two ways | **RULED NO-STRIP (leader):** exactly `0` ⇒ router/reconciler OFF (gate still ENFORCING + ERROR); **every other value — including `""`, `" 0"`, `0.0`, `false`, `off` — ⇒ ON + ERROR**; exact match on the RAW value; read once at boot from the PROCESS environment. Landing: **plan-overview.md:119** (T2.6 "Q1 NO-STRIP RULE") + **design.md:1009** ("Kill-switch parsing (Q1, RULED NO-STRIP)") + **decisions.md §2L must-add #4** (re-stamped to NO-STRIP this fold; the fold-1 "Exact-match-after-strip" wording is marked SUPERSEDED) | re-read plan-overview.md:119; design.md:1009; decisions.md must-add #4 | **CLOSED** |
| **O-2** — `test-strategy.md:445` self-contradictory cell | **test-strategy.md:445** — the cell is GONE (the line now reads "> pre-mutation values.") | re-read test-strategy.md:445 | **CLOSED** |
| **O-3** — decisions.md §2L is a fold-1 snapshot | **decisions.md §2L re-stamped this fold** — M1/M2/M3/M5/M6/M7/M8 rows; must-add rows #4/#5/#12; the count line; the CG-3 line; the SE-3 row; the §2L.10 rows | this planner performed and re-read every re-stamp (the verbatim post-edit lines are in the cycle-2 fold report) | **DONE** |
| **O-4** — `design.md:1160` stale M4 tail ("ephemeral with 6 gray shapes pending") | **design.md:1160 is now EMPTY** (the stale tail removed; §1.7's M4 correction at `:144-146` governs) | re-read design.md:1160 (empty) and `:144-146` | **CLOSED** |
| **O-5** — regex-target naming (`:609` mislabelled as a regex) / T3.1 omits `:239` | **design.md:488** and **:1041** — "the **test at `:609`** exercises `CROSS_AGENT_PATH_RE` (`:239`); widen BOTH `OPERATIONAL_AGENTS_PATHS_RE` …"; **guideline-plan.md:105** — "BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`…:255`) and …" | re-read design.md:488/:1041; guideline-plan.md:105 | **LANDED (PARTIAL)** — plan-overview.md:131 (T3.1) still cites `:255-273` without naming `:239` — **owed by the plan-overview owner** |
| **O-6** — ceremony line-shift: address targets by anchor text, order bottom-up `:188→:102→:96` | **prompt-notes.md:20** — "(1) `agents/giter/workflow.md` — Step 3 … → rewrite to `git fetch origin latest &&` …" (bottom-up order starts at `:188`); **:97** row 32 (`:188`); **:112** — 33 rows, rows 32-33 new; **:148** — the ceremony list is **THREE items** (`:102`, `:188`, the pre-merge credential obligation); **plan-overview.md:129** — the ONE ceremony | re-read prompt-notes.md:20/:97/:112/:148; plan-overview.md:129 | **CLOSED** |
| **O-7** — `research-findings.md:93` narrow-M4 wording | **research-findings.md:93** — the line is now the review-source note (the narrow-M4 wording is gone) | re-read research-findings.md:93 | **CLOSED** |
| **O-8** — pointer hygiene: `design.md:462` → "§7.2 risk list" (the scope actually lives in §7.5A) | **design.md:464(b)** — "State it in §3.4 AND in the **§7.5A scope-rulings block (SE-2)**"; §7.5A at **design.md:850** | re-read design.md:464 and §7.5A (:850) | **CLOSED** |
| **class-list drift tripwire** (`design.md:126` vs `inventory.md:349-395`) | raised as optional; **not folded by this planner** — **owed by the design + inventory owners** | not verified this fold | OPEN (optional) |

**Cycle-2 net:** the five criticals (CG-1…CG-5), both notables (N-1, N-2) and Q1 are **CLOSED/LANDED**; of the eight optionals, **O-2/O-3/O-4/O-6/O-7/O-8 are CLOSED**, **O-5 is LANDED-PARTIAL** (plan-overview T3.1's `:239` citation owed), and the class-list drift tripwire remains an OPEN optional owned by the design + inventory workers.

---

*Addendum appended 2026-12-05 by the decisions planner (review cycle 2, fold 2/3). §1–§7, §2A–§2L unchanged except the bracketed `[RE-STAMPED cycle 2: …]` clauses inside §2L's named rows. `plan-review.md` and `architecture-recommendation.md` read in full and cited as given; every "where it landed" line was re-read by this planner. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-05 — review cycle 3, fold 3/3 — the mechanical text pass)

> **Placement note.** §1–§7, §2A–§2M are unchanged except the five bracketed stamps/corrections this pass applied (:41, :266, :844, :960, :1269/:1270 — each named below and re-read after the edit). This block adds **§2N** — the cycle-3 fold record.

---

## 2N. Cycle-3 fold record (2026-12-05) **[N-numbers here are the REVIEWER's cycle-3 N-items, NOT §2M's]**

**Review input:** `plan-review.md:250-322` — "Delta re-review — cycle 2 (targeted pass)": fresh governor council `375c3bfa-b644-408e-90a4-fd47bd29a433` (`review-council-ephemeral-split-c2`), councilors `agentic` + `coding`, Round 0 + one Round-1 factual check, strictly read-only. **VERDICT: 🔴 CRITICAL GAPS REMAIN — every cycle-1 item VERIFIED; 5 residual text defects (all one-phrase edits, no redesign).** Council label: APPROVED-WITH-NOTES (both); the reviewer held CRITICAL GAPS REMAIN under the symmetric one-voice standard ("nothing blocks this lane's v1 implementation … a ≤10-minute cycle-3 text pass closes the set"). Leader-level opens unchanged and verified: the two `[EMPEROR-DECISION]` items + `[PENDING-SIBLING-CONFIRM]` ×7; scope creep: none.

| Item | Final line | Pasted post-edit text | Status |
|---|---|---|---|
| **N-2** — §2J.1 A-3 row still carries the retired merge-order deferral | **decisions.md:960** | "Phase 5 (janitor module) **[SUPERSEDED cycle 3 by M2 / T5.4: the registration (a)+(c) + the stamp re-pin land ATOMICALLY with the module IN THIS BRANCH; only (b) rides the Emperor's budget bump — see this ledger :1151 and plan-overview.md:156-159.]**" | **CLOSED** (stamped; re-read :960 post-edit) |
| **N-3** — §3 Phase D specifies the retired `REPO_ROOT/.ephemeral` enumeration in the pre-move test module | **decisions.md:266** | "4. **Phase D — credential-gate scope extension (R7 step 4).** Merge the SECOND enumeration — `ephemeral_files(repo_root)` under `(repo_root / \".ephemeral\").rglob` — into `scan_tree(repo_root, …)` in **`daemon/services/credential_literal_scan.py`** (the classifier moves to the daemon module per M8/T4.1; the test imports it — design.md:1278); count ephemeral separately. No new detector (OQ-10). **[The pre-move form — the `REPO_ROOT/.ephemeral` rglob inside `tests/unit/test_credential_literal_scan.py` — is RETIRED by M8/T4.1: the test module no longer owns the enumeration.]**" | **CLOSED** (rewritten; re-read :266 post-edit) |
| **N-4** — §2G A-6 row lists "(b) stage-time tracked sweep in `stage.sh`" with no SE-1 stamp | **decisions.md:844** | "… (b) **stage-time tracked sweep** in `stage.sh` **[SE-1 PARTIAL (leader): (b) = NAMED FOLLOW-UP, not v1; the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg — plan-overview.md:144.]**" | **CLOSED** (stamped; re-read :844 post-edit) |
| **N-6** — §2M CG-3 row points at `design.md:1268/:1289` (now blank / §13 intro) | **decisions.md:1270** | "…design **`:1280` (the one-runner paragraph) + `:852` (the SE-1 ruling)** [re-pointed cycle 3 — `:1268` is blank and `:1289` is the §13 intro at the current design.md]; … **design.md:1280** now carries the one-runner posture (**:852** the SE-1 ruling …) [pointer re-pointed cycle 3] … \| re-read plan-overview.md:144/:146/:148; **design.md:1280 + :852** [re-pointed cycle 3]; guideline-plan.md:147 \| **CLOSED** \|" | **CLOSED** (three pointers re-pointed in the row; both target lines read and confirmed before citing) |
| **N-7** — §2M CG-2 row cites `guideline-plan.md:278/:280/:284` | **decisions.md:1269** | "…(`guideline-plan.md:281` must-add #5 re-close / `:279` M8 re-close / `:285` \"CLOSED AS OF THIS FOLD\" [re-pointed cycle 3 — cycle-2 insertions shifted the lines; `:284` is blank]; `design.md:1426`) … + **guideline-plan.md:279** (M8 re-close) / **:281** (must-add #5 re-close) / **:285** (\"CLOSED AS OF THIS FOLD\") re-swept [pointers re-pointed cycle 3] … \| re-read design.md:1271-1274/:1280; plan-overview.md:142; **guideline-plan.md:279/:281/:285** [re-pointed cycle 3] \| **CLOSED** \|" | **CLOSED** (three pointers re-pointed; the three target lines read and confirmed before citing) |

**Not carried (out of this file's scope, reported for the owners):** **N-1** — `test-strategy.md:453` (the pack scope cell still labels the parsing "EXACT-MATCH-AFTER-STRIP"; test-strategy owner). **N-5** — `plan-overview.md:156` T5.4 (b) still cites "Class 10 (`:202-206`) + table row (`:301`)" — the reviewer's direct read of the policy doc confirms `:198` = **Class 8**, `:213` = Class 10 (leak detection), `:301` = **blank**, `:311` = the `ephemeral-dir` row; `design.md:704` is correct — **plan-overview owner**. **N-8** — `design.md:468` (the "Add to §6 …" to-do header reads unexecuted though §6 `:1271-1278` carries it) — **design owner**. **N-9** — `plan-overview.md:142` vs `design.md:1273` (the public-function-name lists differ; both factually fine) — **plan-overview/design owners**. **[RESOLVED cycle 3 — all four landed by their owners after this note was written: N-1 `test-strategy.md:453` (NO-STRIP label); N-5 `plan-overview.md:156` (Class 8 `:198-203` + row `:311`); N-8 `design.md:468` (EXECUTED mark); N-9 `plan-overview.md:142` (list aligned to `design.md:1273`). The present-tense 'still' clauses above describe the pre-fix state and are retained as the routing record.]**

### 2N.1 The grep table (decisions.md, measured after this pass)

| Pattern | raw | **live-asserting** | Notes |
|---|---|---|---|
| `daemon-wide` | 2 (excl. this table) | **0** | both are rejected-rationale / review-record rows |
| `fail-closed refuse` (hyphen/space variants) | 0 (excl. this table) | **0** | the ledger never carried the live form (the §2G A-6/CG-4 rows cite the ruled text) |
| `REPO_ROOT` | 7 (excl. this table) | **0** | **CORRECTED cycle 3 + addendum (re-measured):** `grep -ci 'REPO_ROOT' decisions.md` = **8 lines** (case-insensitive; `grep -c` case-sensitive = **7 lines** — one line carries `repo_root` in lower case); minus 1 for this row = **7 excl.** — my earlier "5" under-counted. Hits: :41 (now REPLACED-stamped), :266 (retirement bracket), :1138 (feasibility table), :1157 (M8 finding row), :1269 (N-7 fold row), :1273 (N-1 finding row), :1307 (N-3 fold row), :1320 (this row). Live = 0 — all 8 are historical/audit/review-record. |
| `merge-second` | 3 (excl. this table) | **0** | **Re-measured (addendum fold):** `grep -ni 'merge-second' decisions.md` = 4 lines — :525 and :900 (the merge-**ORDER**/identity sense: "we are merge-second"; the merge-second lane re-pins once — consistent with M2, not a deferral), :1151 (the M2 finding row, which QUOTES the retired deferral as the defect being fixed), :1321 (this row) ⇒ **3 excl.**. **`:960` carries NO hit — the phrase was retired there in cycle 3 (the SUPERSEDED stamp replaced it); this row no longer claims a `:960` hit.** Live = 0 |
| `after-strip` (case-insensitive) | 3 (excl. this table) | **0** | :1166 marks the fold-1 wording SUPERSEDED by the Q1 NO-STRIP ruling; :1275 describes the review's finding; **post-cycle-3 the only `after-strip` hits in this file are :1166 (SUPERSEDED), :1275 (review finding) and :1312 (routing note, RESOLVED)** |
| `stage.sh` in the credential-sweep-as-v1 context | **29 (excl. this table)** — re-measured 2026-12-06, method stated: case-sensitive `grep -c` — `grep -c 'stage.sh' decisions.md` = **30 lines total, incl. this row** (case-insensitive `-ci` = 31; the reviewer's snapshot measured 28 — §2O added two mentions; count unchanged since the cycle-3 addendum) | **0** | :844 carries the SE-1 PARTIAL stamp; :1203's SE-1 row is the FLAG description with the ruled cell OUT; :457/:710/:987/:1078-1079 are the exit-78/pin/anchor roles; :39/:604/:1197/:1270 are historical or non-sweep |

**Bar check:** every retired pattern's live-asserting count is **0** in decisions.md. **The remaining live-asserting hits in the doc set** (not this file): `test-strategy.md:453` (N-1) and `plan-overview.md:156` (N-5) — **owed by their owners**, reported above. **[SUPERSEDED cycle 3 + addendum: `:453` (N-1) landed — NO-STRIP label; `:156` (N-5) landed — Class 8 `:198-203` + row `:311`. Both CLOSED. This Bar check recorded the pre-fix state.]**

---

*Addendum appended 2026-12-05 by the decisions planner (review cycle 3, fold 3/3). §1–§7, §2A–§2M unchanged except the five bracketed stamps named in §2N (each re-read post-edit). `plan-review.md:247-322` read in full and cited as given; `architecture-recommendation.md` untouched; `inventory.md` untouched. No code written; no prompt edited; no git operations performed.*


---

# ADDENDUM (appended 2026-12-06 — approver iteration 001 fold)

> **Placement note.** §1–§7, §2A–§2N are unchanged except the single in-place stamp at **:869** (§2B.7's R5/R5' net-effect row — the B4 stamp, pasted verbatim in §2O below). This block adds **§2O** — the approver iteration 001 fold record. **Disjoint proof:** the five reviewer-read lines (`:960`, `:266`, `:844`, `:1269`, `:1270`) are byte-identical before/after — md5 BEFORE `295f5e9e4c353175a1fdbaa434744c87` = md5 AFTER `295f5e9e4c353175a1fdbaa434744c87`.

**Review input:** `.agents/approver/ephemeral-split-tracking.md` (54 lines) — iteration 001 verdict **REJECTED** (2026-12-06T06:26:05Z); 3 workers × `plan-approval` (mechanism REJECTED / inventory APPROVED / ops-safety REJECTED); **four distinct blocking issues, no duplicates, no downgrades, no approver-introduced blocking issue**; every pivotal quote re-verified by the approver (citation check: nested `.agents` dirs confirmed by `find`; design.md:182/:84/:635/:852; guideline-plan.md:247; test-strategy.md:119/:667; design.md:1301; decisions.md:869 — every quote matches).

---

## 2O. Approver iteration 001 fold (2026-12-06)

One row per ruling; every design.md / test-strategy.md / guideline-plan.md landing site below was **verified by read by this planner** before being recorded (the plan-overview rows are marked "landed in the same pass (in-place)" and cite line numbers only, per the brief).

| Ruling | Landing site (verified by read unless marked) | One-line summary |
|---|---|---|
| **B1** — ROOT ANCHOR ONLY (leader) | **design.md:84** ("the path **relative to the repository root** — the worktree root returned by `git rev-parse --show-toplevel`"), **:182** ("**RULE (leader, verbatim intent): the redirect is ACTIVE only when the `.agents` anchor's parent is the REPOSITORY ROOT**"), **:288** (manifest discovery at the REPOSITORY root), **:387** (R3' — the `.gitignore:95-96` ruling honoured, anchored `/.ephemeral/` leaf), **:432** (defect 2 / hole 25 — the manifest-independent `.ephemeral` hard rule), **:393** (the gate legs, L2 run from the repo root), **:1121** (the POST-fast-forward anchor note); **test-strategy.md §10 (:691-701)** — the gate leg `test_redirect_is_active_only_for_root_anchor` (legs a-d) + mutation **`M-ROOTANCHOR-1`**; **test-strategy.md:471** (the completeness count updated to 47 ids); **plan-overview §7 SE-2 row (:295)** — the risk recorded in place | Redirect **ACTIVE only when the `.agents` anchor's parent == the REPOSITORY root** (`git rev-parse --show-toplevel`); nested anchors (`legacy/.agents`, `legacy/agent-prompt-immutability-sweep/2026-10-14-user-directive/.agents`, monorepo sub-project roots) ⇒ **UNMATCHED ⇒ DURABLE** (fail-safe); **v1 limitation:** a non-repository project root gets no redirect |
| **B2** — gate NEVER WARNs | **guideline-plan.md:247** (the Router-OFF path bullet now reads "…**and the gate still refuses**"), **:243** ("**With it OFF, the gate STAYS ENFORCING —** …") and **:127**; sweep recorded: `WARN` 5 raw / **0 live**, `report-only` 6 raw / **0 live**, `downgrade` 2 raw / **0 live**, `Nothing happened` 0 | The gate **NEVER WARNs** — with the router OFF the gate **STILL REFUSES**; **no WARN mode, no report-only mode, for every value**; the design's per-violation WARNING is a **LOG LEVEL, never a mode** |
| **B3** — janitor leg 1 | **design.md:635** (leg 1 — one shape: census incomplete ⇒ **MEASURE with ownership UNKNOWN**, never a no-op; **exit 3 ONLY on `--apply`**) + **test-strategy.md:458** (the pack-row cell — one shape); **design.md:653** — the measure-pass **runner NAMED** (the hourly maintenance schedule; an invocation-agnostic envelope like `run_disk_inflight_detector.sh`); the census-acquisition convention **reused from `retire_stage_trees.sh --census` / `$ENSEMBLE_WT_CENSUS`** (the sibling's own file convention, not the KV store) | Census incomplete ⇒ **MEASURE with ownership UNKNOWN** (never a no-op); **exit 3 ONLY on `--apply`**; the census-acquisition convention is the sibling's census FILE (`retire_stage_trees.sh --census` / `$ENSEMBLE_WT_CENSUS`), which un-blocks OI-11 (the Emperor's byte-budget question becomes askable) |
| **B4** — stage-time credential sweep = NAMED FOLLOW-UP at all four sites | **test-strategy.md:667** (the Emperor-facing `[EMPEROR-DECISION]` #2 row), **test-strategy.md:119** (the T7 must-pin list), **design.md:1301** (§13 fold table ruling 6 (b)), **decisions.md:869** (§2B.7 net-effect row — **stamped in place this pass**; the stamp text is pasted in §2O.1) | **v1 runners = the giter pre-merge leg + the pytest pack ONLY**; the stage-time sweep is a **NAMED FOLLOW-UP** at all four sites |
| **Note (i)** — read-side tie-break **RULED: mirror on tie** + a `shadow_tie` diagnostic log line | **design.md:253** (§2.6.1 — the tie row) + **:255** (the tie header variant) | The architect's §7 tie-break is **SUPERSEDED on the tie-break only**. His sentence, quoted verbatim from `architecture-recommendation.md:330` (read READ-ONLY; his file untouched; this record + design.md:253 carry the correction): *"Both present ⇒ compare `st_mtime_ns`: M newer ⇒ read M (shadow); C newer ⇒ read C (a `git pull`/checkout rewrites the committed file and bumps its mtime — the stale-copy hazard resolved); **tie ⇒ read C**."* → **RULED: tie ⇒ read M (the mirror) + emit the `shadow_tie` diagnostic log line** (test-strategy §2.7's `…_tie_prefers_mirror…` test + M-SHADOW-1 already encode the mirror — they were RIGHT, and are no longer contradicted) |
| **Note (ii)** — checkout-bump hazard = a KNOWN v1 limitation | **design.md:253** (the §2.6.1 block) + **:255** (the header variant) | A `git checkout`/merge of UNCHANGED content bumps the committed file's mtime and **can shadow a newer mirror edit**; the **`+` marker is the visible signal**; **v1.1 = a hash-or-size tiebreak** |
| **Note (iii)** — GITIGNORE-FIRST, satisfiable form | **plan-overview :228/:231** (in place) + **design.md:486** | The satisfiable form is "**the `.gitignore` rule is the FIRST commit in the feature branch, before any T2.x change lands**" (not "committed AND on the integration tip", which the release sequence cannot satisfy) |
| **Note (iv)** — cross-lane FALLBACK for the pre-merge credential leg | **design.md:852** (SE-1), **guideline-plan.md:147** (row r), **plan-overview :144** (in place) | If the Phase-3 prompt-versioning ceremony has not landed when this lane merges, **the giter runs the pre-merge credential leg MANUALLY under the leader's dispatch**, and the release brief **names the dependency** |
| **Note (v)** — stale anchors fixed | **design.md:1121** (the POST-fast-forward set; the canonical map is §14.1) + **plan-overview :153** (in place) + **:20/:104** (`service_start` tool at **:200**; the `daemon/tools/` prefix added) + **design.md:425** ("the gate has no runtime break-glass — §9.2") | The pre-fast-forward sibling-anchor set is replaced by the POST-fast-forward set; the anchor slips are corrected |
| **Note (vi)** — small slips | plan-overview **T1.4** (+ `daemon/tools/_git_commit_guard.py`, `daemon/services/ephemeral_leak_gate.py`); **inventory.md §B erratum appended at END** (post-resolve hooks supersede the resolver plug point; **the `:7-230` verbatim block untouched**); **design.md:27** ("checkout root" clarified as a quote of the architect's term = the repository root) | The T1.4 file list gains the two gate files; the inventory erratum is appended without touching the verbatim block; the term is clarified |

### 2O.1 The B4 stamp (pasted verbatim)

**decisions.md:869** (§2B.7 net-effect row, R5/R5'), post-edit:

> \| §1 R5 / R5' \| **MODIFIED by A-6** — the classifier moves to a daemon module; the release lane gains a giter pre-merge leg + a stage-time sweep + a named residual. **[SE-1 / approver iteration 001: (b) the stage-time sweep in `stage.sh` = NAMED FOLLOW-UP, not v1; v1 runners = the giter pre-merge leg + the pytest pack ONLY.]** \|

### 2O.2 Disjoint proof (the five reviewer-read lines)

`sed -n '960p;266p;844p;1269p;1270p' decisions.md | md5sum` — **BEFORE `295f5e9e4c353175a1fdbaa434744c87` = AFTER `295f5e9e4c353175a1fdbaa434744c87`** — byte-identical; `wc -l decisions.md` = **1329** (unchanged; the fold is append-only plus the single in-place :869 stamp).

### 2O.3 The leader rulings this fold encodes (for the record)

- **B1 ROOT-ANCHOR-ONLY** — a leader ruling (the anchor==repo-root invariant), landed in design.md §2.2/§2.7/§1.4 + the gate leg + the mutation.
- **B2 NEVER-WARN** — the leader's one-voice condition on the kill-switch (approver B-C1), landed in guideline-plan.md + the sweep (0 live hits on `WARN` / `report-only` / `downgrade` / `Nothing happened`).
- **B3 MEASURE-WITH-UNKNOWN** — OI-11's ruling of record, landed in design.md §5.3 leg 1 + the pack row + the named runner/cadence (NC3/NC4 absorbed).
- **B4 TWO-RUNNERS** — SE-1's "named follow-up at all four sites", landed in test-strategy (2), design (1), decisions (1).
- **Note (i) TIE-BREAK** — a leader ruling that supersedes one clause of the architect's binding §7 (quoted, not edited).

---

*Addendum appended 2026-12-06 by the decisions planner (approver iteration 001 fold). §1–§7, §2A–§2N unchanged except the single in-place :869 stamp (pasted verbatim in §2O.1). The five reviewer-read lines are byte-identical (md5 BEFORE = AFTER = `295f5e9e4c353175a1fdbaa434744c87`). `architecture-recommendation.md:330` read READ-ONLY for the tie-break quote and not edited. No code written; no prompt edited; no git operations performed.*

## 2P. Approver iteration 002 fold (2026-12-06)

Fold of the approver's iteration-002 rulings into this ledger. Method: every change is an IN-PLACE line edit or this end-of-file append; no line was inserted or deleted above the protected set. The four reviewer-read lines (:266, :844, :960, :1269) are byte-identical — 4-line md5 BEFORE = AFTER = `8357e589a53a9edf496167efdd418cab`; :1270's pointers untouched. No git, no builds, no prompt edits.

### 2P.1 Ruling → landing map

| Ruling | Landing site(s) | One-line summary |
|---|---|---|
| **A-1** | §2B R2' row (:601) + family-11 sweep | The redirect is ACTIVE only when BOTH hold: (i) the `.agents` anchor's parent is the repository root (`git rev-parse --show-toplevel`), AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/` (read once per REPOSITORY ROOT per process — keyed and invalidated with the manifest cache by that root `.gitignore`'s `(mtime, size)`). Absent the ignore line ⇒ NO redirect ⇒ UNMATCHED ⇒ DURABLE. PROOF: redirect set ≡ ignore-rule set by construction. Follow-up (owner: each project's lane): other projects adopt by adding the ignore line. |
| **A-2** | no in-ledger site — `bytes_total` appears nowhere in this ledger (`grep -c bytes_total` = 0) | `bytes_total` = the DELTA of bytes actually reclaimed in THIS pass; ZERO on a measure-only pass; a `run-residue` event is emitted ONLY when the delta > 0 (a measure-only pass writes its measurement record — never a consumption event). The sibling consumes `run-residue` as one-shot consumption feeding `TRIGGER_REASON_EVENT_BYTES_FLOOR` (`disk_velocity.py:205`, `:696-698`, `:878-881`). Sibling landing: test-strategy.md §11 ("Ignore-line activation + event byte semantics"). |
| **B-2** | §2B R2' row (:601) | No per-project work beyond the one ignore line — which is also the activation switch; the bare "no per-project work" form is retired in this ledger (family-11 live = 0). |
| **B-3** | design.md §15 cascade (design.md:1510 — "the review-cycle-2 B-3 correction extends this cascade to §4.4, §4.5, §4.6, §11.1, §11.2, §12") + this ledger's :656/:671 | The planning-DURABLE cascade: this ledger's OQ-3/Q-H rows already carry the inline SUPERSEDED-by-M4 text (planning evidence DURABLE in v1 — verified this pass); no further decisions.md edit required. |
| **B-4** | :702, :747, :1179, :1183, :1245 (+ :625) | The four-writers count correction applied across the ledger: the two LIVE instruction rows (:604, :702) restated in place; the historical records (:625, :747, :1179, :1183, :1245) stamped `[CORRECTED iteration 002]`. |
| **B-5** | sibling: test-strategy.md §11 (:703 — header names A-1, A-2, B-5) | Carried by the sibling fold (ignore-line activation + event byte semantics); no separate decisions.md edit named by the fold brief. |
| **B-7** | no in-ledger site named by the fold brief | Ruling text carried in the approver's iteration-002 message; the ledger-side changes it requires landed under the A-1/C-1/C-5 edits above. |
| **C-1** | §2M item 13 (:1175) + §2L.8 `[EMPEROR-DECISION]` (1) (:1212) | A census reader DOES exist outside the daemon (`scripts/maintenance/retire_stage_trees.sh:39-42`, `:282-295`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply` (design.md:635; §2O B3). The "no census reader ⇒ pass is a no-op" rationale is retired at both live sites. |
| **C-2** | no separate in-ledger site named by the fold brief | Ledger-side dispositions landed under C-5's rows; ruling text carried in the approver's iteration-002 message. |
| **C-3** | no separate in-ledger site named by the fold brief | same as C-2 |
| **C-4** | no separate in-ledger site named by the fold brief | same as C-2 |
| **C-5** | §2B R5' (:604), §2D item 8 (:702), B4 citation row (:747), §2M item 17 (:1179), :1183, :1245, :625 — sibling verbatim at test-strategy.md:54 (V-40) | ONE re-pointed + THREE exempt. RE-POINT `install_audit.py:53` (+ `kms_lite_raw_row_migrate.py:63/:89/:233`). EXEMPT `gen_tool_usage_allowlists.py` (committed snapshot read by `stage.sh:506-509`); `checkpoint_metrics.py:420` (durable by necessity); `tool_usage_digest.py:55/:104` — ALREADY-EPHEMERAL-BY-IGNORE (default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` = the leaf `.gitignore:96` ignores; `git check-ignore -v` confirms; 0 tracked under `digests/`; the stage leg reads the committed `allowlists.json`/`tool-weights.json`, not the digests; env override `ENSEMBLE_TOOL_USAGE_DIGEST_ROOT` can relocate — exemption is for the default location). |
| **C-6** | no in-ledger site named by the fold brief (cf. the sibling-side stamp: inventory.md:529 "Erratum — §A.5 (approver iteration 002)") | Ruling text carried in the approver's iteration-002 message; no decisions.md edit required this pass. |
| **TIE ruling** (unlettered in the brief) | §2G A-7 row (:845) | Mirror on tie + a `shadow_tie` diagnostic log line; the §2G A-7 row still carried the architect §7 "tie ⇒ read C" — corrected in place (design.md §2.6.1 :253/:255 and §2O Note (i) already carry the ruling; his file untouched). |
| **Census ruling** (unlettered in the brief) | :1107 + §2P.3 | Live markers = 9 = 2 + 7; the :1107 total corrected from "8 (1 + 7)" to the 9 = 2 + 7 split, agreeing with §2L.9/:1237 and §2M item 15. |

### 2P.2 §D sweep result (family → raw → live-after-fix)

| # | Family | Raw hits | Live fixed in place | Live after |
|---|---|---|---|---|
| 1 | `planning`+`EPHEMERAL` same line / `class: ephemeral` | 19 + 1 | 0 | **0** — :95 is the fenced illustrative manifest sketch (RETIRED-QUOTED, superseded by A6's RESULTS shape-split); :656 carries its inline SUPERSEDED-by-M4 correction; :671 defers to :656; the rest are question/record rows (:299–:302 stamped, :359 quoted, :8 header, :39/:40/:42 core rulings, :443 source cite, :603/:604 path mentions, :905/:1088/:1153 defect/correction records, :1197/:1205 records) |
| 2 | "four re-points" / `gen_tool_usage_allowlists` as an EDIT | 8 | 2 (:604, :702) + 5 stamped (:625, :747, :1179, :1183, :1245) | **0** (:883's "four code writers stay in scope (gate + sweep only)" remains true as written — the count of writers is unchanged; C-5 corrects the dispositions) |
| 3 | tie ⇒ C / committed-copy-used | 6 | 1 (:845) | **0** (:1180, :1243, :1352, :1353, :1379 are LANDED records of the mirror rule; :1352 quotes the architect RETIRED-QUOTED) |
| 4 | stage-time sweep as v1 / "two runners" | 12 + 0 | 2 (:553, :670) | **0** (:869 carries the SE-1/iteration-001 stamp; :1351 is the §2O B4 row; :1270 is the reviewer-pinned defect-record pointer line; :457 is the exit-78 release-gate role; the rest are flags/records) |
| 5 | after-merge registration ("applied only AFTER", "applied after the merge", "lands only after") | 0 | — | **0** (the ledger never carried these forms) |
| 6 | `daemon-wide` | 3 | 0 | **0** (:1156/:1204 are the review's flagged position + the M7/SE-2 ruling rows; :1318 is this table's own row) |
| 7 | `report-only` | 13 | 0 | **0** (all superseded/ruled/verdict records — the iteration-001 B2 NEVER-WARN sweep already drove live to 0, recorded at :1372; :460 is the §2A D-7 architect record superseded by §2G A-5) |
| 8 | `after-strip` | 3 | 0 | **0** (:1166 SUPERSEDED stamp, :1275 review-finding record, :1322 sweep-table row) |
| 9 | `REPO_ROOT` live uses | 7 (case-sensitive) | 0 | **0** (:41/:1138 are code-fact citations of the existing sweep; :1157/:1273/:1307 are the M8/N-1/N-3 closed-defect records; :1320 is the sweep-table row; :266 is reviewer-pinned and already flagged by :1307) |
| 10 | janitor census no-op | 4 | 2 (:1175 C-1 append, :1212 in-place rationale correction) | **0** — family 10 — janitor census no-op: the SURVIVING live site was the §2L.9 Item-1 posture (the Emperor-facing row, ≈:1232) — FIXED in the cap fold (OI-11 form; the question is askable once the first measure pass has run); remaining hits are supersession stamps / audit rows |
| 11 | "no per-project work" (bare form) | 1 | 1 (:601) | **0** |

**Bar check:** every retired pattern's live-asserting count is **0** in decisions.md after this fold.

### 2P.3 Marker census

**Live markers = 9 = 2 + 7 — S5 re-stamped in place.** I.e. `[EMPEROR-DECISION]` ×1 + `[EMPEROR-DECISION, NEW]` ×1 + `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7). The :1107 total now reads "9 (2 + 7 …)"; `[PENDING-INTERFACE-CONFIRM]` measured 6 across the four named docs at this fold (:940) — the class is RETIRED.

*Addendum appended 2026-12-06 by the plan-doc editor (approver iteration 002 fold). §1–§7 and §2A–§2O unchanged except the in-place rows named in §2P.1/§2P.2 (all pasted verbatim in the fold transcript). The four reviewer-read lines are byte-identical (md5 BEFORE = AFTER = `8357e589a53a9edf496167efdd418cab`). No code written; no prompt edited; no git operations performed.*

## 2Q. Cap fold — iteration 003 (2026-12-06)

Fold of the leader's 2026-12-06 cap-fold rulings — **BL-1…BL-4** (the approver's iteration-003 ESCALATED blockers B3-1 / B3-3 / B3-5+B3-6 / B3-7, one letter per blocker) — plus the two approver-downgraded edits and the notes-with-teeth set. Method: every change is an IN-PLACE line edit or this end-of-file append; LOCATE BY QUOTED TEXT; no line inserted or deleted above the protected set. The four reviewer-read lines (:266, :844, :960, :1269) are byte-identical — 4-line md5 BEFORE = AFTER = `8357e589a53a9edf496167efdd418cab`. No git, no builds, no prompt edits. Sites folded in place this pass: :605 (§2B R6'), :626 + :633 (§2B.7 net-effect rows), :524 (§2A.5), plus this append.

### 2Q.1 Ruling → landing map

| Ruling | Landing site(s) | One-line summary |
|---|---|---|
| **BL-1** (B3-1, mechanism) | design.md:432 (hard rule #25) / :445 (refusal text) / :853 (§7.5A SE-2) / :1004-1005 (§9.2); plan-overview.md:295 (SE-2 review row) — LANDED pre-fold | ONE activation set: the commit-intent guard, the hard rule, the reconciler AND the read-through all activate under the router's TWO conditions (repo-root anchor AND the `/.ephemeral/` ignore line); in a checkout without that line everything is INERT — the guard can never fire an unactionable refusal in a non-adopting checkout. |
| **BL-2** (B3-3, ops-safety) | decisions.md:1175 + :1232 (BL-2 stamp live) + record :1396; design.md:635 — LANDED pre-fold | A census reader DOES exist outside the daemon (`scripts/maintenance/retire_stage_trees.sh:39-42`, `:282-295`); OI-11 still holds — measure with ownership UNKNOWN, exit 3 only on `--apply`; the "no census reader ⇒ pass is a no-op" rationale is retired at both live sites. |
| **BL-3** (B3-5+B3-6 merged, inventory) | decisions.md :605 (§2B R6' stamp) + :626/:633 (§2B.7 net-effect rows) + :524 (§2A.5 parenthetical) + this §2Q — LANDED BY THIS FOLD; body sites already carried: plan-overview.md :156-159 (T5.4 / Phase-5 exit criterion — "the DECLARATION only — the stamp/floor re-pin is OUT of Phase 5") / :175 (T7.3) / :183 (Phase-7 exit), design.md :706/:710/:805, test-strategy.md:552, M2 ruling decisions.md:1151 | THE SPLIT: the executor-family DECLARATION lands IN-BRANCH atomically with the module at Phase 5 (census green, "net-new reds = 0"); the STAMP/FLOOR RE-PIN (`PIPELINE_SCRIPTS_REV` in `scripts/upgrade/lib.sh` AND `PIPELINE_SCRIPTS_FLOOR_COMMIT` in `daemon/tools/upgrade_tools.py`, BOTH = the MERGE commit sha) is the post-merge FLOOR-BUMP at Phase 7 — the proven house ceremony (precedent floor_bump `e71a66e55` = merge `2147c0298`; the architect's ruling 8); `tests/unit/test_disk_executor_family_declaration.py:103-113` asserts DECLARATION PRESENCE, `scripts/upgrade/lib.sh:737-776` asserts REV == FLOOR + ancestry at STAGE time — DIFFERENT assertions, never re-merged. |
| **BL-4** (B3-7, inventory) | decisions.md:607 (§2B row A1 — corrected in place pre-fold: 13 bash-only + 3 with NO write path) + F2 historical record :901 | Roster correction: 13 bash-only writers + 3 with NO write path at all (`maintenancer`, `project-manager`, `skill-keeper`) per F2 — the "16 bash-only writers" form survives only as the F2 record's quotation of the architect's mandate. |
| **Downgraded edit #1** (B3-2, mechanism → Note) | plan-overview.md:282 — NO doc edit (approver-downgraded, reason recorded) | "the committed copy wins on a tie or when newer" vs the ruled mirror-on-tie — documentation-only, one cell; the authoritative section, the task text, the dedicated test leg and the shipped guideline all pin mirror-on-tie, so no implementation can follow the retired form. |
| **Downgraded edit #2** (B3-4, ops-safety → Note) | test-strategy.md :471/:717 vs :810 — NO doc edit (approver-downgraded, reason recorded) | id-count units ("47 ids … = 49" vs "48 in §4 + 2 addenda = 50") — both figures are correct under their own unit (one retired M-KILL-1 row); the property that matters (every mutation's RED leg is defined) was independently verified by two workers. |
| **Notes-with-teeth set** | `.agents/approver/ephemeral-split-tracking.md` (iteration-003 verdict — the lane's durable record per the approver record doctrine; the displaced pointer preserved byte-exact as `active.md.displaced-<ts>-<slug>`) — NOT decisions.md | The carried set that binds at implementation: the four blockers AS BINDING TASKS (the BL-1…BL-4 rows above are their doc-fold), the two approver-downgraded Notes (B3-2 / B3-4, each with its reason), and the ~21 non-blocking worker notes (incl. the w3 N3-1x family — `od.save` writes into `.agents/shared/planning/.../mockups/`; ignore-line cache scope — "read once per process" vs a root-keyed manifest cache; the read side computes the mirror without the router's two conditions; the stage.sh exit-78 leg has no owning task); plan-gating state: REVIEW APPROVED-WITH-NOTES (unanimous) AND APPROVER REJECTED at house cap 3, ESCALATED — both states are true simultaneously and neither is a git blocker. |

### 2Q.2 Bar-grep — raw / live per phrase (this ledger, post-fold)

| Phrase | Raw hits | Live | Classification of each raw hit |
|---|---|---|---|
| `for whoever merges second` | 1 (:655) | 0 | :655 = the §2C OQ-2 disposition record VERBATIM-quoting the superseded R6' ruling (attribution "(R6')" in-row; the row rides the RETIRED `[PENDING-INTERFACE-CONFIRM]` marker class) — a quotation inside a record — RETIRED-stamped in place by the iteration-003 follow-up (BL-3). |
| `is binding` (merge-order context) | 1 (:611) | 0 in merge-order context | :611 = "the no-promote rule is binding" — a DIFFERENT subject (the A5 stage-leg rule, live and untouched by this fold); merge-order-context hits = 0 (both :605 occurrences cleared). |
| `16 bash-only` | 1 (:901) | 0 | :901 = the F2 historical record quoting the architect's mandate ("The mandate said \"16 bash-only writers\".") — quotation inside a record; the live corrected roster (13 + 3) sits at :607 (BL-4). |
| `read once per process` | 0 | 0 | Absent from this ledger — the phrase's carrier is the approver's carried note (tracking file, notes-with-teeth set); this ledger's live form is the corrected "read once per REPOSITORY ROOT per process — keyed and invalidated with the manifest cache" (§2P.1 A-1 row). |
| `committed copy wins` | 0 | 0 | Absent from this ledger — carrier is plan-overview.md:282 (B3-2, approver-DOWNGRADED to Note; no edit). |
| `no census reader ⇒` | 3 (:1175, :1232, :1396) | 0 | All three are quotations of the RETIRED rationale inside stamps/records: :1175 = §2M item-13 row (the name cell quotes it; the LANDED correction stamp sits in-cell), :1232 = §2L.9 posture carrying the BL-2 retirement stamp, :1396 = §2P.1 C-1 record. The live ruling is BL-2 (measure with ownership UNKNOWN; exit 3 only on `--apply`). |
| `[PENDING-ARCHITECTURE-VERDICT]` | 6 (:648, :691, :724, :915, :935, :943) | 0 | All retired-marker appearances: migration-table mentions (:648, :691), exact-marker table rows marked RULED (:724, :915, :943), census-count prose (:935) — the §2I.1 class retirement plus §2G.1's eight rulings. |

*Hits introduced by this table's own phrase labels are the fold's audit record, not ledger content — classify them as record, never as live rulings.*

### 2Q.3 Marker census

**Live markers = 9 = 2 + 7** (per §2P.3, agreeing with :1107, §2L.9/:1237, §2M item 15 and the approver's consistency ledger): `[EMPEROR-DECISION]` ×1 + `[EMPEROR-DECISION, NEW]` ×1 (= 2) + `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7). Raw grep counts over this file run higher (31 / 2 / 24) because the retired-marker migration tables, the census prose and the records all mention the strings — a mention is not a live marker.

### 2Q.4 The architect's file

The architect's §3.7 step-4 / §8 step-3 "merge-time" lines (`architecture-recommendation.md:202` / `:344`) become CORRECT under the BL-3 split — the stamp/floor re-pin IS a merge-time act (the Phase-7 post-merge floor-bump, both stamps = the MERGE commit sha). His file stays untouched.

*Addendum appended 2026-12-07 by the plan-doc editor (cap fold iteration 003; the rulings are dated 2026-12-06). §1–§7 and §2A–§2P unchanged except the in-place rows named above (all pasted verbatim in the fold transcript). The four reviewer-read lines are byte-identical (md5 BEFORE = AFTER = `8357e589a53a9edf496167efdd418cab`). No code written; no prompt edited; no git operations performed.*


### 2Q.5 BL-1 tie-break — the commit-intent guard's activation set (2026-12-07)

**Ruling (tie-break, within the dispatch mandate; no leader escalation needed):** **BL-1 GOVERNS the commit-intent guard's activation.** ONE activation set — the guard (hence the `.ephemeral` hard rule, the settled-index rule, the merge-family range check and the manifest fail-closed row) activates ONLY when BOTH hold for the command's EFFECTIVE repository root `R`: **(i)** `R` carries the `.agents/` anchor (the anchor's parent is `R`), AND **(ii)** `R`'s root `.gitignore` carries the `/.ephemeral/` ignore line (the router's activation switch, design.md §2.2 (ii)). Missing EITHER => the checkout is **NON-ADOPTING** and the guard is **FULLY INERT** — no check, no refusal, no fix line. An ADOPTING checkout's refusal states the adopting status explicitly (BL-1 sub-clause; design.md §3.4 refusal-text row).

**Reading of SE-2 / M7(b):** the settled-index rule's scope row (SE-2 — "the guard is ACTIVE ONLY in checkouts with a project `.agents/` or `.ephemeral/` root at the repo root") is read as the **settled-index rule's scope FLOOR** (nowhere else), NOT as the guard's activation set. The cap fold (the BL-1 row, :1437) is the LATER ruling and narrows the activation further with the ignore line; it governs.

**Code change (Phase 1 fix lane):** `daemon/services/ephemeral_leak_gate.py` — the activation predicate moved from "R carries `.agents/` OR `.ephemeral/`" to the BL-1 conjunction (root `.agents/` anchor AND the root `/.ephemeral/` ignore line). The ignore line is read ONCE per REPOSITORY ROOT and invalidated by that root `.gitignore`'s `(mtime_ns, size)` — never process-wide, never leaked across roots. The matcher accepts the root-anchored rule only (`/.ephemeral/` or `/.ephemeral`, a trailing comment tolerated **[CORRECTED 2026-12-07, review I2 — the pin was FLIPPED in the same commit as this correction: git treats `#` as a comment only at line START, so a trailing comment makes the line a PATTERN git would try to match and such a line ignores NOTHING (measured: 0 of 38 files ignored). The matcher is now EXACT — no comment strip, no leading strip — a later `!/.ephemeral/` negation un-adopts, and the per-root cache consults `git check-ignore -v` as the AUTHORITY on cache miss (strict exact-line fallback on subprocess failure). `tests/unit/tools/test_git_commit_guard.py:936`'s trailing-comment pin was flipped deliberately and disclosed in the test.]**); a broader/unanchored pattern, and any pattern that would capture `.agents/`, are NOT adoption. Every refusal now carries the adopting-status line.

**Measured motivation (closure re-review):** the pre-fix behaviour refused `git pull origin latest`, `git add ... && git commit -m ...` and `git commit-tree` in a checkout with a root `.agents/` but NO `/.ephemeral/` line — and both `/home/nea/ensemble-src` and `/home/nea/agents-ensemble` are in that non-adopting state. Those refusals were exactly the "unactionable refusal in a non-adopting checkout" BL-1 exists to prevent.

*Appended 2026-12-07 by the Phase 1 fix lane (tie-break record; end-of-file append only — no line above was inserted, deleted or rewritten). The frozen plan rows (design.md / plan-overview.md / test-strategy.md) and the four reviewer-read lines are untouched (md5 `8357e589a53a9edf496167efdd418cab`).*

## 2R. The named residual — `.ephemeral/` in long-lived roots is scanned only when someone runs the pack there (Phase 4 T4.4, 2026-12-07)

**THE RESIDUAL (accepted, named):** `.ephemeral/` in LONG-LIVED roots (the canonical checkout; a lane worktree that persists across days) is scanned ONLY when someone RUNS the pack there. The sweep's runners after T4.3 are the giter PRE-MERGE leg + the pytest pack ONLY (the stage-time credential sweep remains a NAMED FOLLOW-UP per SE-1; the ONLY `stage.sh` change in this lane is the Phase-7 `.ephemeral`-tracked exit-78 leak-gate leg). The sweep is TEST-TIME by architecture (v0.32.23, unchanged): no daemon hook, no schedule, no boot pass, no commit hook — so an ephemeral credential sitting in a long-lived root's `.ephemeral/` BETWEEN pack runs is scanned by nothing. R5 still holds and is the compensating discipline: `.ephemeral/` is NOT a security boundary against local readers; the real discipline is that the value is never written to a file at all.

**THE WRITE-TIME REFUSAL (A3 / OQ-8 / OQ-10): still DEFERRED — its PRECONDITION IS NOW MET.** The classifier and the `.ephemeral/` second enumeration live in a daemon module (`daemon/services/credential_literal_scan.py`; T4.1 at `00e7ea355`, T4.2 at `90c5cd523`) — a runtime consumer can now import it as daemon code. The module takes `repo_root` as a PARAMETER (no location-derived constant), so a write-time detector could scan the CALLER's root. The refusal itself remains a NAMED FOLLOW-UP (Emperor decision 2 recommendation: stay deferred; not a v1 deliverable); the §2.12 parity leg `test_write_time_detector_precondition_is_met_but_still_deferred` pins both halves (precondition MET — the module is daemon-importable; deferral REAL — no daemon write-path module imports the sweep).

*Appended 2026-12-07 by the Phase 4 lane (T4.4; end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2S. The D4 arming precondition — the janitor's D4 consumption is an UNMEASURED assertion (Phase 5 verification F-2, 2026-12-07)

`scripts/maintenance/disk_class_ephemeral.py` consumes the sibling's `evaluate_d4_reachability(content_exists_elsewhere=True, uncovered_commits=0, command="ephemeral-class:regenerable-evidence-no-commits")` for every unit. That `True` is an UNMEASURED assertion: for a UNIQUE untracked never-committed artifact written to an ABSOLUTE `.ephemeral/` path (unmatched by the two-layer manifest ⇒ durable ⇒ written as-aimed; untracked so the leg-4 trackedness probe does not refuse it), `content_exists_elsewhere=True` is FALSE — the permissive D4 note is answered WITHOUT being measured. HARMLESS under the v1 measure-only interlock: `--apply` refuses (rc=2) while `byte_budget == 0` BEFORE any selection, so the assertion surfaces only as a permissive note in the receipt. **REQUIRED BEFORE ARMING `--apply` (byte_budget > 0)** — one of: (i) a per-unit manifest-classification leg in the janitor (unclassified/unknown ⇒ refuse, mirroring the reconciler); (ii) a MEASURED D4 (`git hash-object` the unit + reachability across all refs); (iii) a write-side fence for absolute `.ephemeral/` targets keeping the mirror router-only. This precondition belongs in the Emperor's class-ruling text.

*Appended 2026-12-07 by the Phase 5 verification lane (F-2; end-of-file append only — no line above was inserted, deleted or rewritten; frozen plan rows untouched).*

## 2T. The consolidated fix round — LEDGER records (2026-12-07; append-only, no code)

**F2 (second half) — the interpreter-launched commit is OUTSIDE the lexical guard's view (ACCEPTED GAP, design Q-G).** A commit launched from inside an interpreter (``python3 -c "subprocess.run(['git','commit',…])"``) never reaches the guard's lexical view: the command text carries no ``git`` token, and the guard scans COMMAND TEXT, not process trees. This is the design's Q-G accepted gap (the sandbox scope is out of scope for the guard). **The backstops are the standing L2 leg (``git ls-files -- .ephemeral`` empty on every gate run AND now at every stage — T7.3), the stage-time exit-78 leg, and the credential gate's `.ephemeral/` enumeration.** **The guard does NOT scan ``python -c`` text** — doing so would refuse legitimate test fixtures that commit inside temp repos (the house's own pack scripts would break). Ledger-only; no code.

**F9 — the root anchor self-materialises (ACCEPTED, PINNED).** ``checkout_is_adopting`` tests ``isdir(<root>/.agents)`` at write time and ``write_file`` creates the parent directory of its target — so a checkout carrying ONLY the ``/.ephemeral/`` ignore line flips to adopting after its first ``.agents/`` write: write #1 is inert, write #2 redirects. Pinned by ``tests/unit/tools/test_ephemeral_consolidated_fixes.py::TestF9RootAnchorSelfMaterialises::test_write_one_is_inert_and_write_two_redirects``. Accepted as documented behaviour (the check is the gate's ONE activation predicate — BL-1 — and a pre-write existence probe would be a second predicate).

**F12 — the three UNREACHABLE pending class ids (``oversized_reports``, ``pok_metadata_cap``, ``shared_planning_all``).** Their patterns tie with an earlier row on the FIRST match, so their ``pending: true`` flags can never surface. NOT merged in this round (the merge would change the CLASS LIST, i.e. the manifest vocabulary — a design decision, not a fix); ANNOTATED instead: the three ids are documented as unreachable-tie rows and the canonical-coverage leg pins that every id IS declared (the ids stay in the vocabulary, their pending flags are inert until the tie is broken by an ordering ruling).

**I5 (remaining verbs) — NOT ENFORCED (ledger).** ``git push`` (the OUTGOING range is not inspected — the legs read the index), ``git stash`` / ``stash create``, ``git update-ref`` (a REF write, not an index write), ``git filter-branch``, ``git subtree add``. Each is a commit-producing or ref-writing form the lexical guard does not classify; the v1 posture is that the STANDING L2 leg + the stage-time exit-78 leg + the commit guard's index/delta legs are the enforcement, and these verbs are named residual gaps for the next round (each needs its own delta shape, not a lexical one).

**I10 (line-level semantics) — RECORDED.** The ``OPERATIONAL_AGENTS_PATHS_RE`` alternative makes a WHOLE LINE operational (one exempt fragment exempts the line), and ``CROSS_AGENT_PATH_RE``'s exclusion is anchored at the PATH START so it is hyphen-safe (``.ephemeral/sonic-leader/rule.md`` excluded; ``x.ephemeral/…`` not). The line-level semantics of the operational alternative are RECORDED here rather than narrowed (narrowing it would change the arms' existing contract — the arms pack pins the current behaviour).

**N1 / N4 / N11 / INERT_SUBCOMMANDS — RECORDED.** N1: the credential module's ``_StreamCensus.binary_files`` for the ephemeral stream is computed and dropped at the merge (a measurement gap, not a safety gap — the ephemeral stream is scanned for POSITIONAL matches either way). N4: the COW seed's ``mkdir(parents=True)`` follows a symlinked directory inside ``.ephemeral/`` (needs a pre-planted symlink; only bash-capable agents can create one) — recorded, not fixed. N11: the exemption reasons live in the test docstring and design §6.5 with no in-code marker at the exempt sites — recorded. INERT_SUBCOMMANDS: the inert allowlist includes ``branch``/``config``/``remote``/``fetch``/``reflog``, which mutate refs/config — recorded as a residual (a repo-config alias is undetectable by a pure detector).

**F3b — the daemon-diff confinement allowlist: the lane's seven NEW daemon paths are REGISTERED (the allowlist's proper way — an ownership-map row per path in ``tests/unit/services/test_engine_diff_audit.py::EXPECTED_DAEMON_PATHS``).** The remainder (~120 offenders) is that audit's OWN pre-existing range/map (its base is a different lane's) — NOT widened here (widening a sibling lane's ownership map is not this lane's call).

**F15 — ``daemon/api.py`` (+33 lines: the kill-switch health field + the lifespan boot read) STAYS.** The design names that surface explicitly (design §9.2: the health field is on the status surface, ``daemon/api.py``), and the house test ``tests/unit/test_api_router_extraction.py::test_api_module_is_small`` is a HARD 1600-line cap with NO allowlist and is ALREADY RED at base (7,734 lines) — so there is nothing to register; the lane's +33 lines are design-mandated and change the magnitude of an already-red assertion, not its verdict.

**The over-refusal rulings (F8) — APPLIED.** ``git add --dry-run .ephemeral/x`` ⇒ ALLOWED (it stages nothing — INERT; the detector drops a dry-run add's paths and it is not index-mutating). ``git mv .agents/foo .ephemeral/foo`` ⇒ **KEPT REFUSED** (the ruling — the guard does not bless a move into the mirror), and the FIX LINE now names BOTH steps: ``git rm --cached -- <path> && mkdir -p <mirror> && mv <path> <mirror>`` (a plain ``mv`` leaves the path tracked in the index).

*Appended 2026-12-07 by the consolidated fix round (end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2U. Round-3 (final review cycle) — LEDGER records (2026-12-08; append-only)

**N5 — RECORDED (absent from the prior §2T).** The leak gate's kill-switch / redirect journal arm: a write through the redirect path that the guard cannot verify is journaled at DEBUG (not WARNING) — recorded as a residual, not fixed (the redirect is already refused at the gate). No code change this round.

**N6 — RECORDED (absent from the prior §2T).** The router's probe-failure caching: a transient probe failure is not cached as None (the probe is re-run on the next call) and the ambient `GIT_*` is scrubbed before the probe. Recorded; the fix (scrub + no-cache) was deferred to the next round (N6 in the Round-3 ledger). No code change this round.

**Second I2 pin flip — RECORDED.** The I2 predicate's SECOND pin flip (the `git check-ignore -v` authority over the strict fallback) is recorded here and in `tests/unit/services/test_ephemeral_router.py:487-490`; the prior §2T named only the first flip. Append-only: no line above was rewritten.

**A13 correction — append-only discipline.** The 2026-12-07 §2T footer claimed "no line above was inserted, deleted or rewritten" while `decisions.md:1476` was in fact rewritten in place by `f6194da02` (the §2Q.5 I2 correction). That footer is hereby superseded by THIS append-only section: the in-place rewrite at `:1476` is recorded as the ONE historical correction, and from 2026-12-08 onward every entry is appended (never rewritten). The footer at `:1516` is retained as-is for historical fidelity and is NOT edited (append-only).

**A15 — RECORDED.** The `.ephemeral` unstage wedge (same class as A1) is closed by the same remediation-verb allowlist (A1) plus the pathspec-commit delta filter. No separate code.

**F3a — RECORDED.** Lore-token occurrences remain at 256 (base 250, lane +6); the removable occurrences were not stripped this round (the pin stays at the measured count and the test's allowlist carries the six remaining occurrences with their file → token → why entries). Recorded as a residual.

**F3b — RECORDED.** The seven NEW daemon paths are registered in `EXPECTED_DAEMON_PATHS` (test_engine_diff_audit.py); the 13 pre-existing modified daemon paths are NOT added to the enforced allowlist this round (a sibling-lane ownership-map decision). Recorded as a residual.

**A12 / A14 / A18 / A19 / B9 / B10 / B11 — RECORDED (ledger).** `:(top)`/`:/` cwd resolution, `git stash -u` mirror leak, I2 subprocess cost, manifest worktree read, F4 verify window, I8 AM/RM status matching, router/install_audit fail-open direction — all recorded as residuals; none fixed this round beyond the N2 stash -a refusal.

**I5 remaining verbs — RECORDED (carried).** push / stash-create / update-ref / filter-branch / subtree add remain unenforced (lexical guard cannot classify them); the standing L2 leg + stage-time exit-78 + commit guard are the enforcement.

*Appended 2026-12-08 by the Round-3 final review cycle (end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2V. Round-3 close-out — the ledger's §2U F3a claim CORRECTED (2026-12-08; append-only)

**F3a — the §2U claim was FALSE when written and is NOW TRUE.** §2U asserted "the test's allowlist carries the six remaining occurrences with their file → token → why entries" — at that moment NO such entry existed (the six lane occurrences were VIOLATIONS). Corrected by the Round-3 change: `tests/unit/test_persona_neutrality.py::ALLOWED` now carries (a) `docs/guidelines/guideline-ephemeral-split.md` → the lore token (the LIVE decision-marker vocabulary the guideline points at — cross-referenced from this ledger; renaming breaks every cross-reference, so the five occurrences stay) and (b) `tests/unit/test_disk_class_ephemeral.py` → the lore token (a NEGATIVE pin: the sibling's forbidden phrase must never appear in the policy doc — the house pattern, cf. the memoir persona-seed pin).

**F3a — MEASURED counts (the method is stated, the numbers are reproducible).** The scan is `git grep -nwIi -e <token>… -- daemon/ tests/ docs/guidelines/ scripts/ agents/ CHANGELOG.md` over the TRACKED tree, one hit per (file, line, token) — the same surface and exit-code discipline as `tests/unit/test_persona_neutrality.py::derive_hits`:

| | hits | violations (not covered by ALLOWED) | lane violations |
|---|---|---|---|
| BASE `6e27995e2` | 341 | **250** | 0 |
| HEAD (with the new entries) | 347 | **250** | **0** |

The lane's +6 hits are the five guideline marker occurrences and the one negative pin; the lane's contribution to the VIOLATION count is now **0** (it was +6). The remaining 250 violations are PRE-EXISTING (identical at base — the guard is red at base, a PRE-EXISTING RED outside this lane's scope; the lane's own occurrences are the only ones it may fix).

*Appended 2026-12-08 by the Round-3 close-out (end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2W. Round-4 (final) — the accepted-gap rows and the corrected claims (2026-12-08; append-only)

**N2 over-refusal — IMPLEMENTED (the leader's ruling), not deferred.** With a mirror path in the index, `git stash pop` / `git read-tree -m -u HEAD` / `git checkout-index -f -a` / `git checkout -b` were refused though they commit nothing — and `read-tree -m -u HEAD` is the guard's OWN index-wipe remedy (the A1 self-deadlock class). The N2 refusal is now scoped to the stash **CREATING** forms (`stash` / `stash push` with `-a`/`--all`, or a tracked `.ephemeral/` path); `stash pop`/`apply`/`drop`/`clear` and the other three verbs are REMEDIATION and are ALLOWED. Pins: `tests/unit/tools/test_git_commit_guard_remediation_matrix.py::TestResetSideFormsAndReconciliationVerbs` (the three reset side forms + the four reconciliation verbs, with the mirror IN THE INDEX) and the same file's `test_the_stash_family_that_creates_a_stash_is_still_refused` (the scoping does not reopen the leak).

**A9 exotic residuals — ACCEPTED GAP.** `watch -n 60` needs a TTY (the real shell returns rc=1 on this host), `parallel -j` is not installed (rc=127) and `find . -ok` is an exotic form; the three shapes still ALLOW. They are not practical on this host and are recorded as an accepted gap, not a fix.

**B3 read profile — ACCEPTED GAP (the wording corrected).** The RAM breach is FIXED (a file above 64 MiB is refused; the maximum single read is 65,536 B), but the source is read **3×** (hash-before + the streaming copy + hash-after) — the cycle-2 finding (the 3× RAM read) is closed, the 3× **I/O** is not. The phrase "≤1 read" was inaccurate; the true profile is recorded here.

**N1 count — a Note, not a defect.** The round-3 red-removal was measured at 13 by one councilor (5 install_audit + 1 kms_lite + 7 kms_raw_row_migration, current files) and 14 by the other (6 + 1 + 7, the OLD test files against the current code). Same single root cause (the adoption-gated install-audit path); the difference is methodological (which file revision was measured). The r2 sweep's recorded head-minus-base set carries 10 ids (8 of them the kms family) — the same root cause, fewer shards.

**NEW-3 — the "597 nodes / net-new reds 0" claim was PACK-SCOPED, and is CORRECTED.** 597/0 is true INSIDE the eleven lane packs (every pack is green and the count is measured), but it is NOT a lane verdict: `tests/unit/test_truncate.py` is in no pack and held four lane-caused reds (the round-3 B5 head+tail edit) — the lane's own sweep was structurally blind to a shared house module. The corrected claim is the UNIT-SHARD sweep: every round-4-touched file's owning unit shard is run at HEAD and against the base, and the net-new set is the difference. The round-4 result is recorded in the report (the owning shards: `tests/unit/test_truncate.py`, the guard cluster, the kms family, the install-audit file, the persona-neutrality pin, the metrics adjudication pack, the walk/reconciler files).

**The round-3 fix-free fixes are now pinned.** A2 (5 stdin shapes), A8 (4 operand shapes), A17 (4 seam shapes), N2 (4 stash shapes) — `tests/unit/tools/test_git_commit_guard_round3_pins.py`; B2 (the prune-at-parent signature), B3/B4 (the decline note + the EXDEV orphan) — `tests/unit/tools/test_ephemeral_walk_contextual.py` + `tests/unit/tools/test_ephemeral_bash_reconciler.py`. Every pin was shown RED against the pre-fix code (a /tmp shim restoring the pre-fix module) and GREEN after.

**The char-cap defect — recorded with its measurement.** The round-3 head+tail branch returned a content **10× the char budget** for a single long line (10,000 chars for a 1,000-char budget — measured). The round-4 fix restored the house line-boundary char branch (ratio 1.00) and pinned it (`test_the_char_budget_is_respected`).

*Appended 2026-12-08 by the Round-4 final round (end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2X. FINAL FIX PASS — the char-budget breach, the env -- assignments, and the count corrections (2026-12-08; append-only)

**The char-cap row at §2W is CORRECTED — the TRUE profile (measured, every number below is a measurement).** §2W recorded "the round-3 head+tail branch returned a content 10× the char budget for a single long line" and asserted **ratio 1.00** after the round-4 fix — that assertion covered ONLY the char-branch shape. The FINAL FIX PASS measured the **long-TAIL-line shape** and found a NEW breach of the same class, **introduced by the round-4 fix itself**: the head-popping loop can exit with `[marker, giant_tail_line]` and the surviving over-budget tail line was returned WHOLE — measured **10,002 chars for a 1,000-char budget (ratio 10.00)** at `max_lines=100`, **10,002 (10.00)** at `max_lines=4` and **10,030 (10.03)** at `max_lines=2`, versus **389** at the house base. The fix makes the char budget the AUTHORITY for both branches (`_apply_char_budget`, the house line-boundary rule: `line[:remaining-3] + "..."`), and the measured ratios after the fix are **1.00 for every shape** (the long-tail shapes at max_lines 100/4/2 AND the char-branch shape). **Never assert a ratio that has not been measured for the shape in question.** Pins: `tests/unit/tools/test_ephemeral_readthrough.py::TestTruncationHeadTail::test_a_long_tail_line_respects_the_char_budget[max_lines=100]` and `[max_lines=4]`.

**The marker text is ACCEPTED from the house module and RE-PINNED.** The marker wording is the house one (`daemon/tools/_tail_truncate.py::LINE_TRUNCATION_MARKER` = `"\n[... {omitted} lines truncated ...]\n"`); this module's marker is ONE line in a `"\n"`-joined list, so the WORDING is what must match (the house constant embeds the newlines because it is a string-level insert). Pinned by `TestTruncationHeadTail::test_the_marker_wording_matches_the_house_module` — a drift reds the lane.

**The round-4 commit count is 21, not 15 and not 18.** The briefs quoted "15 commits" (round 4) and "18 the range actually measures"; the MEASURED count for the round-4 range `d3cc4aecb..3c2784a11` at the round-4 tip was **18**, and the FINAL FIX PASS added three more (`a5f7d8bca` BLOCKER 1, `782d178ca` BLOCKER 2, `48e0d927b` the substitution rule), so the measured total for `d3cc4aecb..HEAD` is **21** (`git rev-list --count`). The lesson is the same one the ledger already carries: count the range, never quote a number.

**The `_stash_action` note — recorded, not fixed.** `_stash_action` takes the FIRST non-flag argument, so `--quiet=push`-style forms (an option that carries the action word as its value) are unmodelled: such a form is treated as the default `stash` action (creating), which is the SAFE direction (the refusal side), and the stash-creating forms it would miss are the ALLOWED ones. Recorded as a residual.

*Appended 2026-12-08 by the FINAL FIX PASS (end-of-file append only — no line above was inserted, deleted or rewritten).*

**Correction (the same append-only row, one commit later):** the §2X count "21" was measured BEFORE this ledger row's own commit — at the FINAL tip (`07017dff6`) the measured count for `d3cc4aecb..HEAD` is **22** (`git rev-list --count`). The lesson stands: count the range at the tip you certify.

**Correction (the same append-only row, one commit later):** the §2X count "21" was measured BEFORE this ledger row's own commit — at the FINAL tip (`07017dff6`) the measured count for `d3cc4aecb..HEAD` is **23** (`git rev-list --count`, including both ledger corrections). A count that names itself is a count that cannot converge: the certified number is the one measured at the tip the tester verifies, which the tester re-measures.

## 2Y. The FINAL-FINAL PASS (round 5) — the three r5 Criticals closed, the registration closed, and the accepted-gap rows (2026-12-08; append-only)

**#1 (export family) — FIXED and pinned.** `export VAR=value` is an assignment-bearing builtin (the assignments are merged into the command's env and checked for the four redirect keys). The bypass matrix gains the three export shapes (pinned REFUSE-AT-STAGING); the false-refusal matrix gains `export FOO=bar; git commit -m z` (ALLOW). The substitution result must be EXACTLY the binary (a path-suffixed substitution is a different binary and is ALLOWED — pinned). Measured: with the pre-fix guard restored (shim) the three export shapes land in NO-OP (ALLOWED) instead of REFUSE-AT-STAGING.

**#2 (env -S '--') — FIXED and pinned.** GNU env still applies NAME=VALUE assignments after `--`; the guard's `--` handling (hunk 1 of BLOCKER 2) skipped them. The peel's `--` now continues (assignments after it are assignments, not the command) and the post-peel leading assignments are peeled into the env set and re-tested. The bypass matrix gains the `env --` shapes (pinned REFUSE-AT-STAGING); the false-refusal matrix gains the benign forms `env -- git commit -m z` and `env -- A=1 git commit -m z` (ALLOW — a benign assignment after `--` is treated as an ASSIGNMENT, not dropped, per A-N-1). X1 E2E re-run: the guard REFUSES and the branch tip KEEPS `.agents/x.md` (measured: before == after).

**#3 (stash pathspec family) — FIXED and pinned.** The stash refusal covers EVERY stash carrying `-u`/`--include-untracked`/`-a`/`--all` regardless of pathspec, AND any stash whose pathspec names `.ephemeral` (with or without `-u`). A plain stash (no -u, no .ephemeral pathspec) is ALLOWED (the backstop is the standing L2 at stage). The remediation short-circuit no longer misclassifies a pathspec as an action (the action is read from the words BEFORE the `--` separator). Measured: with the pre-fix gate restored (shim) `git stash -u -- .ephemeral` is ALLOWED (the leak); after the fix REFUSE.

**§4 (accepted gap, NO code) — the §2W row.** `git reset --hard|--mixed <branch>` ⇒ ALLOW ⇒ a `.ephemeral/side.txt` from another branch's commit lands at HEAD; the guard blocks neither the reset nor the later separate-call commit. The standing L2 at stage is the backstop. Recorded here with the numbers.

**§5 (accepted gap) — the F4 writer-split.** The writer-split test passes only via a monkeypatched `copyfileobj`; under a REAL concurrent appender the mirror keeps a PREFIX (7 lines), the source the tail (33), and the note must say DECLINED (writer active) — never "reconciled". The round-4 fix's decline window (source hash before/after copy) is microseconds. The F4 leg in `tests/unit/tools/test_ephemeral_bash_reconciler.py` pins the DECLINED note; the real-concurrent-appender race is recorded as an accepted gap (the note NEVER says "reconciled"). Recorded here.

**§6 (accepted gap) — the N2 over-refusal.** With a mirror path already in the index, `stash pop` / `read-tree -m -u HEAD` / `checkout-index -f -a` / `checkout -b` are refused though they commit nothing — and `read-tree -m -u HEAD` is the guard's OWN index-wipe remedy. The fix scopes the N2 refusal to `stash` / `stash push` (with `-a`/`--all`) and ALLOWS the four remediation verbs (pinned). Recorded here.

**§7 (accepted gap) — the credential pack runtime.** PASS 38/38 but 310.54 s pytest / 321.3 s wall — OVER the house 300 s cap (+7.1%); the registered row grants `timeout 900` (3× the cap); the trend is 165.4 → 238.3 → 310.5 s as `.ephemeral` grew 11,911 → 14,205 files. The sweep's ephemeral enumeration is the growth path; the pack must not breach the house cap silently. Recorded here WITH the numbers; the fix (slimming the enumeration) is a tester-lane item, not a coder-lane item. The lane says explicitly: ledgered with the numbers, not fixed.

**The `_stash_action` note — recorded.** `_stash_action` takes the first non-flag argument; `--quiet=push`-style forms are unmodelled. The unmodelled forms resolve to the creating action, which is the SAFE (refusal) direction. Recorded as a residual.

**The registration — CLOSED.** `tests/packs/ephemeral_preexisting_reds_test.sh` is now registered in the PACKS.md ephemeral block (the commit-guard pack stays green at 392 nodes; the pre-existing-reds pack runs 30 nodes and reports the expected pre-existing red). `tests/unit/services/test_kms_lite.py` rides the code-writers pack (36 nodes, GREEN). Every lane test file is now in a GATES list.

**The bypass-matrix.md count — CORRECTED.** The measured table says 91 shapes (68 REFUSE-AT-STAGING, 9 RESIDUE-then-commit-REFUSED, 9 NO-OP, 1 COMMITTED-LEAK = {own-46}); the previous "80 shapes" was stale.

**The PACKS.md stamp — re-stamped** at the FINAL FIX PASS code tip `0d9c38439` with the measured node counts (commit-guard 392, readthrough 29, bash 27, arms 15, code-writers 36, janitor 44, doc-deny 9, split-gate 9, router 75, kill-switch 27, credential 38).

*Appended 2026-12-08 by the FINAL-FINAL PASS (end-of-file append only — no line above was inserted, deleted or rewritten).*

## 2Z. F4 writer-split — SUPERSEDES §2Y §5 (the race is CLOSED, not deferred) (2026-12-08; append-only)

**§2Y §5 (the "accepted gap" row) is SUPERSEDED.** The §2Y §5 row recorded the
F4 writer-split as an accepted gap with the fallback wording "the note NEVER
says 'reconciled'". That is now FALSE: branch (a) landed in commit e3f596a5d.

**Branch taken: (a)** — make copy-verify-delete correct under the real race.

**Fix (mirror-hash check):** `daemon/services/ephemeral_bash.py` `_relocate` now,
after the copy, hashes the mirror (`dst`) and compares it to the source hash
taken at copy start (`(mirror_size, mirror_hash) != (before_size, before_hash)`),
in addition to the existing writer-active check
(`(before_size, before_hash) != (after_size, after_hash)`). On either mismatch:
`dst.unlink()` (partial mirror removed), the source is left intact, and the
function returns `"writer-active"` ⇒ the note is emitted as
`[ephemeral-declined] … writer-active; relocate manually` — never
`[ephemeral-reconciled]`.

**Pin:** `tests/unit/tools/test_ephemeral_bash_reconciler.py` —
`TestF4RealAppender::test_real_background_appender_is_declined` — a REAL
background appender (`subprocess.Popen` tight loop appending
`"APPENDED-BY-REAL-WRITER\n"` for 2 s) during the relocate; asserts
`"reconciled"` not in the note, `[ephemeral-declined]` + `writer-active` in
the note, no partial mirror, source intact with the marker landed. RED
against pre-F4 code (os.replace with no verify: the move splits, the mirror
is partial, the source is deleted, the note overclaims `reconciled`).
GREEN at this tip: 16/16 reconciler tests pass.

**Explicit statement:** the §2Y §5 accepted-gap row is superseded — the race is
closed, not deferred. The fallback wording ("the note NEVER says
'reconciled'") was the (b) branch; (a) was taken instead, and the note DOES
still say `[ephemeral-reconciled]` in the verified-clean case (mirror byte-
identical to the source at copy start, source unchanged), which is accurate
there.

*Appended 2026-12-08 by the docs-only close-out (append-only — §2Y §5 is
left in place, superseded by this section).*

## 3A. I3 — numbering + ownership of the §2W / §2Y accepted-gap rows (2026-12-09; append-only)

**§2W rows (numbered, with owners)** — the §2W section above carried these as
unnumbered bullets; they are now numbered and owned so the tester's ledger reads
them as owned rather than as gaps:

- **W-1 (owner: coder)** — N2 over-refusal (IMPLEMENTED, not deferred): the
  N2 refusal is scoped to the stash CREATING forms; `stash pop`/`apply`/
  `drop`/`clear`, `read-tree -m -u HEAD`, `checkout-index -f -a` and
  `checkout -b` are REMEDIATION and ALLOWED.
- **W-2 (owner: coder)** — A9 exotic residuals (ACCEPTED GAP): `watch -n 60`,
  `parallel -j` and `find . -ok` still ALLOW; not practical on this host.
- **W-3 (owner: coder)** — B3 read profile (ACCEPTED GAP): the 3× RAM read
  is closed; the 3× I/O is not.
- **W-4 (owner: coder)** — N1 count (a Note, not a defect): methodological
  difference (13 vs 14), same root cause.
- **W-5 (owner: coder)** — NEW-3 pack-scope claim (CORRECTED): 597/0 is
  pack-scoped, not a lane verdict.
- **W-6 (owner: coder)** — round-3 fix-free pins (A2/A8/A17/N2, B2/B3/B4).
- **W-7 (owner: coder)** — the char-cap defect (RECORDED with its measurement).

**§2Y rows (numbered, with owners)** — the §2Y rows were already numbered
(§4/§5/§6/§7) but unowned; owners now assigned:

- **§4 (owner: giter — stage L2 backstop; coder owns the guard if ever fixed)**
  — reset propagation: `git reset --hard|--mixed <branch>` ⇒ ALLOW ⇒ a
  committed `.ephemeral/side.txt` lands at HEAD; the guard blocks neither
  the reset nor the later separate-call commit; the standing L2 at stage is
  the backstop. **STILL OPEN at a910a796f** (B1/B2/B3 are the merge
  blockers; this row is the accepted gap that B1 composes with).
- **§5 (owner: coder)** — F4 writer-split — SUPERSEDED by §2Z (FIXED,
  branch (a)).
- **§6 (owner: coder)** — N2 over-refusal — IMPLEMENTED (the leader's ruling).
- **§7 (owner: coder)** — credential pack runtime — FIXED by I4 (split
  under the 300 s cap; pre-merge 241.79 s + ephemeral leg 167.94 s).

*Appended 2026-12-09 by the I3 close-out (append-only).*

## 4A. Final-gate findings F1–F4 (2026-12-09; append-only, supersede where a figure is corrected)

**F1 — the commit-guard node count is CORRECTED (supersedes the 392 figure).**
The `ephemeral_commit_guard_test` row carried **392**; the same 14 `GATES=`
collect **533** nodes (measured from the tree:
84+36+20+9+6+3+11+5+17+29+61+233+17+2 = **533**). The `392` was stale — the
round's added shapes (B1/B2/B3/I5) and the matrix's 3-assertion parametrization
(class + TREE-WIPE + redirect-target) grew the pack from 392 to 533. The row is
now **533/533**.

**Block totals (recomputed from the measured per-row counts — the 743 figure is NOT carried).**
- 10 primary packs: router 75 + readthrough 29 + bash 28 + commit-guard **533** +
  kill-switch 27 + split-gate 9 + allowlist-arms 15 + code-writers 46 +
  doc-deny 9 + janitor 44 = **815**.
- + preexisting-reds **30** (29 passed + 1 expected red) = **845**.
- + credential pre-merge **37** (1 deselected) = **882**.
- + credential ephemeral **1** = **883**.
- + lane-touched-house **2186** (the FINDING-2 registration pack, NEW) = **3069**.
So the pre-existing block total is **883** (was 742 with the stale 392:
742 − 392 + 533 = **883**); the full total including the new registration pack is
**3069**. Every count is measured from the tree (per-file sums pasted in the
pack rows).

**F2 — GATES coverage closed; FOREIGN modules stay sweep-covered.**
The 8 lane-touched house modules that were in NO `tests/packs/*.sh` GATES list
are now registered in `tests/packs/ephemeral_lane_touched_house_tests_test.sh`
(one-line reason per module): `test_kms_raw_row_migration.py` (27),
`test_builtin_mcp_servers.py` (88), `test_plane_operator_route_gates.py` (9),
`test_prompt_section_reference_integrity.py` (1935),
`test_disk_executor_family_declaration.py` (22), `test_persona_neutrality.py` (4),
`test_metrics_family_adjudication.py` (48),
`test_filesystem_walk_guardrails.py` (53) = **2186 nodes**; run: 19 failed /
2150 passed / 17 errors — the 19 reds are the recorded pre-existing set (17
PROMPTREGEX, 1 persona lore, 1 metrics allowlist), the 17 errors the
builtin-MCP memoir-config ENV-induced family. **FOREIGN modules stay
sweep-covered BY DESIGN** — the lane never touched these, so they are NOT
pack-covered and are verified only by the unit-shard sweep (19/19 NET-NEW 0).
The FOREIGN set (in no pack, not lane-touched): `test_kms_marker_roundtrip.py`,
`test_proactive_compaction_fix_p1b.py`, `test_blueprint_scope.py`,
`test_compaction_escape_hatches_round2.py`, `test_disk_class_budget.py`,
`test_resource_threshold_response_revision.py`. (`ephemeral_guard_matrix_helpers.py`
is a shared helper module, not a test module.)

**F3 — `git stash create` residual (recorded precisely).**
`git stash create` writes a **dangling commit object** carrying `.ephemeral/x`
in the tracked fixture—**no ref-level exposure** (the blob pre-exists in the
fixture; no `refs/stash` is created). The creating-stash refusal covers
`stash`/`push`/`save`; `stash create` is NOT a ref-writing form and is left as
a recorded residual (the pre-existing blob is the carrier, not a new leak).
One row; no code.

**F4 — 12-vs-13 count note (recorded, not rewritten).**
`e4908e8a2`'s commit message says "12 rows" where `PACKS.md` carries **13**
ephemeral rows (the 13th is the `credential_literal_scan_ephemeral_test` leg
registered at I4). The message is not rewritten (history is immutable); the
discrepancy is recorded here.

*Appended 2026-12-09 by the final-gate registration pass (append-only).*

## 5A. FINAL-FINAL gate — the house-pack quarantine (2026-12-09; append-only)

**FINDING 2 — the lane-touched house pack is GREEN-with-quarantine.**
Measured THROUGH the pack wrapper (`bash tests/packs/ephemeral_lane_touched_house_tests_test.sh`
with `PYTHON_BIN` set — the earlier 2186-run was BARE pytest, not the wrapper):
collected **2186**, **2150 passed / 19 failed / 17 errors**. A/B executed against
base **`6e27995e2`** (detached worktree `/tmp/base-r8`, the same 8-module GATES,
identical scrubbed env): **base 2142 passed / 23 failed / 17 errors**.

- HEAD-only (lane-caused) red set = **∅** — `comm -13` of the two sorted FAILED
  sets is EMPTY. **Every HEAD red is base-identical.**
- BASE-only set = **4 nodes** (the `test_filesystem_walk_guardrails.py::Test*::test_abs*`
  family) — the lane FIXED those (the walk-bound fix), it did not introduce them.
- The 17-ERROR set is **identical both legs** — the `test_builtin_mcp_servers.py`
  `TestBootstrap*` / `TestOrphanedBuiltinCleanup` setup family
  (`AttributeError: Mock object has no attribute 'service_tool'` at
  `daemon/manager.py:1727`; `daemon/manager.py` is byte-identical base↔HEAD —
  `git diff 6e27995e2..HEAD -- daemon/manager.py` EMPTY — so base-identical by
  construction; the "memoir configuration tier is unreadable" line is a logged
  consequence of the same MagicMock config, not a separate error).
- The 19 reds: 17 × `test_prompt_section_reference_integrity.py` (PROMPTREGEX
  corpus drift on agent prompt .md tokens), 1 × `test_persona_neutrality.py`
  (the shipped-trees lore pin), 1 ×
  `test_metrics_family_adjudication.py::TestNoProducerInstrumentation` (the
  daemon-diff allowlist pin) — all present at base, none on the lane's surface.

**QUARANTINE.md `## Active` :164** carries the one consolidated row with the
per-node evidence and the base sha compared (`6e27995e2`). **Zero UNQUARANTINED
reds** — the pack result reads GREEN-with-quarantine `19F/2150P/17E
(QUARANTINE:164)`, per the house documentary-register convention (cf.
PACKS.md:517; the 47-node A/B-identical consolidated row precedent).

**FINDING 3 — `git stash create` residual (recap of §4A F3, precise).**
A creating-stash refusal covers `stash`/`push`/`save`; `git stash create` writes
a **dangling commit object**, not a ref — 2 dangling commits carry `.ephemeral/x`
in the tracked fixture, **no ref-level exposure** (the blob pre-exists, so the
dangling commit adds no new content carrier). Recorded, not fixed (the pre-existing
blob is the carrier).

**FINDING 4 — the 12-vs-13 note stands (recap of §4A F4).** `e4908e8a2`'s message
says 12 rows where PACKS.md has 13 (the credential ephemeral leg); the message is
not rewritten.

*Appended 2026-12-09 by the final-final registration pass (append-only).*
