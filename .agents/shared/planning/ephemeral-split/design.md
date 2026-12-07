# Design: ephemeral-split — split project file-writing into a committed `.agents/` tree and an ephemeral `.ephemeral/` tree

**Commission:** ephemeral-split — wave 1 (design + plan documents only; no code, no prompt edits)
**Worktree:** `/home/nea/ensemble-src-wt-ephemeral-split` (branch `feature/ephemeral-split`, base `5a4fc688b54dd9adebd01a70de97093083e27fbe` = v0.32.25 — the **design baseline**; **fast-forwarded to `6e27995e2b16e7aa64d0a1132b670d1554301b71`** (= `origin/latest` at rebase time; contains the architect's `772d1e8cb`))
**Author:** planner[v2] via plan-creation worker (design planner)
**Date:** 2026-12-05
**Status:** Draft — for architecture enrichment, then reviewer review, then approver gate. NO code is written by this document.
**Scope:** ONE file (`.agents/shared/planning/ephemeral-split/design.md`). No git operations, no builds, no tests, no prompt edits.

---

## Sibling documents (read, not edited, not contradicted silently)

| Document | Role | How this design relates to it |
|---|---|---|
| `decisions.md` | The ruling ledger (R1–R8 adjudicated + design decisions §2.1–§2.12 + open questions OQ-1…OQ-10) | **Authoritative where it decides.** Every point where this design differs is listed in the reconciliation table below and marked "to be reconciled with design.md §N at architecture enrichment", per the ledger's own instruction (`decisions.md:25`). |
| `plan-overview.md` | The phase/acceptance plan | This design is the *design* input to that plan; §7 states the migration order the plan must implement. |
| `inventory.md` | The wanderer's inventory (now persisted with the verbatim report + reconciled class list) | §4 consumes the corrected measurement basis and the canonical class list D. |
| `research-findings.md` | The explorers' raw findings | The digest D1–D10 in the commission brief is the cited form; this design cites file:line at HEAD `5a4fc688b`. |

### Reconciliation table (this design vs `decisions.md`)

| # | Point | `decisions.md` | This design | Why | Status |
|---|---|---|---|---|---|
| D-1 | Router module path | `daemon/services/ephemeral_router.py` (§2.4) | **Same** | The path-policy family already lives in services: `daemon/tools/filesystem.py:32` imports `daemon.services.workspace_guard`. | Adopted (consistent) |
| D-2 | Router public entry point | `resolve_ephemeral_path(path, manifest) -> Path` (§2.4) | **`route_write_path(path) -> RouteDecision`** | A routing decision carries class id, original, target, and reason — the tool result and log line render from one object. | **Divergence — reconcile** (§2.1) |
| D-3 | Manifest cache | one process-wide cache; a manifest edit needs a daemon restart (§2.4) | **Cache keyed by checkout root, invalidated by `(mtime, size)`** (the architect's "checkout root" = the REPOSITORY root under §2.2's root-anchor rule — the cache key is the repository root the manifest lives under, §2.7) | The manifest is per-checkout; a single global cache misclassifies worktree paths. | **Divergence — reconcile** (§2.7) |
| D-4 | Authoritative commit-time surface | giter Close Gate is authoritative (§2.7) | **The bash-seam commit-intent guard is authoritative for the COMMIT moment; `stage.sh` (exit 78) is authoritative for the RELEASE** | The Close Gate runs *after* merge+push (`agents/giter/workflow.md:191-192`); it can refuse the *close*, not the commit. **RULING FOLDED (A1, 2026-12-05): IN SCOPE, ACCEPTED; RULED (architect §1): A-extended + D + C-reduced.** See §3.4. | **RESOLVED** (§3.4) |
| D-5 | Phase the manifest ships in | Phase B ("router + manifest", §3) | **Phase A** (the gate needs the vocabulary on day one) | Without a vocabulary, the gate cannot classify and must refuse every commit. | **Divergence — reconcile** (§7) |
| D-6 | Read-through rule | shadow by class (§2.5) | **Shadow by NEWER (`st_mtime_ns`)** — architect §7 supersedes the earlier shadow-by-PRESENCE (D-6 v2) | One rule, no second classification pass; `st_mtime_ns` is the house's own invalidation trigger (`filesystem.py:348-352`, `:451-452`) — a `git pull`/checkout bumps the committed mtime and resolves the stale-copy hazard. | **Divergence — reconcile** (§2.6) |
| D-7 | Kill-switch coupling | `ENSEMBLE_EPHEMERAL_REDIRECT` gates the redirect only (§2.4) | **~~The same flag downgrades the stray-write gate to report-only~~ — STRUCK (architect §5: a DEFECT).** Adopted semantics: `"0"` ⇒ router OFF, tripwire ON (trigger only), reconciler OFF, **gate STILL ENFORCING** (same refusal set) but LOUDER (ERROR at startup + a manual fix line); garbage ⇒ treated as ON; no value yields report-only. | "The tree becomes uncommittable" held only if the refusal were unactionable; the refusal names the mirror, so the agent relocates and commits. Implementing report-only would let an env var silently disarm the security layer. | **RESOLVED (architect §5)** (§9) |

---

## Design at a glance

The Emperor asked for three outcomes: (a) a new `.ephemeral/` at the project root mirroring `.agents/`; (b) agents split their writes between the two; (c) sensitive material stops reaching git and the diff gets smaller.

The design answers them with **one instrument and one vocabulary**:

- **Vocabulary (R2' — superseding B1):** TWO manifest layers — a DAEMON-SHIPPED DEFAULT manifest (so every project gets sensible behaviour with no per-project work beyond the one ignore line — which is also the activation switch (a checkout without `/.ephemeral/` in its root `.gitignore` gets NO redirect: status quo)) AND a per-project override at `.agents/shared/ephemeral-manifest.yaml` (committed, self-excluded from routing). UNMATCHED → DURABLE (fail-safe). Most-specific-wins; project override over daemon default.
- **Instrument (R1):** `ephemeral-router` — module `daemon/services/ephemeral_router.py`, entry point `route_write_path()`. It rewrites a write target from `.agents/<rest>` to `.ephemeral/<rest>` at the two post-resolve write sites, and gives the read side a shadow so the agent still finds what it just wrote.
- **Bash write-side (R1' — superseding B2; corrected by architect F2):** the filesystem router covers the 26 write_file agents; of the 16 that deny both write tools, **13 are bash-only writers** (aegis, approver×2, ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper) and **3 have NO write path at all** (maintenancer, project-manager, skill-keeper deny bash too). A filesystem-only router misses the developer. THE BASH LANE NEEDS AN INSTRUMENT: a pre-call command-text tripwire PLUS a post-call reconciler that relocates new/modified ephemeral-shaped files into `.ephemeral/` and reports the relocation in the tool result.
- **Three enforcement points (R1/R3):** (i) write-time redirect (FS + bash), (ii) commit-time leak gate, fail-closed, (iii) a narrow anchored `.gitignore` rule for `.ephemeral/` only.
- **The sharp edge (R2):** VERDICTS ARE DURABLE, EVIDENCE IS EPHEMERAL. A gate PASS/FAIL receipt whose subject may vanish is irreplaceable and is written by INSTRUMENT into a durable receipts class — never by convention. **A-1 (folded 2026-12-05): NO NEW PATH CLASS** — the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`. The manifest splits RESULTS/ BY SHAPE: direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral. A path router CANNOT split a file; the prompt rule (bulk output → the run dir; the report links to it) covers the "a verdict can embed bulk" case.
- **The honest limit (R5):** `.ephemeral/` is **not** a security boundary against local readers. The split protects against GIT exposure and shrinks the diff; the discipline that actually matters is that the value is never written to a file at all. The gate catches the VALUE; the split reduces the VOLUME.

---

## 1. Classification rule (R2') — two-layer manifest, fail-safe durable

### 1.1 Two manifest layers (correcting the single-file shape)

R2' (superseding B1) replaces the single-file model with TWO layers:

| Layer | Location | Scope | Precedence |
|---|---|---|---|
| **Daemon-shipped default manifest** | shipped with the daemon (part of the release payload, alongside `agents/`, `docs/guidelines/`, etc.) | every project gets sensible behaviour with **no per-project work beyond the one ignore line — which is also the activation switch (a checkout without `/.ephemeral/` in its root `.gitignore` gets NO redirect: status quo)** | **lower** — project override wins |
| **Per-project override** | `.agents/shared/ephemeral-manifest.yaml` (committed, self-excluded from routing) | this project's vocabulary | **higher** — overrides the daemon default on a per-class basis |

- The daemon default carries the classes the inventory supports (§1.5 / §4).
- A project may **add** classes, **reclassify** a daemon-default class (e.g. mark a class durable that the default marks ephemeral), or **narrow** a pattern. It may not **delete** a daemon-default class without an explicit `class: disabled` entry (so the override is auditable rather than a silent removal).
- **Most-specific-wins** applies within a layer (§1.4); **project-over-daemon** applies across layers.
- **Self-exclusion:** the per-project manifest's own path is never classified (§1.3, three guarantees).

### 1.2 The fail-safe rule — UNMATCHED → DURABLE

**UNMATCHED → DURABLE.** An unknown artifact stays committed rather than vanishing. Churn is recoverable; a lost artifact of record is not. This is the single most important property of the classifier, and it is why the default is durable even though the commission's goal is to shrink the diff: the split reduces future churn, it must not risk future loss.

### 1.3 The regenerability test (operational, three conjunctive clauses)

A path class is **REGENERABLE** (→ ephemeral) **iff all three** hold:

| Clause | Question | Required record | Failure meaning |
|---|---|---|---|
| (a) Generator | "Is there a recorded command that recreates this content?" | the generator command line, verbatim, in the class entry | No command ⇒ **irreplaceable** |
| (b) Inputs | "Are the inputs it consumed recorded by reference?" | input references (commit shas, run ids, source paths, config refs) sufficient to re-run (a) | Unrecorded inputs ⇒ **irreplaceable** |
| (c) Subject | "Does the subject the artifact describes still exist?" | the subject's liveness rule | Subject gone ⇒ **irreplaceable** (the receipt case — §1.6) |

The test is applied **once per class**, at manifest-review time, and recorded in the manifest entry. It is not re-derived per file.

### 1.4 Matching semantics and precedence

- **Matched against what:** the path **relative to the repository root** — the worktree root returned by `git rev-parse --show-toplevel` (NOT "checkout root"; see §2.2 for the root-anchor rule), after normalization (`os.path.realpath`).
- **Pattern shape:** globs rooted at `.agents/`. `**` crosses separators; `*` does not. A pattern that does not begin with `.agents/` is **rejected at load time** (fail loud).
- **Precedence:** most-specific-wins within a layer (more segments, then longer literal prefix); a tie with differing durability ⇒ the manifest **fails to load**. Across layers: project override over daemon default.
- **Unmatched ⇒ DURABLE** (§1.2).
- **Fail-loud conditions:** unparseable YAML; duplicate `id`; invalid glob; a pattern not rooted at `.agents/`; an ambiguous tie with differing durability; a pattern matching the manifest's own path.

### 1.5 The manifest IS the vocabulary — location, schema, self-exclusion

**Per-project location:** `.agents/shared/ephemeral-manifest.yaml` (committed, durable, reviewed).

Justification over the alternatives (verified at this checkout):

- **Repo-root `config/`** — does not exist at the repo root (verified: no `config/` directory). Creating a new root directory for one file is heavier than reusing the tree that already carries cross-agent durable artifacts.
- **`.agents/shared/ephemeral-manifest.json`** — rejected: the manifest is reviewed by humans in a diff; YAML reads better in review, and the daemon already parses YAML (`config.yaml` via `daemon/config.py`).
- **Under `.ephemeral/`** — rejected: it would be ignored by git and therefore unreviewable.
- **Per-agent manifests** — rejected: fragments the vocabulary, which R2 forbids.

**The manifest is itself durable and self-excluded** — three independent guarantees (as in the previous edition): no matching class pattern; self-exclusion invariant (the loader refuses to classify its own file); unmatched→durable backstop.

**Schema (v1):** `version`, `classes[]` with `id`, `path_pattern`, `class` ∈ `{ephemeral, durable, disabled}`, `owner`, `review` block, plus `regenerability_test` for ephemeral entries, `written_by_instrument` for durable receipts entries, and **`pending: true`** (used at 10+ sites — marks a class that ships as `durable` but is awaiting a ruling; the amendment is a visible diff). `class: disabled` + required `reason:`/`disabled_by:` is the auditable way to remove a daemon-default class (the loader verifies no other effective pattern re-matches the disabled class's patterns with differing durability).

### 1.6 The sharp edge — VERDICTS ARE DURABLE, EVIDENCE IS EPHEMERAL (A-1: NO NEW PATH CLASS — RESOLVED)

A gate PASS/FAIL receipt whose subject may vanish is **irreplaceable** (clause (c) of the regenerability test fails by construction). **A-1 (leader ruling, 2026-12-05): NO NEW PATH CLASS.** The durable receipt class IS the **direct dated report** `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB — gate verdicts). There is no separate `.agents/<agent>/receipts/**` class; the manifest splits RESULTS/ BY SHAPE instead (below).

The manifest therefore splits **RESULTS/ BY SHAPE**:

| Shape under `tester/RESULTS/` | Class | Rationale |
|---|---|---|
| direct `*.md` (the dated report) | **durable** — the receipt class | the verdict of record; cited by plans and by the daemon |
| `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` | **ephemeral** | bulk evidence; regenerable from the run |
| `*.{py,txt,png,json,sh}` | **ephemeral** | non-markdown artifacts are never the receipt |

**The "a verdict can embed bulk" case:** a path router **cannot split a file** — it cannot make the prose durable and the embedded bulk ephemeral. The prompt rule covers this: **bulk output → the run dir; the report links to it.** The dated report stays durable; the bulk lives under `<dated-run-dir>/` and is redirected. A report that inlines bulk instead of linking is a prompt-discipline violation, caught by the review lane.

**Size-based demotion of oversized reports is a NAMED FOLLOW-UP, not v1** (A-1): reports that embed bulk instead of linking would be demoted by size; the threshold and the demotion mechanism are out of scope here.

**"BY INSTRUMENT"** (retained): the receipt is written by the gate tooling at a hard-coded durable path; the agent never hand-writes a verdict into `RESULTS/`. The manifest's `written_by_instrument` field records ownership; enforcement is the instrument's write site. The concrete write-site change list (implementation phase; several are prompt/doc edits → prompt-versioning lane) relocates instruments from `.agents/tester/RESULTS/<date>-<slug>.md` to the durable class — but since A-1 says the durable class IS `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`, **the relocation is a no-op for the report itself**; only the bulk artifacts move.

### 1.7 The canonical manifest class list (v1 — use exactly)

**DURABLE (committed, never redirected):**
`tester/RESULTS/<YYYY-MM-DD>-<slug>.md` + `sonic-<slug>-results.md` (direct dated .md = THE RECEIPT CLASS, A-1) · `tester/LESSONS/**` · `tester/PACKS.md` · `tester/QUARANTINE.md` · `tester/MOCK_TESTS.md` · `tester/README.md` · `tester/rules/**` (user-owned) · `tester/skills/**` · `tester/mutation/**` · `tester/harness/**/*.py` (test code) · `shared/planning/**` (THE WHOLE SUBTREE — see M4 correction below) · `shared/context.md` · `shared/conventions.md` · `shared/metrics/tool-categories.json` (durable by necessity) · `shared/incident-*.md` · `shared/analysis-*.md` · `shared/writing-block.md` · `shared/tasks-job-investigation.md` · `shared/job-system-review.md` (post-mortems cited by daemon source) · `approver/**` · `reviewer/RESULTS/<YYYY-MM-DD>-<slug>.md` · `tidier/notes.md` (growing → size-split follow-up) · `project-skills/**`.

**EPHEMERAL (redirected):**
`tester/RESULTS/*.{py,txt,png,json,sh}` · `tester/RESULTS/raw/**` · `tester/RESULTS/assets/**` · `tester/RESULTS/evidence/**` · `tester/RESULTS/<dated-run-dir>/**` · `tester/EVIDENCE/**` (incl. the 7 junit .xml) · `tester/harness/**/{raw,out}/**` + `**/*.out` · `coder/RESULTS/**` · `devops/RESULTS/**` · `worker/probes/**` · `tidier/.scratch_*` · `shared/working/**` · `shared/handoff/**` · `shared/ensemble-reviews/**` · `reviewer/memory.md` · `**/*.log` · `**/*.junit.xml` · `**/coverage*`.

**First manifest review candidates (leader L4: ACCEPT durable-by-default — R2' fail-safe; no `[PENDING-CLASSIFICATION]` marker remains):**

| id | pattern (relative to `.agents/`) | interim class | deciding rule | owner |
|---|---|---|---|---|
| `planning-nonmd-data` | `shared/planning/*/*.{json,tsv,csv,jsonl}` | **durable** (`pending: true`) | R2 regenerability test (recorded generator + input refs + subject gone) UNLESS a committed test/pack reads it (`tests/helpers/plane_catalog_fixture.py:41`) ⇒ durable | leader + architect |
| `plan-adjacent` | `shared/planning/*/{implementation-plan,research}/**` | **durable** (`pending: true`) | plan-adjacent ⇒ durable unless the regenerability test passes | architect |
| `planning-other-deeper` | `shared/planning/*/<other deeper>/**` | **durable** (`pending: true`) | explicitly un-ignored in `.gitignore` ⇒ durable (`video-team/data/` per `.gitignore:29-32`), else the regenerability test | leader |
| `pok-metadata-cap` | `shared/metrics/pok-metadata-cap-*.md` | **durable** (`pending: true`) | has a committed reader ⇒ durable else ephemeral (reader not found — UNVERIFIED) | wanderer + architect |
| `designer-specs` | `designer/specs/**` | **durable** (`pending: true`) | design contract of record (served `design/` contract) ⇒ durable else ephemeral (report calls it misfiled) | designer + architect |
| `oversized-reports` | `tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (bulk-embedded) | **durable** (`pending: true`) | receipt class durable but reports embed bulk output ⇒ size-based demotion is a NAMED FOLLOW-UP, not v1 | architect |

**DEFAULT: UNMATCHED → DURABLE** (R2' fail-safe).

**M4 correction (M4 cascade, 2026-12-05):** the inventory worker enumerated the served set and the code read confirms it: the `planning` live_views root is `project_scoped` at `.agents/shared/planning` with **NO `required_rel_subpath` and NO `allowed_extensions`** (`daemon/config.py:5594-5661`; `daemon/services/live_views.py:60-70` URL shape `/views/planning/<project_shortname>/<rel>`, `:1099-1100` dispatch, `:1141`, `:1205-1208`), so the **ENTIRE `.agents/shared/planning/` tree is served** — and with no `.ephemeral` fallback root in v1 (leader M4), **NOTHING under that served root may be redirected**. Therefore the whole `shared/planning/**` subtree is **DURABLE in v1** (the served surfaces are never redirected). Accepted cost: planning evidence-like subdirs 749 files / 19.22 MiB (wanderer, inventory §A.2 S4) + plan record `*.md` 1,663 files / 48.90 MiB (§A.2 S1) stay committed. Of the pixels alone, ~2.9 MiB (the leader's original estimate covered only the pixels subdirs); the served root is the whole tree — the cost is larger than the original estimate. The canonical class list is in `inventory.md` (§"Manifest class list v1"); design.md carries the same list (the `evidence/*` → `evidence/**` glob fix — 74 nested files — is the load-bearing correction). **This is the canonical answer for the M4 open question; option (a) (reclassify served subdirs durable) is adopted.**

**M4 — served `pixels/` + `screenshots/` (reviewer finding, SUPERSEDED by the M4 correction above):** the original option set (reclassify served subdirs durable / add an `.ephemeral` fallback root / state the limitation in the guideline) is resolved in favour of (a) — the whole planning subtree is durable in v1, no fallback root, no redirect. The architect's config anchors: `daemon/config.py:5594-5661`; `daemon/services/live_views.py:64-66`, `:1099-1100`, `:1141`, `:1205-1208`; 0 hits for `live_views` in design/decisions/overview/test-strategy (the finding was never picked up until the inventory worker enumerated the served set).

### 1.8 The canonical class list — source and verification

The class list above is the **wanderer's reconciled class list** (persisted in `inventory.md`, §"Reconciled manifest classification" + §"Manifest class list v1"); this design carries it verbatim. This design does not re-derive the numbers; where a number is the wanderer's citation it is marked as such. The first-manifest-review-candidates rows are the rows the leader must settle at the first manifest review; they ship as `durable` with `pending: true` so the amendment is a visible diff.

**Class-list drift tripwire (reviewer O-8, cycle 2):** the class list in this design's §1.5/§1.7 vs `inventory.md:349-395` (the canonical list) must never drift. The planned test that pins doc↔manifest parity is **`tests/unit/test_ephemeral_default_manifest_doc_parity.py`** (architect §4): parse `DEFAULT_MANIFEST_YAML` with the SAME loader; extract the fenced ```yaml block from the shipped guideline `docs/guidelines/guideline-ephemeral-split.md` anchored by `# ephemeral-default-classes-v1`; assert id SETS equal, (id → durability) MAPS equal, doc version == `DEFAULT_MANIFEST_VERSION`, every id has a one-line description. **Planned status:** this test is a Phase-3 deliverable (the doc-parity leg); it must go RED on a seeded doc row the manifest lacks (the MUTATION-PROVEN idiom) — if it is not present at review time, the drift tripwire is **planned, not landed**, and the fold record must say so.

---

## 2. Redirect mechanism (R1') — the `ephemeral-router` instrument + the bash write-side

### 2.1 Instrument identity

| Property | Value |
|---|---|
| **Instrument name** | `ephemeral-router` |
| **Module** | `daemon/services/ephemeral_router.py` (D-1) |
| **Primary entry point** | `route_write_path(path: Path, *, agent_id: str \| None = None) -> RouteDecision` (D-2) |
| **Supporting API** | `classify_path(path: Path) -> PathClass` · `shadow_read_path(path: Path) -> Path \| None` · `merge_listing(dir_path: Path) -> list[ListingEntry]` · `load_manifest(root: Path) -> Manifest` |
| **Decision type** | `RouteDecision(original: Path, target: Path, redirected: bool, class_id: str \| None, manifest_version: str, reason: str)` |
| **Kill-switch** | `ENSEMBLE_EPHEMERAL_REDIRECT` — §9 |

### 2.2 The mirror rule and ROOT DETERMINATION

**Mirror rule:** `.agents/<rest>` → `.ephemeral/<rest>`, where `<rest>` is everything after the `.agents/` segment.

**Root determination — the parent of the `.agents/` segment.** The mirror root is computed from the path itself, not from configuration:

```
resolved:  /home/nea/ensemble-src-wt-ephemeral-split/.agents/tester/RESULTS/x.md
anchor:    the ".agents" segment
root:      /home/nea/ensemble-src-wt-ephemeral-split          <- parent of the anchor
target:    /home/nea/ensemble-src-wt-ephemeral-split/.ephemeral/tester/RESULTS/x.md
```

**RULE (leader, verbatim intent): the redirect is ACTIVE only when the `.agents` anchor's parent is the REPOSITORY ROOT** — the worktree root returned by `git rev-parse --show-toplevel`, which is where the anchored `/.ephemeral/` ignore rule (§3.1), the first-segment `.ephemeral` hard rule (§3.4 D-4) and the `-- .ephemeral` L2 leg (§3.2) all live. **HOW the router obtains the root:** `git -C <anchor parent> rev-parse --show-toplevel`, run once per process and cached; not-a-git-repo ⇒ no redirect. **PROOF:** anchor parent == show-toplevel ⇒ the mirror `<repo>/.ephemeral/…` is covered by all three root-keyed mechanisms (§3.1 ignore, §3.4 hard rule, §3.2 L2). **NESTED-ANCHOR FAIL-SAFE:** ANY other `.agents` anchor — the nested `legacy/.agents`, `legacy/agent-prompt-immutability-sweep/2026-10-14-user-directive/.agents`, or a monorepo sub-project root — is **UNMATCHED ⇒ DURABLE** (the write stays exactly where the agent put it; nothing redirects; nothing is created under `legacy/`). **v1 LIMITATION:** a project root that is not the repository root gets no redirect in v1 (v1.1 item).  **AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/` (read once per REPOSITORY ROOT per process — keyed and invalidated WITH the manifest cache by that root `.gitignore`'s `(mtime, size)`; NOT process-wide: in a multi-checkout daemon a process-wide flag would let the first checkout probed decide for every other checkout). Absent the ignore line ⇒ NO redirect ⇒ UNMATCHED ⇒ DURABLE (status quo; nothing moves). The ignore line is therefore the per-repository opt-in switch — 'do not rely on agent discipline — rely on the ignore' made structural. PROOF: redirect set ≡ ignore-rule set by construction in every checkout, so the giter's G2 CLEAN gate (`agents/giter/workflow.md:102`) and the guard's untracked leg can pass. Follow-up (owner: each project's lane): other projects adopt by adding the ignore line.** No env var, no config key, no project-id plumbing.

Rules and edges (as in the previous edition): outermost anchor wins; no anchor ⇒ no classification; absolute paths handled; normalization before anchor computation (`os.path.realpath`, because the absolute branch of `WorkspaceGuard._resolve_target` returns `Path(path).expanduser()` without resolution — `daemon/services/workspace_guard.py:112-118`); reuse `WorkspaceGuard.resolve_strict` (`:52-67`) and `_normed_contains` (`:121-129`).

### 2.3 Enforcement point (i) — write-time, at the two post-resolve sites

The single path-resolution seam is `_resolve_within_workdir` (`daemon/tools/filesystem.py:909-959`), used by `write_file` / `edit_file` / `read_file` / `list_directory`. The hook is placed at the **two post-resolve write sites** — the same two sites where the prompt-artifact refusal guard is wired (`daemon/tools/prompt_artifacts.py:11`):

| Site | Resolve | Hook | Guard | Then |
|---|---|---|---|---|
| `write_file` | `daemon/tools/filesystem.py:1978` | **between :1978 and :1985** | `check_write` at `:1985` | mkdir parents `:1991` → lock `:1997` → append `:2000` / atomic write `:2019` → read-back verify `:2026-2030` |
| `edit_file` | `daemon/tools/filesystem.py:2458` | **between :2458 and :2466** | `check_write` at `:2466` | lock `:2490` → atomic write `:2511` (CAS commit + rollback in `daemon/tools/_edit_engine.py`) |

#### 2.3.0 Router placement — POST-RESOLVE hook, NOT inside the resolver (M1 — the reviewer's correction, adopted)

**The design §2.3 placement is the correct one; plan-overview T2.1 was wrong and must be corrected against it.** The router is a **POST-RESOLVE hook at the two WRITE call sites** (`filesystem.py:1978→:1985` for write_file, `:2458→:2466` for edit_file). The resolver `_resolve_within_workdir` (`:909-959`) stays **RESOLUTION-ONLY**:

- It is **shared with reads** (`read_file :1440`, `list_directory :1349`) and has **no read/write discriminator** — the precedent is `daemon/tools/prompt_artifacts.py:18-19`: "a resolver-INTERNAL guard would fire on reads". Putting the redirect inside the resolver would re-home a file the agent is trying to *read* (a committed historical RESULTS doc) into `.ephemeral/` and return the wrong bytes.
- **Absolute glob/grep roots bypass it entirely** via `_resolve_search_root` (`:979`) — the abs bypass is at `:1026-1027` (relative-only delegation). An absolute root never reaches `_resolve_within_workdir`.
- **READ-side shadowing is §2.6's job, NOT the resolver's.** The resolver resolves; the write-side hook redirects; the read-side reads through. Three separate concerns, three separate sites.

#### 2.3.1 The ordering fork — the redirect runs BEFORE `check_write` (RULE)

**Order: resolve → redirect → check_write → mkdir parents → atomic write.**

Reasoning (extending `decisions.md` §2.1): `check_write` must evaluate the path that will actually be written; the two guards are structurally disjoint (`check_write` protects `agents/<name>/*.md` — no dot; manifest patterns are rooted at `.agents/` — dot), so the order changes no existing verdict; the redirect's target parents are created by the existing mkdir at `:1991` after the decision.

#### 2.3.2 The edit-of-a-tracked-ephemeral-shaped file — copy-on-write into `.ephemeral/` (RULE)

**Case:** `edit_file` targets a path whose class is ephemeral and which **already exists** under `.agents/` as a committed file.

**Decision — copy-on-write; the committed original is never modified:** the engine's read source becomes the mirrored path (seeded from the committed original's bytes via `_atomic_write_bytes`, `:1819`, when the mirror is absent); the engine applies the edit to the mirror (CAS bookkeeping and rollback at `:2511` + `_edit_engine.py` all operate on the mirrored path); the committed original stays byte-identical.

**Why redirect at resolve time:** the edit engine hashes and CAS-commits the file it read (`_edit_engine.py`; atomic write at `:2511`). Redirecting only the write target while the engine reads the committed original would desynchronize the hash bookkeeping. Redirecting at resolve keeps read → apply → commit → rollback on one path.

**Known cost:** two divergent copies (committed original + ephemeral edited copy). Read-through (§2.6) prefers the ephemeral copy; the committed original remains reachable through git history.

**Implementation requirements (must-add):**
- `_atomic_write_bytes` (`filesystem.py:1819`) needs `mkdir(parents=True)` on a fresh mirror — the first write into a new `.ephemeral/` tree must not fail because the parent does not exist.
- **`write_file(append=True)` COW seed rule:** appending to a committed ephemeral-class file = COW first (seed the mirror from the committed bytes), then append. Without the seed, the append writes to a non-existent mirror path.
- **Refusal text** = "REFUSED … mv, do NOT rm" (architect §1.3): "do NOT `rm`/discard — relocate with `mv`" — G2 says "discard your own scratch", and without this line evidence gets destroyed.

### 2.4 Observability — the tool result MUST name the resolved path

The redirect is invisible to the agent's path habits but **not** to its output.

**In the tool result:**
```
[ephemeral] .agents/tester/RESULTS/2026-12-05-foo.md → .ephemeral/tester/RESULTS/2026-12-05-foo.md  (class=tester-results, manifest=1.0.0)
```
For `edit_file`, the redirect is carried as a field in the result payload (`redirect: {from, to, class, manifest_version}`), because that tool's success path returns a structured payload (`error_payload` shape at `filesystem.py:2462-2464`).

**In the daemon log** (one INFO line per redirected write, in the journal style used by the filesystem tool's scope-refusal logging at `daemon/tools/filesystem.py:1070-1082`; adopted from `decisions.md` §2.10):
```
ephemeral_redirect agent=<agent_id> tool=<write_file|edit_file> original=<relpath> target=<relpath> class=<class_id> manifest_version=<version>
```
No file content is logged.

### 2.5 Interaction with the lock registry and the atomic writers

- **Lock registry:** `_canonical_path_lock` (`:1758-1795`) is keyed on `os.path.realpath` of the target. Because the redirect happens **before** the lock is taken (`write_file` locks at `:1997`; `edit_file` at `:2490`), the lock keys on the **mirrored** path — two writers reaching the same logical file by different strings contend on one lock key. No split-brain.
- **Atomic writers:** `_atomic_write_text` (`:1875-1966`) and `_atomic_write_bytes` (`:1819-1872`) create their temp file in the **target's own directory** and rename. Because the target is now the mirrored path, the temp file is created under `.ephemeral/…` and the rename is same-filesystem ⇒ atomicity holds. Side effect: the temp file lands inside the git-ignored tree.
- **Read-back verify** (`write_file` `:2026-2030`) compares the bytes just written at the mirrored path against the intended content.
- **Parent creation** (`:1991`) creates the mirrored parents; the `.ephemeral/` tree materializes lazily.

### 2.6 The READ side — read-through, listing union, and the walk allowlist

The agent's mental model must survive the split: *"I wrote to `.agents/tester/RESULTS/x.md`, I read it back, I get my bytes."*

#### 2.6.1 `read_file` (`:1430-1524`) — read-through, shadow by NEWER (architect §7 — supersedes the earlier shadow-by-PRESENCE)

After resolve (`:1444`), if the resolved path lies under a `.agents/` anchor: compute the mirror **M** (manifest-INDEPENDENT, from the path's `.agents` anchor). **The mirror computation REUSES the router's activation predicate:** (i) the anchor's parent is the repository root AND (ii) the checkout's root `.gitignore` carries `/.ephemeral/`; in a NON-ADOPTING checkout the read side NEVER consults a mirror (no mirror read, no shadowing). Then: (1) **M absent** ⇒ read the committed path **C** (byte-identical to today); (2) **M present, C absent** ⇒ read M; (3) **both present** ⇒ compare `st_mtime_ns`: **M newer** ⇒ read M (the shadow); **C newer** ⇒ read C (a `git pull`/checkout rewrites the committed file and bumps its mtime — the stale-copy hazard resolved); **tie** ⇒ read M (the mirror) and log `shadow_tie` (prefer the mirror on a tie; the committed copy's mtime may be stale from a `cp -p`-style write, so the mirror wins). Why not a content hash: it answers "same?", not "newer?", and needs a new persistence surface; `st_mtime_ns` is the house's own invalidation trigger (`filesystem.py:348-352`, `:451-452`). **RULED (leader): mirror on tie** — a tie ⇒ read M (mirror) + a `shadow_tie` diagnostic log line; the "[committed copy is newer than <mirror>; mirror ignored]" header variant applies ONLY to the committed-newer case, and the tie header is `[mirror and committed copy share an mtime; mirror used — shadow_tie]`. Architect §7's ("tie ⇒ read C" / committed-copy) text is SUPERSEDED on the tie-break (his file stays untouched; this line + decisions.md §2O carry the correction). **KNOWN v1 LIMITATION (checkout-bump hazard):** a `git checkout`/merge of UNCHANGED content bumps the committed file's mtime and can shadow a newer mirror edit; the `+` marker is the visible signal; v1.1 = hash-or-size tiebreak.

Header line (preserving `:1467`): `File: <mirror> (<n> lines total) [ephemeral shadow of <committed>]` / `[committed copy is newer than <mirror>; mirror ignored]` / `[mirror and committed copy share an mtime; mirror used — shadow_tie]`; no mirror ⇒ unchanged. Disclosed residual: `cp -p`-style writes can preserve an old mtime.

`list_directory` — union, same rule (architect §7): the `+` marker means "the mirror shadows this entry" (M newer); appended LAST after `/`, `@`, `*` (`:1382-1387`); `_full_doc_` (`:1412`) states it.

`glob_files`/`grep_files` — **v1 = allowlist only, NO walk-root union** (architect §7 rules Q-D: the union changes `_bounded_walk` `:1110`, the capped traversal born of the 2026-09-23 16 GB walk incident).

`WALK_ALLOWED_HIDDEN_DIRS` (`filesystem.py:142-144`; pin test `tests/unit/test_filesystem_walk_guardrails.py:160-197`): add `.ephemeral` **CONTEXTUALLY, not flat** — a candidate named `.ephemeral` is traversable only when it is the **sibling of a `.agents` directory** (`(current / ".agents").is_dir()`), so `<checkout>/.ephemeral` is walkable and `<checkout>/src/.ephemeral` is not; exact-name matching preserved (near-misses `.ephemeral-x`/`.ephemerals` stay pruned — add them to the pin test). **Bounded by:** `WALK_MAX_DEPTH=10` (`:145`), `WALK_MAX_FILE_COUNT=10_000` (`:146`), `WALK_MAX_FILE_SIZE_BYTES=1_500_000` (`:147`), `WALK_TIMEOUT_SECONDS=20.0` (`:148`), `WALK_MAX_MATCHES_PER_CALL=10_000` (`:149`). **Plus a REQUIRED mirror sub-budget** (files + bytes) with its own `stopped_reason` (`ephemeral_budget`): the walk sorts `dirs[:]` (`:1192-1198`) so `.agents` precedes `.ephemeral` today — an ordering accident, not an invariant; a repo-root `**/*` glob ALREADY exceeds the 10,000 cap (18,110 tracked), so without the sub-budget the mirror moves the truncation point INTO the committed tree's share. The binding constraint on the mirror is the 20 s wall clock and the 1.5 MB per-file grep cap, not depth (mirror depth ≈ 4). **No opt-in** — the mirror must be findable by a plain grep or the agent cannot find what it just wrote.

#### 2.6.2 `list_directory` (`:1334-1420`) — union, same NEWER rule (architect §7)

After resolve (`:1353`), if under a `.agents/` anchor: union of committed + mirrored entries; the `+` marker means **"the mirror shadows this entry"** (M newer by `st_mtime_ns`) — appended LAST after `/` (directory), `@` (symlink), `*` (executable) (`:1382-1387`). Mirror-only and committed-only entries listed normally. `list_directory._full_doc_` (`:1412`) states the `+` marker.

#### 2.6.3 `glob_files` / `grep_files` — the walk allowlist (architect §7: CONTEXTUAL + sub-budget; v1 = allowlist only, NO walk-root union)

- `WALK_ALLOWED_HIDDEN_DIRS` (`daemon/tools/filesystem.py:142-144`) is currently `frozenset({".agents"})`; **every other dot-directory is pruned**. A new `.ephemeral/` would be **invisible to glob and grep** — the agent could not *find* what it just wrote.
- **Architect ruling (supersedes the flat add):** `.ephemeral` is traversable **CONTEXTUALLY, not flat** — only when it is the **sibling of a `.agents` directory** (`(current / ".agents").is_dir()`), so `<checkout>/.ephemeral` is walkable and `<checkout>/src/.ephemeral` is not. Exact-name matching preserved (near-misses `.ephemeral-x`/`.ephemerals` stay pruned — add them to the pin test `tests/unit/test_filesystem_walk_guardrails.py:160-197`).
- **REQUIRED mirror sub-budget** (files + bytes) with its own `stopped_reason` (`ephemeral_budget`): the walk sorts `dirs[:]` (`:1192-1198`) so `.agents` precedes `.ephemeral` today — an ordering accident, not an invariant; a repo-root `**/*` glob ALREADY exceeds the 10,000 cap (18,110 tracked), so without the sub-budget the mirror moves the truncation point INTO the committed tree's share.
- **Walk-root union: RULED OUT for v1** (architect §7; Q-D closed). The union would change `_bounded_walk` (`:1110`) — the capped traversal born of the 2026-09-23 16 GB walk incident. v1 ships the contextual allowlist only.

#### 2.6.4 R4's loader question — answered explicitly (C1 confirmed)

**Does the shared-context loader (`list_context` / `read_context`) also read `.ephemeral/shared/`? NO — and nothing about it changes.**

Confirmed by two independent investigators (C1): the loader resolves `{tempdir}/ensemble/context/{context_key}/` through `resolve_context_dir()` (`daemon/services/context_tools.py:24-40`), consumed by `daemon/tools/context_tools.py:57-115`, `daemon/mcp/kb_server.py:464-516`, and `daemon/services/context_injection.py:12`. **It does not read `.agents/shared/` at all.** R4's premise is false (matching `decisions.md`'s R4 "MODIFIED" row).

Consequences: no loader change is required; the loader's store is a tempdir — already ephemeral by construction, already outside git; `.ephemeral/shared/` is reachable through the filesystem read tools (read-through + listing union), which is where project files belong; durable shared artifacts stay committed (`planning/`, `conventions.md`, `context.md`, verified present under `.agents/shared/`); the project-tree readers a mirror must not break are unaffected (project-skill-source loader's depth-exact glob `.agents/<ns>/skills/<name>/skill.json` with realpath containment and fail-loud `path_escape` at `daemon/services/project_skill_source/manifest.py:6-28`; doc-commit denylist `.agents/` at `daemon/services/doc_commit_service.py:98-99`).

**The mirror of `shared/` is for WRITES ONLY.** There is no `.ephemeral/shared/` loader question.

### 2.7 Manifest loading, caching, and degradation

| Concern | Rule |
|---|---|
| **Discovery** | The manifest lives at `<root>/.agents/shared/ephemeral-manifest.yaml`, where `<root>` is the REPOSITORY root; the redirect is active only for a ROOT anchor (§2.2), so a nested anchor never reaches discovery (UNMATCHED ⇒ DURABLE). No configuration, no path override. |
| **Cache** | Keyed by **root** (not global), invalidated by the manifest's `(mtime, size)` — one `stat` per call (D-3). A manifest amendment takes effect **without a daemon restart**. |
| **Manifest missing / unparseable** | The **redirect degrades to a no-op** (today's behaviour: files stay where they are) — the router is a convenience, not a guard. The **stray-write gate degrades to REFUSAL** — it is a guard and cannot declare "clean" without a vocabulary. |
| **Kill-switch** | `ENSEMBLE_EPHEMERAL_REDIRECT=0` disables the redirect (router OFF, reconciler OFF, tripwire ON as trigger only) — the gate **STAYS ENFORCING**; never report-only (architect §5). See §9. |

### 2.8 Coverage boundary — which writers are in scope (R1' — the bash gap)

**Read-side note (M1):** absolute glob/grep roots bypass `_resolve_within_workdir` entirely (`_resolve_search_root :979`, abs bypass `:1026-1027`) — the router does not see them, by construction. That is why the read-side shadow (§2.6) is a separate concern and must not be folded into the resolver.

R1' (superseding B2; corrected by architect F2) corrects the single most important gap in the previous edition: the filesystem router covers the **26 write_file agents**; 16 deny both write tools, and of those **13 have bash in their allow-list** (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper) and write via bash (`daemon/tools/bash.py:1315`; spawn `:1506`/`:1516`; NO filesystem write guard); **3 deny bash as well** — `maintenancer`, `project-manager`, `skill-keeper` — and therefore have **no file-write path at all** through the standard tools. A filesystem-only router misses the developer.

**THE BASH LANE NEEDS AN INSTRUMENT.** Two complementary mechanisms:

#### (a) Pre-call command-text tripwire (pure intent, no I/O)

A pure, execution-position-aware scan of the bash command string that detects **command shapes that can create or modify a path under `.agents/`**:

- redirections: `>`, `>>`, `>|`, `<>` (e.g. `cat > .agents/tester/RESULTS/x.md`, `echo … > .agents/…`)
- `tee`, `cp`, `mv`, `install`, `rsync`
- `python -c` / `python3 -c` / `perl -e` / `ruby -e` / `node -e` (script bodies that open files)
- `git add` / `git commit` (the commit-intent surface — §3.4)
- heredocs (`<<`, `<<-`) whose target is a path under `.agents/`
- wrappers (`sudo`, `env`, `nohup`, `bash -c`, `sh -c`, `eval`, `xargs`) peeled/recursed, per the `_systemctl_guard.py` discipline (the 2026-11-18 triple outage: raw substring tests under-block variable-indirected commands and over-block non-executing prose)

The scanner reuses/extracts the execution-position machinery from `daemon/tools/_systemctl_guard.py` (currently private — `_scan_segments`, `_scan`, `_read_dollar`, `_read_backtick` are not in `__all__` at `:180-196`). The reuse shape is an open item (**Q-A**, §11.2).

#### (b) Post-call reconciler (I/O over the working-tree delta)

After the bash command completes, the tool **reconciles** the working tree: it scans the `.agents/` subtree for new or modified paths whose class is ephemeral, **relocates** each into its mirrored `.ephemeral/` path, and **reports the relocation in the tool result**:

```
[ephemeral-reconciled] .agents/tester/RESULTS/raw/2026-12-05-foo.txt → .ephemeral/tester/RESULTS/raw/2026-12-05-foo.txt  (class=bulk-evidence, manifest=1.0.0)
```

- The reconciler is the **safety net**, not the primary mechanism: it catches what the tripwire missed (a Python script that writes a file via an open() call the tripwire cannot parse). **The bash reconciler applies the SAME two conditions as the router — root anchor (§2.2 (i)) AND the ignore line (§2.2 (ii)); it is bound explicitly, not only through the classifier.**
- It is scoped to the **affected subtree** (the `.agents/` tree under the command's workdir), not a full-repo scan, to keep the cost bounded.
- It **reports** rather than silently relocates: the tool result names every relocation, so the agent and a human reading the transcript can audit it.

#### Interaction with the commit-intent guard (§3.4)

The bash write-side and the commit-intent guard are **different surfaces**:

| Surface | Role | Trigger |
|---|---|---|
| **Bash write-side tripwire + reconciler** | **RELOCATES** ephemeral-shaped files that bash created under `.agents/` into `.ephemeral/` | a bash command completes |
| **Commit-intent guard** | **REFUSES** a `git commit` that would carry an ephemeral-shaped file under `.agents/` | a `git … commit` execution position is detected |

The reconciler is the first line of defence (it fixes the write); the commit-intent guard is the last (it refuses the commit if the reconciler missed something or the write came from a non-bash path). An operator must never be able to disable the commit-intent guard while leaving the reconciler active, because the reconciler's coverage is best-effort.

#### Cost/safety questions for the architect (to be judged)

1. **Reconciler cost:** a full `.agents/` subtree scan after every bash command that touches the filesystem is potentially expensive. The architect must decide the trigger set (which command shapes warrant a reconcile) and whether the reconcile is gated on a cheap pre-check (mtime/size delta of the `.agents/` tree).
2. **Race safety:** the reconciler's relocation must be atomic (reuse `_atomic_write_bytes` + `_canonical_path_lock`) and must not race with a concurrent `write_file` to the same path.
3. **Residual risk if the reconciler is rejected:** if the architect rejects the reconciler, the leak gate + the prompt line are the remaining defences — but the prompt line is a policy agents obey, not a mechanism, and the leak gate runs at commit time, not write time. The residual risk is that an agent's bash write lands under `.agents/` and is committed before the gate fires (e.g. an agent that commits in the same bash command). **If any part of the bash write-side is rejected, the residual risk must be named explicitly** — see §11.2 **Q-B**.

#### 2.8 Coverage boundary — which writers are in scope (updated for R1')

| Writer | In scope? | Why |
|---|---|---|
| `write_file` (`filesystem.py:1970-2030`) | **YES** | Post-resolve site `:1978`. |
| `edit_file` (`filesystem.py:~2458-2511`) | **YES** | Post-resolve site `:2458`; copy-on-write (§2.3.2). |
| `doc_write` (`daemon/tools/doc_write.py:88-135`) | **NO (v1)** | Own seam: relative-only resolution + `_ALLOWLIST_PREFIXES`. Caught by the commit-time gate. **RULING FOLDED (A2, 2026-12-05): IN SCOPE for the `.ephemeral/` deny** — `doc_write.py:57-64`, `comment_edit.py:64-71`, `doc_commit_service.py:99` deny `.agents/`; they MUST deny `.ephemeral/` too, or those agents gain write access to the ephemeral tree. Add to the implementation file map + test strategy. |
| `comment_edit` (`daemon/tools/comment_edit.py:129-146`) | **NO (v1)** | Own seam: extension-scoped. Caught by the commit-time gate. Same `.ephemeral/` deny obligation (A2). |
| `knowledge_tools` | **NO (v1)** | Own seam: writes under a tempdir `context_dir` — already ephemeral by construction (§2.6.4). |
| `view_write` | **NO (v1)** | Own seam: writes under the reports root. |
| `bash` (`daemon/tools/bash.py:1506-1524`) | **YES (R1')** | The bash write-side instrument (tripwire + reconciler, §2.8). No longer an accepted-risk escape hatch. |

### 2.9 The bash escape hatch — STATED EXPLICITLY (corrected by R1')

The previous edition called bash an "accepted-risk escape hatch". **R1' supersedes this.** Bash is no longer an escape hatch: it now has the tripwire + reconciler. What remains is the **residual risk** if the tripwire misses a command shape (a novel Python one-liner, an obscure shell construct) — that residual is caught by the reconciler (best-effort) and then by the commit-intent guard (last resort). **Re-worded (architect §1.1):** for leak PREVENTION the gate is the **ONLY daemon-side mechanism** — the router prevents *creation*, the gate prevents *commit*. The guideline must state that plainly; it is not a "backstop", it is the last preventive layer before origin (the stage leg is the release backstop).

### 2.10 What the redirect does NOT change

- **Prompt artifacts** — `agents/<name>/*.md` lives in a different tree (`agents/`, not `.agents/`); no manifest pattern can reach it (§1.7).
- **The `agents/`, `daemon/`, `frontend/`, `plugins/`, `scripts/`, `tests/`, `docs/` trees** — outside the manifest's vocabulary by construction.
- **`data/`, `test-results/`, and the other already-ignored roots** — unaffected.
- **Reads of committed historical files** — unchanged.

---

## 3. `.gitignore` + gates (R3') — the narrow rule, the proof gate, the commit-time guard, and the allowlist arms

### 3.1 The `.gitignore` rule — `/.ephemeral/`, anchored at the repository root

Appended to the root `.gitignore` (108 lines today), immediately after the `/.pytest-scratch/` block (`:105-108`):

```gitignore
# Ephemeral agent artifacts (ephemeral-split): the mirror of .agents/ that
# holds regenerable evidence. Anchored at the ROOT on purpose: it matches
# ONLY the top-level .ephemeral/ tree and never a durable .agents/ path.
# The vocabulary that decides what lands here is the two-layer manifest
# (daemon default + .agents/shared/ephemeral-manifest.yaml); the leak gate
# that keeps ephemeral-shaped files out of .agents/ is the stray-write gate.
# DO NOT broaden this to .agents/** (that would hide planning artifacts).
/.ephemeral/
```

**Why this exact shape (as in the previous edition):** anchored at the root (precedent `/.f2gate-transcripts/` at `.gitignore:103`, `/.pytest-scratch/` at `:108`); honours the standing warning at `.gitignore:94-96` ("do NOT broaden to `.agents/`"); **not** `.agents/**/RESULTS/` (R3 explicitly forbids recreating the silent-failure mode in the other direction).

**R3' (superseding B3): the `.gitignore:95-96` ruling is HONORED.** Our rule is the anchored `/.ephemeral/` leaf; we do not touch any `.agents/` ignore rule. The redirect's anchor rule (§2.2) is keyed to this same repository root — that is why the rule is anchored and not broadened. **The ignore line is the ACTIVATION SWITCH:** the router activates only in checkouts whose root `.gitignore` carries this exact line (§2.2 condition (ii)) — redirect set ≡ ignore-rule set by construction.

### 3.2 The PROOF gate — named legs

**Artifacts:** `tests/ephemeral_leak_gate.py` (checker + CLI, thin wrapper over the daemon-side policy module; placement precedent `tests/shell_continuation_scan.py`); `daemon/services/ephemeral_leak_gate.py` (policy core); `tests/packs/ephemeral_split_gate_test.sh` (pack wrapper, house style `agents/tester/skills-template/test-pack-execution.md:16,36`); `daemon/tools/_git_commit_guard.py` (pure intent guard; precedent `daemon/tools/_systemctl_guard.py`).

**Legs** (each independently observable and RED on failure): L1 rule names itself; L2 nothing tracked (`git ls-files -- .ephemeral`, run from the repository root — the same root the redirect is anchored to, §2.2); L3 canary; L4 normalization escapes (including the symlink probes); L5 narrowness; L6 stray-write detection; L7 non-vacuity / mutation proof; L8 vocabulary integrity.

### 3.3 The stray-write gate message (actionable, exact text)

```
FAIL: ephemeral-shaped file under the committed tree.
  path:            .agents/tester/RESULTS/raw/2026-12-05-foo.txt
  class:           bulk-evidence (ephemeral)
  manifest_version: 1.0.0
  mirror:          .ephemeral/tester/RESULTS/raw/2026-12-05-foo.txt
  fix:             write to the mirror path above (the router maps
                   .agents/tester/RESULTS/raw/... to .ephemeral/tester/RESULTS/raw/...
                   automatically), or amend the manifest
                   (.agents/shared/ephemeral-manifest.yaml) to reclassify the
                   class as durable, then re-run this gate.
```

It names the **path**, the **class**, the **manifest version**, the **mirror** and the **fix**. It never echoes file content.

### 3.4 WIRING — the commit-time guard + the D-4 verdict + the holes

**The constraint, verified:** the repo has **no commit-time machinery** — no `.githooks/`, no `.pre-commit-config.yaml`, no `.github/workflows/`, no `core.hooksPath`. The existing gates are lane/stage-run scripts: `tests/shell_continuation_scan.py`, `test/packs/credential_literal_scan_test.sh` (directory `test/`, verified — not `tests/packs/`), `scripts/security-audit/*`; `stage.sh`'s `_stage_tool_usage_artifacts_drift_report` (`scripts/upgrade/stage.sh:555-582`) is **informational only** (`:677-683`).

**Where commits actually happen:** a lane commits its own evidence (Close Gate G2 demands a clean tree *before* the merge and says so: "commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`)" — `agents/giter/workflow.md:102`). The giter's landing order is merge → push → stage → Close Gate (`agents/giter/workflow.md:191-192`); the Close Gate runs **after** the commit and the merge. It can refuse the *close*, not the commit.

**Conclusion — the single authoritative COMMIT-TIME surface is the daemon's bash seam, at the commit moment** (D-4 divergence, now folded as a ruling).

**Mechanism:** when a bash command contains a `git … commit` **execution position**, the daemon runs the index check (L6) against the manifest and **refuses the command** if it would commit an ephemeral-shaped path under `.agents/`.

- **Intent detection must be structural, never a raw substring test.** The repo has already paid for this lesson: `daemon/tools/_systemctl_guard.py` documents the 2026-11-18 triple outage caused by a plain substring match over raw command text — it under-blocked variable-indirected commands and over-blocked non-executing prose (a heredoc that merely *mentions* a command).
- **The scanner is currently private.** `_systemctl_guard.__all__` (`:180-196`) exports the predicates but not the segment scanner (`_scan_segments`, `_scan`, `_read_dollar`, `_read_backtick` are module-private). The reuse shape is an open item (**Q-A**, §11.2).
- **Two-part structure:** (i) **pure** intent detection (no I/O, unit-testable) in `daemon/tools/_git_commit_guard.py`; (ii) the **I/O** check (index + manifest classification) in `daemon/services/ephemeral_leak_gate.py`.
- **Fail-closed semantics.** A detected violation ⇒ hard refusal. A check that cannot run (manifest missing/unparseable, not a git repository) ⇒ refusal when the index contains any path under `.agents/` (the gate has no runtime break-glass — §9.2); otherwise the commit proceeds with a WARNING line.

#### D-4 verdict — RULED (architect §1) — SOUND AS PRIMARY, NOT SUFFICIENT AS WRITTEN

The architect's verdict: the bash seam is the right enforcement point **as PRIMARY** — and the only daemon-side one for leak PREVENTION — but **NOT as designed**. Two design defects must be fixed, and the adopted shape is **A-extended + D + C-reduced** (reference: architect §1.1, §1.2's 26-hole table, §1.3's fail-closed semantics table):

- **Defect 1 (wrong instant, wrong verb set):** a pre-spawn check of `git diff --cached` sees the index BEFORE the same command line's `git add` runs; and the trigger "a `git … commit` execution position" is blind to every commit-PRODUCING verb that carries no `commit` token — above all **`git merge --no-ff`, the giter's landing path** (architect §1.2 hole 9). → **Settled-index rule** (holes 1/2/6/7: refuse a commit intent paired in the SAME command with an index-mutating verb) + **merge-family range check** (classify the incoming range `git diff --name-status HEAD...<rev> -- .agents/`; unresolvable operand ⇒ fail-closed; a durable-only range proceeds) + **`add`-under-`.agents/` trigger also in v1** (leader L6: gated by the same tripwire regex so unmatched commands pay nothing).
- **Defect 2 (classifier inversion on the mirror tree, hole 25):** the manifest rejects patterns not rooted at `.agents/` and defaults UNMATCHED ⇒ DURABLE, so `.ephemeral/**` is *always durable* and a force-added mirror file **passes the gate**. → **A manifest-INDEPENDENT hard rule in the gate: first path segment `.ephemeral` ⇒ refuse** (keyed on the FIRST path segment relative to the REPOSITORY root — consistent with §2.2's root-anchor rule). **Activation predicate = the router's (§2.2 (i)+(ii)):** the hard rule is INERT in a NON-ADOPTING checkout — without (i) the root anchor or (ii) the `/.ephemeral/` ignore line there is nothing to refuse, so the rule never fires outside an adopting checkout (never a refusal with an unactionable fix line).
- **Wiring at FOUR seams** (architect §1.2 holes 14–16, 26): (i) `bash` string + argv forms (pin both in tests); (ii) **`proc_run` FAIL-CLOSED — never inherit N9's fail-open** (`proc_tools.py:1721/:1731/:2633-2651`); (iii) `service_start` (before `spawn()`, fail-closed — no command guard exists in that track); (iv) `doc_commit_service`'s `DOC_PATH_DENYLIST` + `.ephemeral/` (it never passes through the bash tool — invisible to any bash-seam guard).
- **C-reduced** (the write-side tripwire + reconciler): the tripwire is the **TRIGGER** only; the reconciler relocates **NEW untracked** ephemeral-shaped files only, and **REPORT-ONLY** for modified-tracked (no auto-restore under a possibly-running writer). It serves G2 cleanliness + ergonomics — **never the leak layer** (architect §1.4).
- **D:** `stage.sh` exit-78 AUTHORITATIVE at RELEASE; the Close Gate = detector (as before).

**Fail-closed semantics (architect §1.3, binding):**

| Condition | Required behavior |
|---|---|
| Project manifest absent, daemon default present | Normal (two layers, §1.1) |
| Both absent, or any manifest unparseable / ambiguous tie / non-`.agents/` pattern | **REFUSE** any commit whose delta (index ∪ worktree-for-`-a` ∪ untracked) touches `.agents/` or `.ephemeral/`; a commit with no such path proceeds with a WARNING. The loader reads the **worktree** copy, never `HEAD:` — else the fix commit deadlocks; the refusal states the disk-first fix path. |
| `git` absent / cwd not a repository / `rev-parse --is-inside-work-tree` fails | **REFUSE** ("cannot verify index"). |
| Index check rc≠0 / error / timeout (hard cap ≈5 s) / classifier exception | **REFUSE**; a hung git must never hang the tool call; never copy N9 fail-open. |
| Refusal text | design.md §3.3 shape: path, class, `manifest=default:<v>+project:<v>`, mirror, fix; never echo content. **Two additions:** "do NOT `rm`/discard — relocate with `mv`" (G2 says "discard your own scratch" — without this line evidence gets destroyed); when the redirect is OFF the fix line is the manual `mkdir -p .ephemeral/<rest> && mv …`. **Activation (BL-1):** the gate activates under the router's two conditions (§2.2 (i)+(ii)); in a NON-ADOPTING checkout it is INERT — no refusal, no fix line (never a refusal with an unactionable fix line); in an ADOPTING checkout the refusal text must state the checkout's adopting status explicitly. |

The four constraints from the leader's A1 ruling (fail-closed; must not break the giter's Close Gate; inert for correctly-routed files; refusal names path + class + destination) are satisfied by the architect's shape: the settled-index rule + the range check cover the giter's `merge --no-ff`; the hard rule #25 keeps correctly-routed files out of the refusal set; the refusal text names the mirror.

**Re-wording "the leak gate is the backstop" (architect §1.1):** for leak PREVENTION the gate is the **ONLY daemon-side mechanism**; the router prevents *creation*, the gate prevents *commit*. It is not a "backstop" — it is the last preventive layer before origin, and the stage leg is the release backstop.

#### M6 — Merge-range pathspec (RULED must-fix)

The merge-family range check currently uses `-- .agents/`, which **can never return `.ephemeral/**`** (so hard rule #25 has no input at the pre-origin point). **Drop the limiter** — use `-- .agents/ .ephemeral/` (or no pathspec at all). Additionally:

- **Specify the index and untracked legs' pathspecs explicitly** (no limiter) — the docs currently disagree (plan-overview.md:102 has no limiter; architecture-recommendation.md:117 and test-strategy.md:219 show `-- .agents/`).
- **Allow `D` (deleted) status** in the range check — a deleted ephemeral-shaped file is itself a signal.
- **Add the test `test_merge_range_with_ephemeral_first_segment_is_refused`** (five tests in `TestMergeFamilyRangeCheck` today, none with a `.ephemeral` path).
- **Quote the trap in the rationale:** `coding`'s defense ("gitignored, so tracked files cannot exist in a merge") is exactly the trap the plan's own L2 leg (F5) exists for — **40 tracked files under `test-results/` despite `.gitignore:68`**. An ignore rule neither untracks nor prevents a later `-f`. L2 (`git ls-files -- .ephemeral` empty) is therefore a STANDING leg (every gate run + every stage), never a one-time Phase-1 proof.

#### M7 — `git pull` refusal + settled-index scope (RULED must-fix)

**(a) The guard REFUSES `git pull` in a checkout carrying a project `.agents/` or `.ephemeral/` root**, with the fix line `git fetch origin latest && git merge --no-ff origin/latest`. The ONE sealed-prompt ceremony rewrites the giter's Step 3 (`agents/giter/workflow.md:188`) to that form — **ADD `:188` to the ceremony's edit list next to `:102`** (§7.7). Rationale: `pull` is a fetch+merge with an unknowable pre-state; the merge-family range check needs the `refs/remotes/origin/latest` that `fetch` provides deterministically; the fetch+merge form is already the house landing pattern.

**(b) Settled-index scope:** the guard is **ACTIVE ONLY in checkouts with a project `.agents/` or `.ephemeral/` root at the repo root** — INERT elsewhere (a fail-closed refuse in repos without `.agents/` would break every other project's commits; Q-C resolved: inert, documented). **WITHIN such checkouts the settled-index check is UNCONDITIONAL on index content** — not limited to `-A`/`.`/literal pathspecs. State it in §3.4 AND in the §7.5A scope-rulings block (SE-2).

#### M8 — Classifier module API (spec refinement)

**[EXECUTED — cycle 2, CG-2/N-1; landed at :1271-1278; marked cycle 3]** Add to §6: the public function names; a `repo_root` **PARAMETER** replacing the module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`, which is derived from the test file's location); the control test's `tracked_files` monkeypatch retarget (`:1311`); keep TOKEN parts-assembled (`:148`); **DISCLOSE** that the pinned digest (`:156-158`) ships in code.

**Reconciliation of the "WARNING" paragraph vs the table's "REFUSE" (reviewer must-add):** the fail-closed table (architect §1.3) is authoritative — every failure mode is REFUSE, not WARNING. The only WARNING is for a commit whose delta touches neither `.agents/` nor `.ephemeral/` (proceeds with a WARNING). The earlier "otherwise the commit proceeds with a WARNING line" in §3.4's fail-closed semantics referred ONLY to the no-touch case — not to any manifest/git failure.

**Coverage matrix:**

| Surface | Role | Authority |
|---|---|---|
| bash-seam commit-intent guard | the COMMIT moment for agent-issued commits | **authoritative — commit-time** |
| `stage.sh` pre-stage refusal leg (`exit 78`) | scans the **source checkout's tracked tree** (not the payload) for NEW/MODIFIED ephemeral-shaped paths under `.agents/` since the baseline, and refuses the stage | **authoritative — release-time** |
| giter Close Gate G2 amendment | refuses to CLOSE a tree that contains a committed ephemeral-shaped path | lane/landing refusal — **runs after the merge**, so it is a detector, not a preventer |
| `tests/packs/ephemeral_split_gate_test.sh` (PACKS.md-registered) | lane-time sweep | lane-time detector |
| credential sweep extension (§6) | catches the **VALUE** anywhere, at test time | value-level net |

**A repo-local git hook (`core.hooksPath`) as optional hardening** — NOT adopted in v1, raised as a **leader ruling** (Q-G, §11.2): it would close the bash-bypass gap but creates a new repo infrastructure class with a bootstrap obligation.

### 3.5 The R3' allowlist arms (EVERY allowlist gains an `.ephemeral` arm — never a swap)

**Exit criterion (must-add — reviewer lower-severity; leader GITIGNORE-FIRST, satisfiable form):** the `.gitignore` rule (`/.ephemeral/`) is the **FIRST commit in the feature branch, before any T2.x change lands** — an explicit Phase exit criterion (R7: gates first). An uncommitted rule still ignores in-lane, and the L2 leg catches a tracked `.ephemeral` — but deliverable 7 ("no window where a secret reaches the committed tree") needs the explicit ordering proof. The ordering proof is: the `.gitignore` commit is the FIRST commit in the feature branch, before the manifest, before the router, before the gate.

**Both regexes widened (reviewer must-add):** the **test at `:609`** exercises `CROSS_AGENT_PATH_RE` (`:239`); widen BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`) to add an operational-path exclusion, BEFORE any prompt edit. This joins the regex-first sequencing (arm #3's ordering constraint): the regex MUST be extended before any prompt names `.ephemeral/`.

R3' (superseding B3): the rule is additive — every allowlist that names `.agents` gains an `.ephemeral` arm alongside it; no allowlist is swapped or narrowed.

| # | Allowlist / gate | Location | What changes | Why it is binding |
|---|---|---|---|---|
| 1 | `WALK_ALLOWED_HIDDEN_DIRS` | `daemon/tools/filesystem.py:142` (pin test `tests/unit/test_filesystem_walk_guardrails.py:163-197`) | extend CONTEXTUALLY per the §2.6.3 ruling (NOT a flat add): a candidate named `.ephemeral` is traversable only when it is the **sibling of a `.agents` directory** (`(current / ".agents").is_dir()`) — `<checkout>/.ephemeral` walkable, `<checkout>/src/.ephemeral` pruned; exact-name matching preserved (near-misses stay pruned) | without it, `.ephemeral/` is invisible to `glob_files`/`grep_files` — the agent cannot *find* what it just wrote (R1 read-side) |
| 2 | `tests/integration/test_lcancheck_family_separation.py` | `:967`, `:969`, `:971`, `:1087` (unclassified path ⇒ FAIL) | add `.ephemeral/` to the classified set | an unclassified path is a FAIL; `.ephemeral/` must be classified, not missed |
| 3 | `tests/unit/tools/test_prompt_section_reference_integrity.py` | `:255-273` (prompts naming `.ephemeral/...` ⇒ FAIL) | **extend the regex BEFORE any prompt names `.ephemeral/`** | **ORDERING CONSTRAINT (binding):** this regex MUST be extended before any prompt names `.ephemeral/...`, or the integrity check goes RED on the very prompts that are supposed to document the split. Make the ordering explicit in the migration (§7) and in the test strategy. |
| 4 | `scripts/upgrade/stage.sh` | `:506`, `:558` (stage reads COMMITTED `.agents/shared/planning/tool-usage-metrics-p1/*.json`) | keep reading the committed `.agents/` path; add a parallel read of `.ephemeral/` only if a class is promoted to durable | stage reads COMMITTED `.agents/` — must stay committed; `.ephemeral/` is ignored and cannot be staged |
| 5 | `daemon/services/project_skill_source/manifest.py` | `:150`, `:168` (containment refuses anything outside `realpath(root)/.agents`) | decide whether `.ephemeral/` skills are legal at all and make the containment **deliberate** | today `.ephemeral/` skills are **REJECTED, not missed** — the containment refuses anything outside `realpath(root)/.agents`. The design decision: **`.ephemeral/` skills are NOT legal in v1** (skills are durable artifacts of record; a skill that lives in an ignored tree cannot be shared or reviewed). The containment is therefore correct as-is, but the refusal must be **explicit and documented** (a comment + a test), not an accident of the path check. |

The `.gitignore:95-96` ruling ("tight leaf only — do NOT broaden to `.agents/`") is HONORED: our rule is the anchored `/.ephemeral/` leaf; we do not touch any `.agents/` ignore rule.

### 3.6 The exemption mechanism — deliberately none (v1)

There is **no per-commit override, no allow-list file, and no `--force` flag** on the stray-write gate (`decisions.md` §2.8). If a durable artifact is misclassified, the fix is a **reviewed manifest amendment** (version bump + review block).

**The one documented exception** is the kill-switch (§9): `ENSEMBLE_EPHEMERAL_REDIRECT=0` turns the redirect OFF while the gate **STAYS ENFORCING** — never report-only (architect §5).

### 3.7 What the `.gitignore` rule does NOT protect against

Stated explicitly: the rule keeps `.ephemeral/` out of git. It does **not** keep an ephemeral-shaped file written **under `.agents/`** out of git. That file is protected by (i) the write-time redirect (which stops it being created there) and (ii) the commit-time leak gate (which refuses the commit). The rule is the third and last layer.

---

## 4. Inventory — corrected measurement basis, non-reproducible rows, and the persisted inventory

### 4.1 The persisted inventory

`inventory.md` (same directory) now carries the wanderer's verbatim report plus the reconciled class list. This design consumes it; it does not re-derive the numbers.

### 4.2 R8' — the measurement basis is CORRECTED

**The brief's numbers reproduce exactly at the main checkout HEAD `bf4bfde6e` (2026-11-14), NOT at `5a4fc688b`.** The wanderer measured at `5a4fc688b` (2026-12-05T12:28Z–12:56Z) and found a different tree:

| Metric | Brief's number (at `bf4bfde6e`, 2026-11-14) | Wanderer's measurement (at `5a4fc688b`, 2026-12-05) |
|---|---|---|
| Whole tree | 15,921 files / 318.54 MiB | **18,110 files / 370.24 MiB** |
| `.agents/` | 5,756 files / 143.60 MiB (45% of tracked bytes) | **7,274 files / 179.60 MiB (48.5% of tracked bytes)** |
| Commits in between | — | **2,224 commits** added 1,518 files / ≈36.0 MiB under `.agents/` with **ZERO deletions** (≈72 files / ≈1.7 MiB per day) |
| Ephemeral-candidate | ≈3,900 files / ≈115 MiB (≈36% of tracked tree) | **≈3,775 files / ≈113 MiB = 52% of `.agents/` files and 63% of its bytes** |

**Presentation rule:** use the TIP numbers (`5a4fc688b`) as BEFORE; present the brief's numbers as the older reading **WITH BOTH TIMESTAMPS**. The gap is a finding — do not average it, do not reconcile it away. The 2,224-commit, zero-deletion growth is itself evidence of the churn problem the commission exists to solve.

### 4.3 Non-reproducible rows (report the gap)

The brief's `evidence/ 1,329 / 57.36 MiB` row **does not reproduce** under three counting rules: substring 1,145→1,183; exact dir segment 661→664; dir-segment-contains 1,105→1,131. The brief's `.log 698 / 22.74` counting rule is unknown. **Report the gap; keep the numbers labelled as the brief's.** Do not re-derive them into a single figure — the disagreement is the finding (`plan-body-ledger-agreement` / "where two honest counts disagree the gap is the finding").

### 4.4 The known shapes (consumed, not re-derived)

| Shape | Files | Bytes (MiB) | Class in §1.7 | Note |
|---|---|---|---|---|
| `RESULTS/` | 2,591 | 58.29 | `tester-results` → ephemeral (bulk shapes); direct dated `.md` → durable (A-1) | **2 of the 3 credential-exposure files were here** |
| `evidence/` | 1,329 | 57.36 | `bulk-evidence` → ephemeral **except** the planning sub-class | the planning sub-class is **RESOLVED — DURABLE in v1 (M4)** (§4.5 — [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root]) |
| `.log` | 698 | 22.74 | `run-logs` → ephemeral | |
| junit | 7 | 0.83 | `junit-output` → ephemeral | |
| coverage | 17 | 0.04 | `coverage-output` → ephemeral | |
| scratch | 11 | 0.07 | `scratch` → ephemeral | |
| **(candidate total)** | **≈3,900 (brief) / ≈3,775 (tip)** | **≈115 / ≈113** | — | ≈36% / 52% of `.agents/` files — a **ceiling**, and an **ESTIMATE** |

Agent directories (mirror targets): `tester` 3,385 / 89.59 MiB; `shared` 2,219 / 52.59; `approver` 123 / 0.84; `tidier/reviewer/designer/coder/worker/devops/project-skills` 29 / 0.37. Total `.agents/`: 5,756 / 143.60 MiB (brief) or 7,274 / 179.60 MiB (tip).

### 4.5 The planning-evidence sub-class — RESOLVED-PARTIALLY (leader fold, 2026-12-05)

The wanderer's report has landed and is persisted verbatim in `inventory.md` (400 lines, reconciled classification at §"Reconciled manifest classification"). The leader ruled OQ-3 **RESOLVED-PARTIALLY**:

- ~~**Named planning-evidence subdirs are EPHEMERAL**~~ — **SUPERSEDED by M4: DURABLE in v1** — inventory S4: 749 files / 19.22 MiB under `shared/planning/<feature>/{evidence,pixels,screenshots,p3-*,evidence-rederiv-*,fe-t1-build,*-evidence,selftest,mutation-harness,verdicts,observations,phaseC,c2-fe-gate,repair,*-gate}/**`. No prompt instructs committing them; they landed at lane clearance (`cc8d4af2f`, `b93deeb88`). ~~The class entry in the manifest carries `class: ephemeral`.~~ **No manifest class entry — the served `planning` root decides (M4); the S4 subdirs stay COMMITTED (749 files / 19.22 MiB).** [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root]
- **6 gray shapes ship as DURABLE with `pending: true`** (leader L4; the first-manifest-review-candidates table, §1.7): S2 (`shared/planning/<feature>/*.{json,tsv,csv,jsonl}` — R2 regenerability test unless a committed test/pack reads it), S5 (`{implementation-plan,research}/**` — plan-adjacent ⇒ durable unless regenerability test passes), S6 (`<other deeper>/**` — explicitly un-ignored in `.gitignore` ⇒ durable), S11 (`shared/metrics/pok-metadata-cap-*.md` — committed reader ⇒ durable else ephemeral), R4 (`designer/specs/**` — design contract of record ⇒ durable else ephemeral), T1-size (oversized direct reports — size-based demotion is a NAMED FOLLOW-UP, not v1).
- **Unmatched → DURABLE** (R2' fail-safe) remains the default.

The previous interim posture (".agents/shared/planning/*/evidence/** is durable until the wanderer's shape report and a leader ruling say otherwise") is **SUPERSEDED** by the above.

### 4.6 The inventory markers — ANSWERED (reconciliation, 2026-12-05)

The wanderer's report has landed and is persisted verbatim in `inventory.md` (400 lines), including the reconciled manifest classification (§"Reconciled manifest classification") and the canonical class list (§"Manifest class list v1"). The markers below are now **ANSWERED**; the historical wording is retained and a STATUS + answer column is added so the change is auditable. (Previously headed "The `[PENDING-INVENTORY]` markers — consolidated, with owner".)

| # | Marker (historical) | What was needed | STATUS | Answer (pointer into inventory.md) |
|---|---|---|---|---|
| I-1 | Per-agent file/byte breakdown beyond the listed dirs | exact counts + bytes | **SUPERSEDED — answered** | `inventory.md` §A.1–A.3 (tester 4,364 / 104.23 MiB; shared 2,667 / 72.57 MiB; approver/coder/reviewer/tidier/designer/devops/worker/project-skills in A.3) |
| I-2 | Exact path classes per agent (tester `RESULTS/` sub-shapes, tester `evidence/` layout) | the class patterns | **SUPERSEDED — answered** | `inventory.md` §"Reconciled manifest classification" T1–T14 (RESULTS split by shape; tester/EVIDENCE; LESSONS; PACKS; etc.) |
| I-3 | Any agent dir not in the known list | the full mirror inventory | **SUPERSEDED — answered** | `inventory.md` §A.3 roster (approver, coder, reviewer, tidier, designer, devops, worker, project-skills) |
| I-4 | `.agents/shared/planning/` split durable vs ephemeral | counts | **SUPERSEDED — answered** | `inventory.md` S1 (durable, 1,663 / 48.90 MiB), S4 (ephemeral, 749 / 19.22 MiB), S2/S5/S6 — **durable-by-default** (R2' fail-safe); first manifest review candidates — **M4: the whole served planning tree (S1 + S4) is DURABLE in v1 — no redirect, no manifest class entry** [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root] |
| I-5 | `bulk-evidence` pattern set (screenshots, raw outputs, capture dirs, tmp dumps) | the exact directory names | **SUPERSEDED — answered** | `inventory.md` T3/T4/T7/T8 + S4 enumeration |
| I-6 | The per-agent distribution of the candidate files | counts | **SUPERSEDED — answered** | `inventory.md` §A.7 (≈3,775 files / ≈113 MiB = 52% of `.agents/` files, 63% of its bytes) |
| I-7 | Whether any durable class needs a receipt sub-path distinct from `.agents/*/receipts/**` | the receipt shape | **SUPERSEDED — answered (A6)** | Leader A6: NO NEW PATH CLASS — the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB). The `.agents/*/receipts/**` pattern is retired. |
| I-8 | The mirror's own shape (pre-created `<agent>/` dirs vs lazy creation) | a ruling | **SUPERSEDED — answered** | `inventory.md` §"Path-class → manifest-pattern mapping notes" (lazy creation; the mirror materializes only where a write happens — §2.5) |

The manifest ships at v1 with the classes that are decidable from the known shapes; the classes above are amended as the inventory lands, each amendment carrying a version bump and a review block (§1.5).

---

## 5. Retention / janitor (R6') — a class in the sibling's automatic disk-management system

### 5.1 Module identity and placement

| Property | Value |
|---|---|
| **Module** | `scripts/maintenance/disk_class_ephemeral.py` |
| **Why that name** | The sibling's family is `disk_<facet>.py` (`disk_class_budget.py`, `disk_velocity.py`, `disk_reclaim_eligibility.py`, `disk_inflight_detector.py`); `disk_class_ephemeral.py` makes the family legible. |
| **Why `scripts/maintenance/` and not `daemon/services/`** | The class is a **peer** of the sibling's disk machinery, runs in the **maintenance lane**, and needs no daemon state. |
| **The cost of that placement** | A new file under `scripts/maintenance/` **hard-fails the executor-family census** (`scripts/upgrade/executor_family.sh:141-143`: "every regular file under that directory must be a declared member, with NO non-shipped allow-list"). The declaration and the stamp re-pin are part of the integration contract (§5.5). |

### 5.2 The budget — consume THEIR table; author no numbers

**This commission authors no budget values and no velocity thresholds.** The sibling's table is the ONE spec (POK `integration-01-one-spec-one-truth`).

The sibling's `BudgetEntry` (read from `scripts/maintenance/disk_class_budget.py:222-232` @6e27995e) is:

```python
@dataclass
class BudgetEntry:
    """One row of the per-class budget table."""
    class_key: str
    measured_bytes: Optional[int]
    byte_budget: int
    measured_label: str = ""
    guard: str = ""
    needs: str = ""
    provenance: str = ""
    measured: bool = True
    executability: str = NOT_EXECUTABLE
```

> **Re-anchor note:** the dataclass gained a ninth field, `executability: str = NOT_EXECUTABLE` (`:233` @6e27995e) — absent from the architect's read. The policy doc's table gained a matching **Executability** column (`resource-threshold-response.md:302` @6e27995e) and a new reserved class row `leak-detection` (`:312`). Both are the sibling's re-dispatch artefacts; our `ephemeral-dir` row now carries `executability=NOT_EXECUTABLE`.

with `BudgetStatus` ∈ {`WITHIN`, `OVER`, `UNKNOWN`} (`:213-218`), the table literal `BUDGET_TABLE: List[BudgetEntry]` (`:285`), the derived views `CLASS_KEYS` / `BUDGET_TABLE_BY_KEY` (`:431-433`), and `entry_for()` (`:437-438`).

**Two interface facts the registration MUST respect:**

1. **`BUDGET_TABLE_BY_KEY` is derived at import time** (`:433`). A `BUDGET_TABLE.append(...)` executed *after* `:433` would be **invisible to `entry_for()`** (`:437-438`). The registration must be an **insertion into the `BUDGET_TABLE` literal** (before its closing bracket at `:424`), not a post-hoc append.
2. **`BudgetEntry` has no age field and no sub-unit (per-subtree) field.** The sibling's model is one class → one **byte** budget; the action selects on BYTES and percentages are ceilings only (the sibling's own header, `:20-22`, `:42`). R6 asks for a per-class **size/age** budget **per `.ephemeral/<agent>/` subtree** — a granularity the sibling's row shape does not express.

**Resolution (architect §3.1: consume `ephemeral-dir`; never author a second class):** the sibling's table carries **one RESERVED row** (`class_key="ephemeral-dir"` @6e27995e `disk_class_budget.py:386-399`) and **our module owns the per-subtree allocation** — equal share derived at runtime (`share_i = floor(B/n)`, remainder = class headroom), plus the per-subtree **age** budget expressed against the sibling's existing age signal (`max_descendant_mtime` @6e27995e `disk_reclaim_eligibility.py:2040`, with the rule "the root's own mtime is CLOBBERED" `:2043` @6e27995e). The allocation rule is a reviewed artifact of this commission; the per-subtree questions are the seven `[PENDING-SIBLING-CONFIRM]` items S1–S7 (architect §2.3).

**Honest interim values:** `measured_bytes=None` (the class is not yet measured) — which the sibling's dataclass turns into `measured=False` + `measured_label=UNMEASURED` (`:238-242`), matching the sibling's own precedent for an unmeasured class (`:421-422`: "recorded HONESTLY as UNMEASURED; budget not yet defined; needs class ruling before enforcement"). `byte_budget` comes from the sibling's policy table; until then it stays `0` — under the sibling's semantics "any bytes are over budget", the honest posture for an unmeasured class.

**Scope note (M4 correction):** the janitor's per-subtree allocation covers `.ephemeral/` subtrees only. The entire `.agents/shared/planning/**` subtree is DURABLE in v1 (the served root is the whole planning tree, no `.ephemeral` fallback root) — so no planning artifact lands in `.ephemeral/` and the janitor never touches it. The per-subtree allocation therefore runs over `.ephemeral/<agent>/` subtrees only; the planning tree is never a reclaim candidate.

**`byte_budget == 0` tripwire (reviewer must-add):** until the Emperor rules, the janitor's `--apply` refuses with rc=2 while `byte_budget == 0` (architect §3.6 interlock). Additionally, a tripwire pins `byte_budget == 0` so the measure-only state cannot silently become armed — the same pattern as the sibling's revision guard (`test_resource_threshold_response_revision.py:152-183`).

### 5.3 Live-lane protection — never delete a live lane's scratch

The owner's lifecycle is the tap; a periodic sweep is only a **pump bounded by budget**. Five sibling legs, all consumed, none reimplemented (architect §3.4). **All sibling anchors below are re-anchored at OUR HEAD `6e27995e`** (the giter's fast-forward landed; the sibling files are now IN our tree — `scripts/maintenance/disk_class_budget.py` is present) — the canonical anchor map is decisions.md §2K.

| Leg | Sibling function / vocabulary (@6e27995e) | Effect on our class |
|---|---|---|
| **1. OWNERSHIP** | `evaluate_lane_ownership()` (`disk_reclaim_eligibility.py:1230`) over `lane_ownerships_from_kv_rows()` (`:1394`) with `census_complete = census_read_is_complete(rows)` (`:1383`); VALUES: `OWNED_BY_LIVE_LANE` / `OWNED_BY_DEAD_LANE` / `OWNERSHIP_UNKNOWN` / `NOT_OWNED` (`:292-295`) + `NOT_APPLICABLE` (`:325`) | LIVE ⇒ blocker; UNKNOWN ⇒ refusal; DEAD ⇒ permissive note; NOT_OWNED ⇒ permissive only on a complete census. **Census incomplete ⇒ MEASURE with ownership UNKNOWN (never a no-op); exit 3 ONLY on `--apply`** (OI-11 ruling of record: decisions.md:1175, design.md §11.1 S5, test-strategy.md:373/:374/:643 — the superseded WHOLE-pass-NO-OP shape is retired). **Census-acquisition convention to reuse:** the sibling already ships one — `retire_stage_trees.sh` takes the `wt.active.*`/`wt.claim.*` census rows from `--census <file>` or `$ENSEMBLE_WT_CENSUS` (a JSON object; `retire_stage_trees.sh:39`/`:96`/`:109`; loader `:283-295` — a MISSING/UNREADABLE/EMPTY census is an INCOMPLETE read ⇒ OWNERSHIP_UNKNOWN ⇒ REFUSAL, `:40-44`; consumer `:328-331` calls `lane_ownerships_from_kv_rows(rows)` + `census_read_is_complete(rows)`); our janitor reuses that convention instead of reading the KV store directly (no `scripts/maintenance/` module reads the KV census ⇒ without it `census_read_is_complete` would always be False). |
| **2. LIVENESS** | the OWNER's live-ness via the in-flight detector (`ENGAGED_INSTANCE_STATES :535`, `DEFAULT_IDLE_GRACE_S :589` = 6 h, `RECENT_LANE_WINDOW_HOURS :612` = 24 h) **plus** the unit's creator-PID marker (the `scripts/pytest_scratch.py:99-130` precedent: an unmarked dir is never deleted). `evaluate_liveness()` is NOT applied to residue units (structurally UNKNOWN ⇒ permanent no-op) — S2. | An engaged owner (or a lane with recent activity) ⇒ **NEVER RECLAIM**; an unmarked unit is never reclaimed. |
| **3. UNPUSHED** | `evaluate_unpushed_commits` (`:1436`), per-tree `origin/latest..HEAD`; VALUES `NO_UNPUSHED_COMMITS` / `UNPUSHED_COMMITS_PRESENT` / `UNKNOWN` (`:350-352` → blockers `unpushed:<n>_commits` `:1730-1733`) | PRESENT ⇒ blocker; UNKNOWN ⇒ refusal. |
| **4. CLEANLINESS = trackedness probe** | `git ls-files` (tracked ⇒ `clean=False`, blocker "durable content misfiled") + `git check-ignore` (not ignored ⇒ blocker) | a TRACKED file under `.ephemeral/` is durable content misfiled and is NEVER reclaimed. |
| **5. REGISTRATION** | `resolve_registration` (`:866`) puts every in-checkout unit at `REGISTERED_DESCENDANT` ⇒ blocked (`:1694-1697`). **Architect ruling: LOCAL OVERRIDE** — `decide_ephemeral_eligibility()` calls the sibling with the worktree verdict, then overrides ONLY the registration blocker, ONLY when all six S1 conditions hold (verdict exactly REGISTERED_DESCENDANT; unit under a `.ephemeral/` segment; `git check-ignore` says ignored; `git ls-files` says untracked; unit not itself a registered path; no other blocker and no unknown), and **NEVER for a registered non-canonical worktree** (the giter's `git worktree remove` owns that tree's lifetime). The receipt records the raw verdict, the override reason code and the clause. | 🔴 The one place a sibling veto is relaxed; the sibling-owned alternative stays S1 `[PENDING-SIBLING-CONFIRM]`. |

**Final verdict:** `decide_reclaim_eligibility()` (@6e27995e `:1653`) → `RECLAIMABLE` / `REFUSED` / `REFUSED_UNKNOWN` (`:384-386`); selection by `compute_ceiling_budget()` (`:1552`) and `select_by_bytes()` (`:1586`). Any UNKNOWN leg ⇒ `REFUSED_UNKNOWN` ⇒ **no deletion** (fail-closed).

**D4 PROTECT vocabulary (architect §2.2 — extracted, not guessed):** the policy doc v1.3.0 rules it verbatim — "the D4 protect class is ABSOLUTE — a tree whose commits exist NOWHERE ELSE is NEVER reclaimable until its owning lane pushes or the Emperor rules" (`resource-threshold-response.md:161`); the PROTECTED PATHS list (`:100-108`) is excluded at class level BEFORE matching; code-level `decide_reclaim_eligibility(..., protected: bool = False)` → blocker `protected:path_is_in_the_protected_set` (`:1662`, `:1699-1700`) @6e27995e. **Application to our class:** D4 is about trees whose *commits* exist nowhere else; `.ephemeral/` holds no commits, so the D4 leg is vacuous for our files — but the UNPUSHED leg still applies to the **containing checkout** (evaluated for real, leg 3 above), and "held/unheld" maps to the sibling's `/proc/*/cwd` held check. The D4 protect class STANDS.

**Ownership-vocabulary correction (architect §2.2 erratum):** the names `OWNERSHIP_LIVE_LANE` / `…_UNREGISTERED` in the previous edition were CONSTANT names, not values; the VALUES are `OWNED_BY_LIVE_LANE` / `OWNED_BY_DEAD_LANE` / `OWNERSHIP_UNKNOWN` / `NOT_OWNED` (leg 1 above) and `EXACT_REGISTERED` / `REGISTERED_ANCESTOR` / `REGISTERED_DESCENDANT` / `NOT_REGISTERED` / `ABSENT` / `AMBIGUOUS` / `UNKNOWN` (`:194-210`).

**Reuse, never reimplement:** `decide_reclaim_eligibility()` is the sibling's decision function — our class **consumes** it (plus the LOCAL override of §3.4 leg 5). Liveness (the OWNER's live-ness via the in-flight detector), ownership, and lane-ownership-from-KV are all sibling functions. Our module never reimplements liveness, ownership, or reclaimability — it maps our candidates into the sibling's vocabulary and lets the sibling decide.

**Janitor policy (architect §3.2–§3.6):** ONE class key `ephemeral-dir` — EDIT the RESERVED row IN PLACE (never a second key); equal-share derived allocation `share_i = floor(B/n)`, remainder = class headroom; age = `max_descendant_mtime` / `st_btime` (mtime fallback recorded), never a bare root mtime; floors ALIASED to sibling constants (6 h floor = `DEFAULT_STALE_AFTER_S :392`, 24 h class threshold = `RECENT_LANE_WINDOW_HOURS :612`, keep-3 scratch = `DEFAULT_KEEP :75`); oldest-first over the set `select_by_bytes()` returns; EXCESS only (`measured − byte_budget`); unit = the **deepest classified leaf** (never the subtree, never the agent dir); tap = owner terminal event; pump bounded (his "never" list: never on age/size alone, never because an owner is QUIET, never an untapped unit, never a tracked file or any `.agents/` path, never write to git, never delete the `.ephemeral/` ROOT, never reclaim to satisfy a percentage, never a registered non-canonical worktree's `.ephemeral/`); root set = the canonical checkout's `.ephemeral/` + roots outside registered worktrees; `--apply` REFUSES (rc=2) while `byte_budget == 0` ⇒ **v1 ships MEASURE-ONLY**; `run-residue` ONLY (five `DiskEvent.as_dict()` keys: `kind`, `bytes_total`, `bytes_per_hour`, `observed_at`, `detail` — `bytes_total` = DELTA reclaimed this pass (0 on a measure-only pass), no `bytes_per_hour`); exit codes 0 ok / 2 usage / 3 census-incomplete / 4 became-unsafe / 5 removal-failed.

**Events:** exactly `DiskEvent.as_dict()`'s five keys in a `{"events": [...]}` envelope; **ONE kind: `run-residue`** (a CONSUME kind); no invented kind (`parse_event` EXCLUDES unknown kinds, `:577-578`); **not** `test-leak`; **no reclamation event**. Append-a-RECORD via read-modify-write under lock (S4 — NOT a byte-append; see the transport ruling below). 🔴 **Transport ruling (never byte-append):** the event file is parsed WHOLE as JSON by `read_event_records` (`disk_inflight_detector.py:1990`) ⇒ a byte-level append corrupts it; our writer REUSES the sibling's primitives — read whole (`read_event_records`) → append the record → rewrite atomically via the `write_state` convention (temp file in the same directory + `os.replace`, `disk_inflight_detector.py:1838`) under an exclusive `fcntl.flock` on `<events-file>.lock`; there is NO dedicated event-writer function in the sibling today (the file has no producer) and no lock primitive under `scripts/maintenance/` ⇒ the plan adds the lock; NEVER byte-append. 🔴 **`bytes_total` is carried EXPLICITLY on every event we emit:** the consumer defaults an ABSENT `bytes_total` to 10 GiB (`scripts/maintenance/disk_velocity.py:225` `VELOCITY_EVENT_DEFAULTS[EVENT_KIND_RUN_RESIDUE]`) against `VELOCITY_TRIGGER_BYTES` ≈ 6.95 GiB (`:183-187`), so an event without the field would trip the floor. 🔴 Named gap: a per-run-growing `.ephemeral/` is leak-shaped and no existing kind names it honestly — the sample band still catches the rate. `bytes_total` = the DELTA of bytes actually reclaimed in THIS pass; ZERO on a measure-only pass; a `run-residue` event is emitted ONLY when the delta > 0 (a measure-only pass writes its measurement record — never a consumption event). The sibling consumes `run-residue` as one-shot consumption feeding `TRIGGER_REASON_EVENT_BYTES_FLOOR` (`scripts/maintenance/disk_velocity.py:205`, `:210-215`, `:696-698`, `:878-881`; `VELOCITY_TRIGGER_BYTES` `:183-187` ≈ 6.95 GiB) — a cumulative reading would trip its cleanup lane on phantom consumption. **Growth bound (honest):** `.ephemeral/` growth is UNBOUNDED while measure-only (no interim cap/alarm/refusal) — the honest state of an unruled class; the bound is the Emperor's byte budget (the only sanctioned limit).

**Long-lived roots only:** `.ephemeral/` inside a worktree **dies with the worktree** at Close Gate (`git worktree remove`). The janitor's real target is **LONG-LIVED ROOTS** — the main checkout + long-lived worktrees. Per-worktree ephemeral is reclaimed by the worktree lifecycle, not by the janitor. **Measure-pass runner (named):** `scripts/maintenance/disk_class_ephemeral.py --measure` is invoked by the hourly disk-threshold maintenance LANE (prompt-driven — the policy doc's standing order, `resource-threshold-response.md:11`/`:243`/`:295`) or MANUALLY; **no in-tree scheduler exists** for disk maintenance — the policy doc's standing order '90% disk cap -> run disk maintenance now; hourly checks; on a match trigger cleanup (parallel queue)' (`agents/ari/skills-template/resource-threshold-response.md:11`) with `VELOCITY_SAMPLING_CADENCE_S = 3600` (`:243`, "the detector's OWN hourly disk-threshold schedule", `:254`) and the poll cadence "hourly (one sample per hour minimum)" (`:295`); invocation-agnostic file/envelope form like `run_disk_inflight_detector.sh` (envelope `<repo>/scripts/maintenance/run_disk_inflight_detector.sh <repo> <db> [args...]`, header `:1-18`; the detector ships beside it at `/home/nea/agents-ensemble/current/scripts/maintenance/disk_inflight_detector.py` per `agents/maintenancer/skills-template/lane-disk-sweep.md:89`); manual invocation = the same command. `--apply` refuses (rc=2) while `byte_budget == 0` ⇒ v1 ships MEASURE-ONLY.

**What the janitor never does:** never delete a live lane's artifact; never delete a durable `.agents/` file; never touch the tracked tree; never rewrite git history; never delete a `.ephemeral/` subtree belonging to a lane whose owner has not completed.

### 5.4 The registration patch — ATOMIC IN-BRANCH (RETIRES the after-merge sequencing; sibling merged FIRST, we are SECOND for RELEASE ORDER only)

**Merge order DECIDED (architect F1/§3.7):** the sibling merged FIRST and shipped `v0.32.26` (`49411714d`, 13:12Z) with a HANDOFF commit after it (`772d1e8cb`, 13:21Z) — 66 commits ahead of our base (`5a4fc688b` → our HEAD `6e27995e`; the fast-forward has LANDED). The sibling **RESERVED our class key `ephemeral-dir`** in `BUDGET_TABLE` (`disk_class_budget.py:386-399` @6e27995e). Our module + our tests + our docs land in THIS lane **IN-BRANCH, atomically with the module (Phase 5)** — the merge was release-order only; the registration is an **EDIT of the RESERVED row**, not an inserted second key (the earlier `ephemeral-agent-artifacts` idea is REJECTED — it would be a second class for one thing, a second spec).

**The registration patch — 3 files in the SIBLING'S files, applied IN-BRANCH at Phase 5 (the sibling's files are already merged into our tree — `disk_class_budget.py` is PRESENT):**

**(1) `scripts/maintenance/disk_class_budget.py`** — EDIT the reserved `ephemeral-dir` row (`:386-399` @6e27995e); `byte_budget` stays `0` (the number is the Emperor's, not ours; 0 keeps the revision guard's `"ephemeral-dir": 0` pin true). **PATCH (a) TEXT FIX (reviewer M2/M8):** the earlier draft's `executability=NOT_EXECUTABLE,` **duplicates the kwarg already at `disk_class_budget.py:394`** (SyntaxError as written) — the in-place edit must change **ONLY** the `guard`/`needs`/`provenance` TEXT, preserving `class_key`, `measured_bytes=None`, `byte_budget=0`, `executability`. **Non-blocking:** route with the ceremony or a later prompt version.

```diff
      BudgetEntry(
          class_key="ephemeral-dir",
          measured_bytes=None,
          byte_budget=0,
          measured_label="UNMEASURED",
 -        guard="reserved — class name held for the .ephemeral/ commission; no budget "
 -        "and no janitor rule invented here",
 -        needs="owned by the .ephemeral/ commission (5f863964)",
          executability=NOT_EXECUTABLE,
 -        provenance="Reserved class name for the .ephemeral/ commission (5f863964), "
 -        "which is mapping this module's class-registration seam, budget namespace, "
 -        "and liveness predicate. No budget and no janitor rule invented here. "
 -        "Growth: not applicable (reserved).",
 +        guard="never reclaim a live lane's subtree (ownership OWNED_BY_LIVE_LANE / "
 +        "marker-PID live / owner-not-tapped => REFUSED); a TRACKED file under "
 +        ".ephemeral/ => REFUSED; the D4 protect class stands; any UNKNOWN leg "
 +        "=> REFUSED_UNKNOWN (no deletion)",
 +        needs="byte budget pending the Emperor's class ruling for the .ephemeral/ "
 +        "class — byte_budget stays 0 until then (the sibling's own unruled-class "
 +        "precedent, disk_class_budget.py:421-422); owned by the .ephemeral/ "
 +        "commission (5f863964)",
 +        provenance="Reserved class name EDITED IN PLACE by the .ephemeral/ "
 +        "commission (5f863964): ONE class row, ONE byte budget. The per-subtree "
 +        "allocation and the age policy live in "
 +        "scripts/maintenance/disk_class_ephemeral.py (equal share derived at "
 +        "runtime from byte_budget and the observed agent-subtree count; the "
 +        "remainder is class headroom; age = st_btime / max_descendant_mtime, never "
 +        "a root mtime; floor 6h, class threshold 24h, scratch keep-3 — all aliases "
 +        "of sibling constants). Reclaim unit = the deepest classified leaf; the "
 +        "owner's terminal event is the tap; the pump is a bounded safety net; "
 +        "--apply refuses while byte_budget == 0 (measure-only until ruled). "
 +        "No second budget table is authored here. Growth: not applicable "
 +        "(unmeasured).",
      ),
```

> ⚠️ **The architect's diff text PREDATES the `executability` field.** At @6e27995e the reserved row carries `executability=NOT_EXECUTABLE` (`disk_class_budget.py:394`), and `BudgetEntry` validates it in `__post_init__` (`:235-237`). Our in-place EDIT **preserves** that field — our janitor module is a non-exec `.py` (like `disk_inflight_detector.py`), so the executor-family census lists it in `executor_family_paths()` and **NOT** in `executor_family_exec_paths()`. Dropping the field would break `__post_init__` (`ValueError: invalid executability`).

**(2) policy doc `agents/ari/skills-template/resource-threshold-response.md`** — **Class 8** (`:198-203`) + table row (`:311`) @6e27995e; ⚠️ **the class was RENUMBERED at the rebase** — the architect's patch (b) targeted "Class 10 (`:202-206`)", which at @6e27995e is **Class 10 — leak detection** (`:213`); **ours is Class 8 — the `.ephemeral/` class name — not-executable** (`:198`), and Class 9 is now the 36 /tmp clones; ⚠️ **`:301` is BLANK** (the `ephemeral-dir` table row is at `:311`) — **verify the heading reads `.ephemeral/` before applying**; `plan-overview.md:156` carries the same warning. The heading now carries the suffix **"not-executable"** and the doc's table gained an **Executability** column (`:302`). The guard substring **`.ephemeral/ commission (5f863964)`** is still at **`:201`** and MUST be KEPT (a guard asserts it); the doc must NOT contain the string `"Emperor class ruling"` — write "the Emperor's class ruling"; budget cell stays the bare integer `0`, measured stays `UNMEASURED`, and the revision guard now ALSO pins `"ephemeral-dir": "not-executable"` (`tests/unit/test_resource_threshold_response_revision.py:48` @6e27995e; the guard's pinned-budgets dict keeps `"ephemeral-dir": 0`) (a PROMPT ARTIFACT — DB-versioned, human-session-only approval lane; it is a SEED: the live `skill_bank` row re-seeds only when `agents/ari/skill-set.yaml`'s `version` changes). **Version ruling: NO bump now (stays 1.3.0)** — key unchanged ⇒ ten rows in order; `byte_budget` 0 ⇒ the pin holds; UNMEASURED ⇒ measured parity holds. The doc must KEEP the substring ".ephemeral/ commission (5f863964)" and must NOT contain "Emperor class ruling" (write "the Emperor's class ruling").

**(3) executor-family additions** (order must equal the shell list — the byte-parity leg compares them) — three files: `scripts/upgrade/executor_family.sh` `executor_family_paths()` heredoc `:99-126` + one line (`scripts/maintenance/disk_class_ephemeral.py`, NOT in `executor_family_exec_paths()` — mode 100644); the daemon mirror `EXECUTOR_FAMILY_PATHS` (`daemon/tools/upgrade_journal.py:5276` @6e27995e); `tests/unit/test_disk_executor_family_declaration.py` `NEW_MEMBERS` (`:33-39` — the tuple opens at `:33`, its entries `:34-38`, closes `:39`) + `NON_EXEC_NEW` (`:41-46`). **SPLIT (BL-3):** the DECLARATION (`executor_family_paths()` member list) lands IN-BRANCH ATOMICALLY WITH THE MODULE at Phase 5 (census green, 'net-new reds = 0'); the STAMP/FLOOR RE-PIN (`PIPELINE_SCRIPTS_REV` in `scripts/upgrade/lib.sh` AND `PIPELINE_SCRIPTS_FLOOR_COMMIT` in `daemon/tools/upgrade_tools.py`, BOTH = the MERGE commit sha) is the post-merge FLOOR-BUMP step at Phase 7 via `bash scripts/bump-pipeline-floor.sh <merge-sha>` (ONE sha ⇒ both stamps; the bumper requires 40-hex, resolvable, ancestor-of-HEAD, stamp coverage EMPTY) — the proven house ceremony (precedent: floor_bump `e71a66e55` = merge `2147c0298`; the architect's ruling 8). **What each side actually asserts (a DIFFERENT assertion, so the two are not re-merged):** `tests/unit/test_disk_executor_family_declaration.py:103-113` asserts DECLARATION PRESENCE (every file under `scripts/maintenance/` is in the member list — an undeclared file fails the census); `scripts/upgrade/lib.sh:737-776` validates at STAGE time that `PIPELINE_SCRIPTS_REV` == `PIPELINE_SCRIPTS_FLOOR_COMMIT` and that the sha resolves in the tree.

**The drift-tripwire trap:** `tests/unit/test_disk_class_budget.py::test_drift_tripwire` (`:372-429` @6e27995e) — class-key SET equality, per-class byte-budget parity, measured-size parity, **and now EXECUTABILITY parity** (the sibling added `test_drift_tripwire_executability` at `:430` @6e27995e), skipped when the policy frontmatter version ≠ `EXPECTED_POLICY_VERSION`. 🔴 **When the budget ruling lands, the bump to 1.4.0 is MANDATORY and touches FOUR files together:** doc frontmatter; `agents/ari/skill-set.yaml` `version` (this is what re-seeds the LIVE row); `EXPECTED_POLICY_VERSION` (`disk_class_budget.py:123`); the guard's pinned budgets dict. Bumping the doc without the constant makes the drift tripwire's skip predicate fire — the guard silently stops guarding while the suite stays green (POK `plan-body-ledger-agreement`).

**Sequencing rule (binding — SUPERSEDES the architect §3.7 merge-then-patch order; leader M2):** (1) the module + its tests + the registration (a)+(c) + the executor-family declaration land ATOMICALLY IN THIS BRANCH at Phase 5; (2) the merge/release is ORDER-only, and `disk_class_budget.py` EXISTS in our tree (`:386-399` @6e27995e). (b) rides the Emperor's budget bump. The retired after-merge form would leave the executor-family member undeclared until Phase 7 ⇒ the strict census (`tests/unit/test_disk_executor_family_declaration.py:103-113`) RED through Phase 6 ⇒ 'net-new reds = 0' unattainable; scoping the census is REJECTED (decisions.md:1151). Our tests live under `tests/unit/` ⇒ no declaration.

---

## 6. Credential-gate integration (R5') — the scope answer + the four code writers

### 6.1 What the v0.32.23 sweep actually is (verified)

`tests/unit/test_credential_literal_scan.py` (1,379 lines) is a **pytest tree-walk gate**, and it is **test-time only** — no daemon hook, no schedule, no boot pass, no commit hook.

Its scope is the **tracked** file set: `REPO_ROOT = Path(__file__).resolve().parent.parent.parent` (`:138`) — **RETIRED by M8: the module moved to `daemon/services/credential_literal_scan.py`, `repo_root` is a PARAMETER, and the module-level `REPO_ROOT` no longer exists in daemon code (§6.5 / §12A architect §8)**; `tracked_files()` (`:545-554`) enumerates via `git ls-files -z` — explicitly **not** a filesystem walk, so "an untracked scratch file can never influence the verdict" (the module's own fence, `:15-18`); `scan_tree()` (`:557-588`) walks that set once; `_TREE_SCAN` / `tree_scan()` cache it for the session (`:591-599`); **no exclusion list** — "the sweep decision is redact-everywhere".

Gates: Gate 1 zero PASSWORD verdicts tree-wide (`:979-997`); Gate 3 pinned-sha256 digest hits (`:1191-1379`); a nine-shape control driven through the **real** `scan_tree` with monkeypatched enumeration (`:1295-1353`); a clean-tree check (`:1355-1362`); a non-vacuity population assertion (>1000 tracked files, `:1364-1379`). `PINNED_NET_SHAPES` (`:164-177`) = plain-assignment, dict-key, url-query-param, bare-kwarg, env-style, env-var-read, scheme-full-dsn, scheme-less-dsn, keyword-elsewhere-dsn-on-other-lines; admission by **shape** at the file layer (`:924`) and the line layer (`:933`).

**The consequence, stated plainly: `.ephemeral/` is invisible to the sweep BY CONSTRUCTION today.** An ignored, untracked directory cannot enter a `git ls-files` enumeration. So the split, as designed, would *silently* remove the ephemeral tree from the credential gate's reach — a regression in coverage that must be closed in the same commission.

### 6.2 The extension — by ENUMERATION, not by a new detector

**The extension seam is enumeration-based** (the ledger's and the digest's conclusion; A3 pins the exact seams). The change is a **second enumeration merged into `scan_tree()`**, with source-tagged entries and separate census counters:

```python
# conceptual shape — the real implementation is the commission's, in the
# implementation phase; this states the CONTRACT, not the code.
tracked = [SourceTagged(rel, "tracked") for rel in tracked_files(repo_root)]
ephemeral = [SourceTagged(rel, "ephemeral") for rel in ephemeral_files(repo_root)]   # (repo_root / ".ephemeral").rglob — the SECOND enumeration, source-tagged
for entry in tracked + ephemeral:
    ... existing per-file classification ...
```

Requirements on the extension (as in the previous edition): separate census counters; the `>1000` non-vacuity assertion stays on the tracked set (`:1364-1379`); the ephemeral set gets its own assertion ("the enumeration ran", not "count > 0", until the router is live); the cache must not go stale on the ephemeral set (tracked set keeps its session cache; ephemeral set scanned fresh on every call); a new control test mirroring the nine-shape monkeypatched-enumeration control (`:1295-1353`) plus a **negative control** (the same nine shapes written to an untracked, non-ephemeral scratch path are **not** counted — the non-vacuity proof that the scope is the enumeration, not "everything on disk").

### 6.3 What the extension catches, and what it honestly does not

| Net | Catches in `.ephemeral/`? |
|---|---|
| The dev-TOKEN net (Gate 1, `:979-997`) | **Yes** — the token literal is keyed on a specific value; the enumeration extension reaches it wherever it lands. |
| The **pinned-digest** net (Gate 3, `:1191-1379`) | **Yes** — any credential whose sha256 is in `PINNED_CREDENTIAL_SHA256` is caught in the ephemeral tree. |
| An **arbitrary live DSN** (any password, any host) | **No** — the main detector keys on the dev token, and the second net keys on pinned digests. Scanning the ephemeral tree for arbitrary live DSNs would be a **new detector**, not an extension. |

**Recommendation: OUT of scope for v1** (consistent with `decisions.md` OQ-10 and A3). The reason is R5's own constraint — "do NOT duplicate it" — and a daemon-side detector would have to re-implement the sweep's classifier (which lives in the pytest module) outside the daemon, which is duplication in a different dress.

### 6.4 A3 — the write-time daemon credential detector: DEFERRED, explicitly — `[EMPEROR-DECISION, NEW]`

**Plain sentence for the Emperor (M3):** the split alone does not stop the incident class. All three real historical exposure files are durable-class under manifest v1, so the router and the guard — which classify PATHS, not VALUES — would have prevented none of them. VALUE protection comes from the credential sweep's **RUNNERS** (the giter pre-merge leg + the pytest pack), which are a REQUIRED deliverable of this lane.

**[EMPEROR-DECISION, NEW]:** whether the A3 write-time credential refusal enters scope. **Recommended: stay deferred** — its precondition (the classifier module move to `daemon/services/credential_literal_scan.py`) IS met by this lane (deliverable 6), so the follow-up is unblocked; but the write-time refusal itself remains a named follow-up, not a v1 deliverable.

**NAMED FOLLOW-UP** (not v1). The precondition is spelled out (A3):

- The classifier lives in a **TEST module** (`tests/unit/test_credential_literal_scan.py`). A runtime consumer would need it **MOVED to a daemon module** — and that move is the follow-up's first task.
- The seam is pinned: `tracked_files()` `:545-548` (add a second enumeration for the untracked `.ephemeral/` tree), `scan_tree()` `:557` ingest, `password_candidates()` `:894` admission.
- v1 = enumeration extension of the v0.32.23 pytest sweep only.

The write-time detector is therefore a **named follow-up with a stated precondition**, not a vague "maybe later".

### 6.5 B4 — the four code writers (per-writer decision)

Four daemon/script writers write INTO the tracked `.agents/` tree and must be re-pointed or explicitly exempted — **ONE re-pointed + THREE exempt**:

| Writer | Location | Decision | Why |
|---|---|---|---|
| **install-audit** | `daemon/services/install_audit.py:53` (`INSTALL_AUDIT_RELATIVE_PATH`); referenced by `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233` | **RE-POINT** to `.ephemeral/` | The install-audit.jsonl has been side-carred five times by lanes — it is exactly the churn class the split exists to remove. The migration script must be re-pointed **together** (it references the install-audit path). Behaviour change: the re-pointed artifacts STOP being served at `/views/planning/…` (accepted — an audit log, not a served artifact). |
| **tool-usage digest** | `daemon/services/tool_usage_digest.py:55/:104` | **EXEMPT (already-ephemeral-by-ignore)** | Digest output is regenerable from the same inputs; it is bulk evidence, not a record of record. ALREADY-EPHEMERAL-BY-IGNORE: its default output is `_install_root()/.agents/shared/planning/tool-usage-metrics-p1/digests/` (`:55` `DIGEST_RELATIVE_DIR`; `:104` resolver; env override `ENSEMBLE_TOOL_USAGE_DIGEST_ROOT`, `:49`) — the exact leaf `.gitignore:96` ignores (`git check-ignore -v` → `.gitignore:96`); `git ls-files` has 0 files under `digests/`; the stage leg reads the generator's committed `allowlists.json`/`tool-weights.json`, NOT the digests. Caveat: the env override can relocate the digest root — the exemption is for the default location. |
| **gen_tool_usage_allowlists** | `scripts/gen_tool_usage_allowlists.py:12` (a **docstring** example; `--out` is **REQUIRED** at `:369`/`:390-392` — `error: --out is required`) | **EXEMPT (durable by necessity)** | The committed snapshot (`.agents/shared/planning/tool-usage-metrics-p1/allowlists.json`) is **read by `stage.sh:506-509`** (`local committed="$src_dir/allowlists.json"`) and shipped as the release payload — it is a durable artifact of record, not bulk evidence. Re-pointing it would break the stage leg. The default `--out` path in the docstring is illustrative only. |
| **checkpoint_metrics** (tool-categories.json) | `daemon/checkpoint_metrics.py:420` | **EXEMPT (durable by necessity)** | Missing ⇒ every category folds into the reserved bucket. `stage.sh` reads it **committed** (`:506`/`:558`). It is a durable artifact of record, not bulk evidence — it stays in `.agents/shared/metrics/`. |

### 6.6 The R5 statement — verbatim, in a callout

> **`.ephemeral/` IS NOT A SECURITY BOUNDARY AGAINST LOCAL READERS — a password written there is still a password on disk. The split protects against GIT exposure and shrinks the diff; the real discipline is that the value is never written to a file at all.**

This statement belongs in the guideline (§1 Purpose & doctrine, template `docs/guidelines/TEMPLATE.md:16-21`, which asks for the ruling verbatim) and in the design's own summary.

### 6.7 Relationship to the other credential surfaces

| System | What it is | Relationship |
|---|---|---|
| `tests/unit/test_credential_literal_scan.py` (v0.32.23) | a **file scanner** over the tracked tree (and, after §6.2, the ephemeral tree) | the gate that catches the **VALUE** — fail-closed, every path |
| `daemon/_redact.py` | a **runtime log-line redactor** | **distinct system** — it redacts what is printed at runtime; it does not scan files. The two must not be merged. |
| The commit-time gates (§3) | catch the **CLASS** (a path that should not be in the tree) | complementary: the gate catches the VALUE (every path); the split reduces the VOLUME |
| The `daemon/tools/bash.py` secret guardrails | env/secret-scoped, at spawn | unchanged by this commission |

R5's two-layer statement, mapped onto the concrete artifacts: **the gate catches the VALUE (fail-closed, every path); the split reduces the VOLUME.** Both layers are needed: the gate alone leaves a 2,591-file diff problem; the split alone leaves the planning-evidence exposure shape uncovered (§1.7).

---

## 7. Migration plan — new writes only (R7), updated for the folded rulings

### 7.1 The step set (R7's order is the spine — the secret window closes FIRST)

| # | Step | Phase label | What lands | Exit criterion |
|---|---|---|---|---|
| 1 | `.gitignore` + gates | Phase A (plan Phase 1) | anchored `/.ephemeral/` rule; **manifest v1** (D-5 — the gate needs the vocabulary); classifier; leak-gate core (`daemon/services/ephemeral_leak_gate.py`); checker + pack (`tests/ephemeral_leak_gate.py`, `tests/packs/ephemeral_split_gate_test.sh`); bash commit-intent guard (`daemon/tools/_git_commit_guard.py`) wired into the bash seam; the **ONE code-writer re-point** (§6.5 — install-audit) + the THREE EXEMPT writers (gen_tool_usage_allowlists; checkpoint_metrics; tool_usage_digest — already ignored, `.gitignore:96`) | L1–L8 green, **including L7** (the gate has gone RED on a seeded violation); the canary proves zero `.ephemeral/` entries in `git status`; the commit-intent guard refuses a seeded `git commit` of a stray file; the `.ephemeral/` deny is added to doc_write/comment_edit/doc_commit_service (A2) |
| 2 | router + manifest + ignore-line activation | Phase B (plan Phase 2) | `daemon/services/ephemeral_router.py`; the two write-site hooks (`:1978`/`:2458`); read-through; listing union; `WALK_ALLOWED_HIDDEN_DIRS` extension; **the bash write-side instrument** (tripwire + reconciler, §2.8); the instruments' receipt write-site relocation (§1.6 — no-op for the report itself, only bulk moves) | a simulated agent session writing `.agents/tester/RESULTS/…` lands under `.ephemeral/` and reads back; the `[ephemeral]` result line and the log line appear; the bash reconciler relocates a bulk file and reports it; the gate is green on the same tree |
| 3 | prompt/doc updates (minimal) | Phase C (plan Phase 3) | the one-line notes at the D9 sites; the guideline `docs/guidelines/guideline-ephemeral-split.md` (a **REQUIRED stage payload** — `stage.sh:336-347`, shipped flat as `guidelines/` at `:650-660`); the **R3' allowlist arms** (all five, §3.5) — arm #3 (prompt-regex extension) **BEFORE** any prompt names `.ephemeral/`; the **sealed-baseline ceremony** (C2) for `agents/giter/workflow.md` | the guideline's ten sections filled in order; the owed-when checklist (`docs/guidelines/README.md:37-57`) satisfied; the allowlist arms green; the baseline regenerated and re-sealed |
| 4 | credential-gate scope extension | Phase D (plan Phase 4) | the second enumeration in `scan_tree()`; source-tagged entries; separate census counters; the nine-shape ephemeral control + the negative control | the ephemeral control passes; the tracked-tree census is unchanged; the negative control proves the scope is the enumeration |
| 5 | janitor class | Phase E (plan Phase 5) | `scripts/maintenance/disk_class_ephemeral.py`; the **registration patch** (§5.4) — (a) the BUDGET_TABLE in-place text edit + (c) the executor-family DECLARATION lands WITH the module in THIS branch (atomic) at Phase 5 — the STAMP/FLOOR RE-PIN (`PIPELINE_SCRIPTS_REV` == `PIPELINE_SCRIPTS_FLOOR_COMMIT`, BOTH = the MERGE commit sha) is the Phase-7 post-merge floor-bump, NOT this row (BL-3 split: declaration-presence census vs stage-time stamp equality are different assertions); (b) the policy-doc row rides the Emperor's budget bump, NOT this lane; the long-lived-roots-only target | the module runs standalone against a fixture; the live-lane protection is proven (a live lane's subtree is never reclaimed); the D4 protect posture is fail-closed |
| 6 | stage-only release (LAST) | Phase G (plan Phase 7) | tag → push → stage; **no promote** | the stage succeeds; the release slot resolved at push time and is **not** `v0.32.26` |

**Two couplings that must not be broken:**

- **The gate and the manifest ship together** (D-5). Without a vocabulary, the gate cannot classify and must refuse every commit.
- **The router and the instruments' receipt relocation ship together** (§1.6). If the router activates while an instrument still writes its verdict to `.agents/tester/RESULTS/…`, that verdict is silently relocated into `.ephemeral/`.

**The bash write-side and the commit-intent guard ship together** (§2.8): the reconciler is the first line of defence (it fixes the write); the commit-intent guard is the last (it refuses the commit if the reconciler missed something). An operator must never be able to disable the commit-intent guard while leaving the reconciler active.

### 7.2 Coexistence — what the world looks like mid-migration

- **Tracked `RESULTS/` files remain readable.** Read-through falls back to the committed copy when no mirror exists (§2.6.1) — historical evidence stays reachable by the same path string.
- **New writes land in `.ephemeral/`.** The agent keeps writing `.agents/tester/RESULTS/…`; the router rehomes it.
- **The three redacted exposure files stay where they are.** `.agents/tester/RESULTS/2026-09-22-job-completed-result-arm-final-head-intent5.md`, `.agents/tester/RESULTS/2026-09-29-supervision-detection-boot-gate.md`, `.agents/shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md` — redacted 2026-12-04, credential rotated 2026-12-05; the value is dead. They are historical records now; not moved, not rewritten, not purged.
- **The repo-root legacy `RESULTS/`** (3 committed files, 2026-06; `.gitignore:68` covers `test-results/*`, which is a different path) stays (OQ-4 — out of scope).
- **The split is NOT live before a promote.** The daemon change lands in the write path of the shipped tools; it only takes effect at a release. The plan must NOT claim the split is live before a promote. The stage-only release is the FINAL phase (A5).

### 7.3 What is explicitly NOT done

- **No history rewrite.** (R7)
- **No credential-history purge.** Separate, pending decision (R7).
- **No broad ignore of `.agents/`.** (R3)
- **No relocation of existing committed ephemeral content.** New writes only.
- **No per-agent or per-write choice prompts.** (R1)
- **No touch of the sibling lane's files, branches, or release slot.** (§5.4)
- **No repo-root legacy `RESULTS/` migration.** (OQ-4 — out of scope, named follow-up)
- **No write-time daemon credential detector.** (A3 — deferred, named follow-up with precondition)
- **No size-based demotion of oversized reports.** (A-1 — named follow-up)

### 7.4 Rollback, per step

| Step | Rollback | Notes |
|---|---|---|
| (1) gates | unregister the pack; remove the bash-seam wiring; the `.gitignore` rule may stay (an ignored directory with no content is inert); the manifest may stay (inert without the router) | the gate is the only layer that *refuses*; removing it returns the tree to today's behaviour |
| (2) router + bash write-side | **`ENSEMBLE_EPHEMERAL_REDIRECT=0`** + daemon restart — the redirect becomes a pass-through (§9). No code revert, no data migration: files already in `.ephemeral/` stay there and remain readable; the read-through and the listing union are harmless with the router off (the mirror is simply a shadow of nothing) | this is why the kill-switch exists |
| (3) prompt/doc updates | revert the one-line notes through the prompt-versioning lane (a DB-versioned, human-session-approved change — the wave-1 rule forbids editing them here); revert the sealed-baseline ceremony | the guideline is a shipped artifact; reverting it means a new stage |
| (4) credential gate | drop the second enumeration | additive; the tracked-tree behaviour is untouched |
| (5) janitor | remove the class registration + the executor-family declaration + re-pin the stamp — **or** keep the class registered with its budget set to 0/unmeasured so it reclaims nothing | reverting a stamp re-pin is cheap; reverting a *missing* declaration is not (the census hard-fails) |
| (6) release | the stage-only release touches **no live state** (`stage.sh:78` — staging never flips `current`); rollback = discard the staged release directory. **No promote is planned** — the Emperor's nonce ceremony is a separate act | a staged release is inert by construction |

### 7.5 The secret window — the ordering's purpose

After step (1), even a **partially** rolled-out router cannot leak new writes: the gate refuses the commit. After step (2), the writes never land under `.agents/` at all. The ordering is therefore not administrative — it is the difference between "the router is being deployed" and "the router is live".

### 7.5A Scope rulings (SE-1 to SE-4 — leader, final)

- **SE-1:** the classifier module move + the `.ephemeral/` enumeration (deliverable 6) + the giter pre-merge leg (via the ONE ceremony) are **IN SCOPE**; the stage.sh CREDENTIAL sweep (+~54 s, new stage failure mode) is **OUT** ⇒ NAMED FOLLOW-UP; the plan must say "zero stage.sh credential change" **CONSISTENTLY**; the ONLY stage.sh change in this lane = the lightweight `.ephemeral`-tracked exit-78 leg. **Cross-lane dependency:** the giter pre-merge leg rides the Phase-3 prompt-versioning ceremony (CG-3). **FALLBACK:** if that ceremony has not landed when this lane merges, the giter runs the pre-merge credential leg MANUALLY under the leader's dispatch (script invocation), and the release brief names the dependency.
- **SE-2 (RULED):** the guard is ACTIVE ONLY in checkouts satisfying BOTH router conditions — (i) the `.agents` anchor's parent IS the repository root (`git rev-parse --show-toplevel`) AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/`; INERT elsewhere (Q-C resolved: a fail-closed refuse in repos without `.agents/` would break every other project's commits). **ONE ACTIVATION SET:** the commit-intent guard, the hard rule #25, the reconciler AND the read-through mirror ALL activate under exactly the router's two conditions — (i) root anchor (the `.agents` anchor's parent IS the repository root, `git rev-parse --show-toplevel`) AND (ii) the checkout's root `.gitignore` carries the exact line `/.ephemeral/`. In a NON-ADOPTING checkout (no ignore line) everything is INERT = true status quo for that project (no router, no guard, no hard rule, no mirror reads) — never a refusal with an unactionable fix line. In an ADOPTING checkout the mirror IS ignored, so the fix lines ('the router maps it'; 'mv into the mirror') are correct wherever the guard fires — the refusal text must state the checkout's adopting status explicitly anyway. WITHIN such checkouts the settled-index check is UNCONDITIONAL on index content. The earlier "daemon-wide" option was REJECTED.
- **SE-3:** v1 = read-through shadow-by-NEWER + `.ephemeral` allowlist sibling-only + listing union + mirror sub-budget; v1.1 = walk-root union (Q-D), Q-I out of scope, marker sidecar.
- **CG-5 (M4 v1.1 follow-up — MUST-ADD):** v1.1: a **confined `.ephemeral` served root** — an `.ephemeral` fallback under the `planning` live_views root, project-scoped, serving only the mirror subtree behind its own passcode lane, never exposing ephemeral content publicly — recovers the 19.22 MiB planning-evidence cost. Deferred in v1 because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral — potentially secret-bearing — content behind the public passcode lane. Owner: ⟨leader/architect⟩.
- **SE-4:** in scope (deliverable 5).

### 7.6 A5 — the giter-brief stage leg (not code)

**The stage leg is a GITER BRIEF, not code.** Keep the stage-only release as the FINAL phase. The brief:

- **Slot resolved AT PUSH TIME** (never `v0.32.26` — the sibling's slot). 🔴 **SLOT HAZARD (confirmed locally @6e27995e): BOTH `v0.32.26` AND `v0.32.27` tags EXIST** — `v0.32.26` is the sibling's release and `v0.32.27` its re-dispatch #1 (our HEAD's tip commit is the sibling's HANDOFF "re-dispatch #1 (v0.32.27)"). **Both are TAKEN. Never assume either** — re-check with `git ls-remote --tags origin` immediately before tagging and take the next free slot.
- **Tag verified absent** immediately before creation (`git ls-remote --tags origin` is the truth — POK `release-02-fetch-tag-clobber-two-locals`).
- **Annotated tag**, explicit refspec, **never `--tags`** (POK `release-01-bump-tag-then-stage-order`).
- **Never force-push.**
- **NO promote.** The daemon change only takes effect at a release; the plan must NOT claim the split is live before a promote. The Emperor's nonce ceremony is a separate act.

The daemon change lands in the write path of the shipped tools; it only takes effect at a release. The stage leg is the last phase; it stages, it does not promote.

### 7.7 C2 — the sealed-baseline ceremony (giter prompt edit)

Editing `agents/giter/workflow.md` (the Close Gate G2 line at `:102` that tells the giter to commit `.agents/tester/RESULTS/*` evidence) touches a **SEALED, BASELINED prompt artifact** (`agents/.prompt-artifacts.sha256` + `SEALED_SHA_BASELINES` in `tests/test_chart_image_delivery_e2e.py:1425`).

**The ceremony (house baseline regeneration + seal re-pin):**

- **Generator invocation (verified):** `python3 scripts/protection/generate_prompt_artifact_baseline.py` (regenerate, writes `agents/.prompt-artifacts.sha256`); verify with `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree <dir>` (exit 0 = clean/absent, 1 = drift).
- **Seal location:** `SEALED_SHA_BASELINES` dict in `tests/test_chart_image_delivery_e2e.py:1425` — content-sha256 (not commit sha) of each sealed file. The giter workflow file's row must be re-pinned to the new content sha256.
- **The house rule:** the manifest row and the seal row move TOGETHER, or the 0-stale gate is a HARD RED (per the CHANGELOG note at 2026-11-05).
- **Owning phase:** Phase C (prompt/doc updates), as a sub-step of the one-line notes. The prompt amendment is a **prompt-versioning change** (DB-versioned, HUMAN-SESSION-ONLY approval lane) — wave 1 forbids prompt edits, so the amendment is a **separate, later prompt version**, not a code commit. The gate script ships in this commission; the prompt amendment ships in the prompt-versioning lane.

**RESOLVED (leader L7): ONE sealed-prompt amendment ceremony** covers BOTH the G2-line rewrite (`agents/giter/workflow.md:102`) and the pre-merge credential obligation (pointing at the runnable pack script `test/packs/credential_literal_scan_test.sh`) — ONE baseline regeneration (`python3 scripts/protection/generate_prompt_artifact_baseline.py`) + ONE seal re-pin (`SEALED_SHA_BASELINES` in `tests/test_chart_image_delivery_e2e.py:1425`), not two. The mechanism is verified; only edit-time values remain, which are not a planning pending. Do not edit the prompt artifact without the ceremony.

---

## 8. Measurement (R8') — the corrected numbers and the receipt set

### 8.1 The corrected measurement basis

Use the **TIP numbers** (`5a4fc688b`, 2026-12-05) as BEFORE. Present the brief's numbers (`bf4bfde6e`, 2026-11-14) as the older reading **WITH BOTH TIMESTAMPS**. The gap is a finding — do not average it.

| Metric | Brief (at `bf4bfde6e`, 2026-11-14) | Tip (at `5a4fc688b`, 2026-12-05) |
|---|---|---|
| Whole tree | 15,921 files / 318.54 MiB | **18,110 files / 370.24 MiB** |
| `.agents/` | 5,756 files / 143.60 MiB (45% of tracked) | **7,274 files / 179.60 MiB (48.5% of tracked)** |
| Growth between | — | 2,224 commits added 1,518 files / ≈36.0 MiB under `.agents/`, **ZERO deletions** (≈72 files / ≈1.7 MiB per day) |
| Ephemeral-candidate | ≈3,900 files / ≈115 MiB (≈36% of tracked tree) | **≈3,775 files / ≈113 MiB = 52% of `.agents/` files and 63% of its bytes** |

**Non-reproducible rows:** the brief's `evidence/ 1,329 / 57.36 MiB` row does not reproduce under three counting rules (substring 1,145→1,183; exact dir segment 661→664; dir-segment-contains 1,105→1,131). The brief's `.log 698 / 22.74` counting rule is unknown. **Report the gap; keep the numbers labelled as the brief's.**

### 8.2 BEFORE — the verification commands

Use the **SHA**, not `HEAD` (HEAD moves):

```bash
# total tracked tree at 5a4fc688b
git -C /home/nea/ensemble-src ls-tree -r -l 5a4fc688b54dd9adebd01a70de97093083e27fbe \
  | awk '{s+=$4; n++} END {printf "%d files  %d bytes  (%.2f MiB)\n", n, s, s/1048576}'

# the .agents/ share of it
git -C /home/nea/ensemble-src ls-tree -r -l 5a4fc688b54dd9adebd01a70de97093083e27fbe -- .agents/ \
  | awk '{s+=$4; n++} END {printf "%d files  %d bytes  (%.2f MiB)\n", n, s, s/1048576}'

# per-agent-dir breakdown
git -C /home/nea/ensemble-src ls-tree -r -l 5a4fc688b54dd9adebd01a70de97093083e27fbe -- .agents/ \
  | awk '{split($5, a, "/"); s[a[2]]+=$4; n[a[2]]++} END {for (k in s) printf "%-16s %6d files  %10.2f MiB\n", k, n[k], s[k]/1048576}' \
  | sort -k3 -n -r
```

### 8.3 AFTER — the tracked tree is unchanged BY CONSTRUCTION

There is **no rewrite**, so there is no "after tree" to compare: the `.agents/` files stay exactly where they are. The proof is **behavioural**, and it is a set of receipts:

```bash
# R1 — the redirect fires (the tool result carries this line):
#   [ephemeral] .agents/tester/RESULTS/<name>.md → .ephemeral/tester/RESULTS/<name>.md
#   (class=tester-results, manifest=1.0.0)
ls -l .ephemeral/tester/RESULTS/<name>.md          # the bytes are there
cat .agents/tester/RESULTS/<name>.md                # read-through returns the SAME bytes (shadow)

# R3(a) — nothing under .ephemeral/ is tracked:
git ls-files -- .ephemeral                           # MUST be empty

# R3(b) — nothing under .ephemeral/ shows up as a change:
git status --porcelain | grep '\.ephemeral/'         # MUST be empty

# R3(c) — the rule that keeps it that way, named:
git check-ignore -v .ephemeral/<probe>               # MUST name the anchored rule /.ephemeral/

# R3(d) — the commit diff excludes result files:
git show --stat <commit-sha> | grep -c '\.agents/.*RESULTS/'   # MUST be 0 for a results-only commit

# R3(e) — the stray-write gate fires (the seeded violation is refused):
#   FAIL: ephemeral-shaped file under the committed tree.
#     path: .agents/tester/RESULTS/<name>.md ...
```

**The diff-shrink receipt:** for a commit that would have carried result documents, `git show --stat <sha>` shows those files **absent**, and the tracked tree's growth rate for result-shaped files drops to zero for new writes.

### 8.4 Steady-state projection — labelled ESTIMATE

> **ESTIMATE (ceiling, not a promise):** at the measured baseline, ≈3,775 files / ≈113 MiB — **52% of `.agents/` files and 63% of its bytes** — fall inside the candidate-ephemeral shapes. If every candidate shape is reclassified ephemeral and no durable class is added, new writes to those shapes stop entering the tracked tree, so the tracked tree's *growth* in those shapes goes to zero.

Three qualifications that must travel with the number:

1. **It is a CEILING.** It assumes maximal reclassification. Any shape left durable (planning evidence — §4.5) reduces it.
2. **It is an ESTIMATE of the flow, not of the stock.** The existing `.agents/` files **do not shrink** — no rewrite. The split changes the *future*, and the tree's byte total only falls as the tracked tree is otherwise churned.
3. **The percentages are ceilings, never ratios.** The sibling's own house rule: "The percentage is a CEILING; the ACTION selects on BYTES" (`disk_class_budget.py:20-22`, `:42`; `disk_reclaim_eligibility.py:79-82`). This document's 48.5% and 52% are ceilings in that sense.
4. **Where two honest counts disagree, the gap is the finding.** The shape table's classes overlap, so the shape totals do not sum to the agent totals; that gap is reported, not reconciled away.

### 8.6 (revised) — No single AFTER number

There is **NO single AFTER number** for the tracked tree: the after is behavioural receipts (§8.6) + a tracked tree unchanged by construction (no rewrite). The diff shrinks only for NEW writes and only after a promote (architect §8). The ≈7,274 already-committed `.agents/` files stay (R7). "The diff is smaller" is a claim about future flow, not a one-time reduction.

### 8.5 The receipt set the implementation phase must produce

| Receipt | Command | Pass condition |
|---|---|---|
| redirect fires | tool result line | `[ephemeral] … → …` present |
| redirect lands | `ls .ephemeral/…` | the file exists under the mirror |
| read-through | `read_file` on the original path | returns the mirror's bytes and marks the shadow |
| nothing tracked | `git ls-files -- .ephemeral` | empty |
| nothing pending | `git status --porcelain \| grep '\.ephemeral/'` | empty |
| rule named | `git check-ignore -v` | names `/.ephemeral/` |
| diff excludes results | `git show --stat` | zero result-shaped paths |
| gate refuses | seeded violation | RED with the actionable message |
| gate non-vacuous | the same seed, removed | GREEN again (L7) |
| credential sweep sees ephemeral | the ephemeral control | the nine shapes are detected under `.ephemeral/`; the negative control stays uncounted |
| janitor protects a live lane | fixture | the live lane's subtree is untouched |
| bash reconciler fires | tool result line | `[ephemeral-reconciled] … → …` present |
| commit guard refuses | seeded `git commit` | RED naming path + class + destination |

---

## 9. Config & kill-switch — the redirect AND the bash write-side

### 9.1 The decision

**The router HAS one kill-switch:**

```
ENSEMBLE_EPHEMERAL_REDIRECT      # absent or "1" => ON (default); "0" => OFF
```

- **Default: ON.** The split is the desired end state; the feature is not opt-in.
- **Read from the daemon's environment** — process-level, so a change requires a daemon **restart**. (Contrast: the **manifest** does not need a restart — its cache is invalidated by `(mtime, size)`, §2.7.)
- **No other configuration.** No manifest-path override; no per-agent opt-out; no per-class override at runtime; no separate switch for the read side.

### 9.2 The kill-switch semantics — STRUCK and REPLACED (architect §5: the report-only clause is a DEFECT)

~~`ENSEMBLE_EPHEMERAL_REDIRECT=0` downgrades the stray-write gate to report-only.~~ **STRUCK.** Implementing that prose would let an env var silently disarm the security layer, contradicting this design's own §9.3 ("always on"). **Adopted semantics (architect §5, verbatim):**

| Value | Router | Tripwire | Reconciler | Gate | Loudness |
|---|---|---|---|---|---|
| absent / `"1"` | ON | ON | ON | **ENFORCING** (activation = the router's two conditions, §2.2 (i)+(ii); in a NON-ADOPTING checkout it is INERT — no refusal, no fix line; in an ADOPTING checkout the refusal text states the checkout's adopting status explicitly); fix line = "the router maps it" | one INFO status line at startup |
| `"0"` | OFF | ON (trigger only) | OFF | **STILL ENFORCING** (same refusal set; same activation predicate — the router's two conditions §2.2 (i)+(ii): NON-ADOPTING ⇒ INERT, no refusal, no fix line; ADOPTING ⇒ the refusal text states the checkout's adopting status explicitly); fix line = manual `mkdir -p .ephemeral/<rest> && mv …` | **ERROR at startup** (`redirect=off, operator acknowledgement, gate=enforcing`); health field `ephemeral_redirect:"off"` on the status surface (`daemon/api.py:7175`); per violation = refusal + journal row + WARNING |
| garbage (`yes`, `off`, `false`, `" 0"`, `"00"`) | treated as **ON** | ON | ON | ENFORCING | ERROR at startup naming the literal; never silently parsed |

- **Fail-safe default = ON** (absent ⇒ ON). Read **once at daemon start from the daemon PROCESS environment**; the bash tool-call `env` overlay is NOT a channel (the `ENSEMBLE_FENCED_TEST_CONTEXT` ambient-only precedent, `bash.py:1379-1387`) — an agent cannot flip it.
- **Kill-switch parsing (Q1, RULED NO-STRIP):** exactly `"0"` ⇒ router/reconciler OFF (gate still ENFORCING + ERROR); **EVERY OTHER value — including `""`, `" 0"`, `0.0`, `false`, `off` — ⇒ ON + ERROR** (loud). The match is an **exact match on the RAW value; the daemon reads the flag ONCE at boot from the PROCESS environment** (the bash tool-call env overlay is not a channel, `bash.py:1379-1387`). The tripwire emits at `0` (trigger-only, no reconcile); the gate stays ENFORCING for every value.
- **Stricter when off?** Not wider in refusal set — the same paths are refused — but **louder** (ERROR vs INFO) with the fix line switching to manual. "The tree becomes uncommittable" holds only if the refusal is unactionable; it names the mirror, so the agent relocates and commits.
- **Break-glass (leader L2):** **"The gate has no runtime break-glass. The ONLY lawful reclassification is an explicit, reviewed manifest override at project level — never a runtime toggle."** If a break-glass is ever insisted on: a DB-backed operator-settings surface with an operator role — never an env var. The true escape hatch is disk-first: fix the manifest in the worktree, commit the fix.
- Guideline trigger: "kill-switch whose absence means ON" (`docs/guidelines/README.md:41-43`) — the guideline must state these three rows verbatim.

**What the flag is NOT:** a per-commit bypass, and not available to a lane by default (§3.6).

### 9.3 The bash write-side coupling — the commit guard STAYS ON

**The redirect kill-switch must also be able to turn the router OFF while the commit guard STAYS ON.** An operator must never be able to disable the leak gate and leave the tree unguarded.

The two are therefore **not** a single coupled switch:

| Switch | Controls | Can be disabled independently? |
|---|---|---|
| `ENSEMBLE_EPHEMERAL_REDIRECT` | the redirect (FS + bash write-side tripwire/reconciler) | **yes** — but the commit-intent guard stays enforcing |
| (no switch) | the commit-intent guard | **no** — it is always on; it is the last line of defence |

**Reason:** the commit-intent guard is the leak gate. If an operator could disable both the redirect and the guard, the tree would be unguarded — the exact state the commission exists to prevent. The redirect can be turned off (for debugging, for a misbehaving manifest, for a lane that needs today's behaviour) **without** turning off the guard. The guard's only failure mode is a manifest that cannot be loaded — in which case it refuses (fail-closed) rather than silently allowing.

**The guideline trigger — "kill-switch whose absence means ON"** (`docs/guidelines/README.md:41-43`): the feature is ON by default; absence of the environment variable means ON. To turn it off: set `ENSEMBLE_EPHEMERAL_REDIRECT=0` in the daemon's environment and restart the daemon; the redirect + the reconciler go off, the commit-intent guard stays on. To change the vocabulary: amend `.agents/shared/ephemeral-manifest.yaml` with a version bump and a review block — **no restart needed** (§2.7). A manifest error is a one-line revert, not a deployment.

### 9.4 Why not "none — removal is a revert"

The alternative shape — no kill-switch, where removal is a revert — was considered and rejected on one specific ground: the redirect changes **where files land on disk**, and it does so inside a tool that other tooling reads. A bad manifest class (or a bad glob) relocates an agent's durable output to a tree that git ignores. The remedy for "the agent's files vanished" must be a **switch**, not a code revert, because the code revert does not move the already-relocated files back. The kill-switch stops the redirect; read-through keeps the existing mirror contents visible, so nothing is lost while the manifest is fixed.

---

## 10. Test pointers

**M5 — Kill-switch test name (reviewer must-add):** `test_no_value_yields_report_only` reads as the struck defect (name appears in test-strategy.md at :230, :422, :436; plan-overview.md:21 names no test). **Rename at all three sites** to `test_no_value_of_switch_yields_report_only_gate`, with the docstring "for every value the gate is ENFORCING" — so the test name cannot be misread as asserting the struck behaviour.

**Both regexes widened (reviewer must-add):** the **test at `:609`** exercises `CROSS_AGENT_PATH_RE` (`:239`); widen BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`) to add an operational-path exclusion, BEFORE any prompt edit. This joins the regex-first sequencing (arm #3's ordering constraint): the regex MUST be extended before any prompt names `.ephemeral/`.

**F-21(b) sha pin (reviewer must-add):** the sha pin goes RED at stage after the Phase-7 merge — pin CONSTRUCTS, not shas.


The test strategy is written by a sibling worker in `test-strategy.md` (same directory); this design supplies the seams and the acceptance spine it must cover: **unit** tests for the router (classification against the two-layer manifest, most-specific-wins precedence, project-over-daemon precedence, the unmatched→durable default, the normalization/`..`/symlink escapes, the per-root manifest cache and its mtime invalidation, the fail-loud manifest conditions); **tool-level** tests at the two write sites (`write_file` `:1978` and `edit_file` `:2458`) proving the redirect fires, the `[ephemeral]` result line is emitted, the lock is taken on the **mirrored** path, the atomic writer's temp file lands in the ignored tree, and the edit-of-a-committed-ephemeral case is copy-on-write with the committed original left byte-identical; **read-side** tests for read-through, the listing union and the `+` shadow marker, the `WALK_ALLOWED_HIDDEN_DIRS` extension, and the fact that a direct `.ephemeral/…` read is unchanged; **bash-seam** tests for the tripwire (execution positions, wrapper peeling, fail-closed on unresolvable operands — and explicitly: no raw-substring matcher) and the reconciler (relocation reported in the tool result, atomic, no race with concurrent `write_file`); **pack-level** legs for the gitignore proof gate (L1–L8) with the repo's MUTATION-PROVEN idiom — the gate must have gone **RED** on a seeded violation before it is trusted; a **stage-time** leg for the exit-78 refusal; a **credential-sweep** control that mirrors the nine-shape enumeration control plus the negative control (untracked non-ephemeral paths stay uncounted); **allowlist-arm** tests (all five arms, with the prompt-regex ordering constraint as a binding test); and a **janitor** test proving a live lane's `.ephemeral/<agent>/` subtree is never reclaimed and that the D4 protect posture is fail-closed. The acceptance criterion the lane must carry verbatim is the leader's — **"net-new reds = 0"** — which is *not* a phrase in the repo today (`agents/tester/skills-template/test-pack-execution.md` gives the house mechanics: one pack per worker, dual-layer 5-minute timeout, `RESULT: PASS/FAIL/TIMEOUT`).

---

## 11. Open design questions

### 11.1 The ledger's open questions (owned elsewhere — see `decisions.md` §4)

**Open-question rulings (leader, final — apply ALL):** the byte budget `[EMPEROR-DECISION]` ships MEASURE-ONLY; the Emperor is asked ONCE the janitor can measure (OI-11: with no census reader, `census_read_is_complete` False ⇒ whole pass exit-3 NO-OP ⇒ nothing measured ⇒ the acceptance criterion is unmeetable — **SUPERSEDED by the B3 fold: the shipped shape MEASURES with ownership UNKNOWN (never a no-op) and exits 3 ONLY on `--apply` (§5.3 leg 1); the no-census-reader no-op shape is retired**) — so the question is deferred to a measurable point, and the `[EMPEROR-DECISION, NEW]` item (A3 write-time refusal) joins it. S1: verify the registration verdict by READ in a fixture before Phase 5 (`disk_reclaim_eligibility.py:1694-1697`); the override is inert under measure-only. S2: accept liveness reuse (unmarked ⇒ never reclaimed). S3: oldest-first ACCEPT; document that `select_by_bytes` skips non-fitting entries (`:1586-1591`, `:1609`). S4: append to `disk-events.json` — accept. S5: measure proceeds with ownership UNKNOWN; exit 3 only for apply. S6: exit 3 — accept. S7: in-place edit, budget 0, land with the module (M2). Q-A: extract `_scan_segments` into a SHARED MODULE (behavior-preserving) before Phase 1. Q-B: combine the executor-family sets, re-pin ONCE. Q-C: inert in no-`.agents` checkouts. Q-D: v1.1. Q-I: out of scope. Release slot: resolved at push time, ≥ v0.32.28, never planned against a number.

| # | Question | Interim posture in this design | Marker |
|---|---|---|---|
| OQ-1 | The full inventory of agent dirs, path classes, counts, sizes | **RESOLVED** — the wanderer's report has landed and is persisted verbatim in `inventory.md` (400 lines); manifest v1 ships with the reconciled class list (§1.7) | **RESOLVED** |
| OQ-2 | The sibling's D4 protect-class vocabulary + merge order | **RESOLVED** — the architect extracted the D4 vocabulary at origin/latest (§5.3) and the merge order is DECIDED (sibling first, we are second, §5.4); the seven per-subtree questions are S1–S7 | `[PENDING-SIBLING-CONFIRM]` S1–S7 |
| OQ-3 | `.agents/shared/planning/<feature>/evidence/` — durable or ephemeral? | **RESOLVED — durable in v1 (M4)** — the whole `shared/planning/**` subtree is DURABLE (inventory S4's named planning-evidence subdirs included — 749 files / 19.22 MiB); 6 gray shapes ship as durable with `pending: true` (first-manifest-review-candidates table, §1.7); unmatched → DURABLE fail-safe | *(no marker — ships durable, `pending: true`)* [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root] |
| OQ-4 | Repo-root legacy `RESULTS/` (3 committed files) | leave them; no history rewrite; the gate does not cover them (separate cleanup) — **OUT OF SCOPE** (A4) | — |
| OQ-5 | `doc_write` / `comment_edit` / knowledge / view coverage | `doc_write` + `comment_edit` + `doc_commit_service` **IN SCOPE** for the `.ephemeral/` deny (A2); knowledge + view stay out of scope for v1 | — |
| OQ-6 | Default retention budgets for `.ephemeral/<agent>/` | **RESOLVED-PARTIALLY** — equal-share derived from the class `byte_budget` at runtime (architect §3.2); the byte value itself is the Emperor's `[EMPEROR-DECISION]` | `[EMPEROR-DECISION]` |
| OQ-7 | `.ephemeral/` per-worktree vs per-project | per-checkout (§2.2) | — |
| OQ-8 | Daemon-side write-time credential detector | **DEFERRED** (A3) — named follow-up with precondition (move classifier to a daemon module) | — |
| OQ-9 | When the giter Close Gate prompt is amended | the gate **script** ships in this commission; the prompt amendment is a separate prompt-version (wave 1 forbids prompt edits) + the sealed-baseline ceremony (§7.7) | — |
| OQ-10 | Credential sweep: new detector vs extension | extension only (merged enumeration) | — |

### 11.2 The questions THIS design raises (for the architect / leader)

| # | Question | Why it is open | What this design assumes meanwhile | Who answers |
|---|---|---|---|---|
| **Q-A** | The bash commit-intent guard needs the **execution-position scanner**, which lives in `daemon/tools/_systemctl_guard.py` as a private (`_scan_segments`, `_scan`, `_read_dollar`, `_read_backtick`; `__all__` at `:180-196` exports only the predicates). Extract-and-share, or a new scanner, or a narrower matcher? | it touches a file the bash seam owns; a raw-substring matcher repeats the 2026-11-18 under/over-block defect | the guard reuses the existing scanner semantics; the extraction shape is a code-phase decision | architect + the bash-seam owner |
| **Q-B** | The bash write-side **residual risk** if the reconciler is rejected: the leak gate + prompt line are the remaining defences, but the prompt line is a policy agents obey, not a mechanism, and the leak gate runs at commit time, not write time. An agent's bash write lands under `.agents/` and is committed before the gate fires (e.g. an agent that commits in the same bash command). | the reconciler is best-effort by design; its rejection leaves a write-time gap | the reconciler ships; the residual is named in the guideline | architect (cost/safety judgment) |
| **Q-C** | The executor-family merge conflict (§5.4): both commissions add members to the **same** `executor_family_paths()` heredoc, and both must re-pin the stamp | RESOLVED — the sibling merged FIRST (v0.32.26 + HANDOFF); we are second; our lane lands (a) the BUDGET_TABLE in-place edit + (c) the executor-family declaration + the stamp re-pin WITH the module in-branch (atomic) | combine both sets in the heredoc, re-pin ONCE | leader (merge order — DECIDED) |
| **Q-D** | The manifest is discovered from the **anchor** (§2.7). What happens for a path with no `.agents` anchor — a checkout that has no `.agents/` tree at all? | such a checkout has no manifest ⇒ no classes ⇒ the redirect is a no-op and the gate refuses | the redirect is a no-op; the gate refuses any commit that carries `.agents/` paths it cannot classify | architect |
| **Q-E** | Should a **walk root** under `.agents/` also enumerate the mirror (so `grep_files` finds a file the agent just wrote), or is the one-line `WALK_ALLOWED_HIDDEN_DIRS` extension enough? | the union changes `_bounded_walk` (`:1110`) — a deeper change than the allowlist | v1 ships the allowlist extension; the walk-root union is a follow-up unless ruled in | architect |
| **Q-F** | ~~The **durable receipts path name**: `.agents/<agent>/receipts/**`.~~ **RESOLVED under A6 (2026-12-05): NO NEW PATH CLASS.** The durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB — gate verdicts). The manifest splits RESULTS/ BY SHAPE: direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` → ephemeral. A path router CANNOT split a file; the prompt rule (bulk output → the run dir; the report links to it) covers the "a verdict can embed bulk" case. Size-based demotion of oversized reports is a NAMED FOLLOW-UP, not v1. | SUPERSEDED — resolved under A6; the `.agents/<agent>/receipts/**` pattern is retired | leader (+ architect) |
| **Q-G** | Should the repo adopt a **git hook** (`core.hooksPath` + `.githooks/`) as belt-and-braces for the bash-bypass gap, alongside the daemon-side commit-intent guard? | it would close the gap where an agent commits through a path the daemon does not observe — but it creates a **new repo infrastructure class** that does not exist today, with its own bootstrap obligation | not adopted in v1; the daemon-side guard + the stage-time leg are the answer | leader (a new infra class needs a ruling) |
| **Q-H** | The **planning-evidence** class (§4.5) — durable or ephemeral? It is the one class where the split's benefit and the citation value pull in opposite directions | it changes both the manifest and the steady-state estimate | **CLOSED — durable in v1 (M4; interim only in the sense that v1.1 may add a confined `.ephemeral` served root)** — the planning-evidence class is DURABLE: the whole `shared/planning/**` subtree is served by the `planning` live_views root, and no `.ephemeral` fallback root exists in v1. [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root] | leader, on the wanderer's shape report |
| **Q-I** | The **reconciler cost**: a full `.agents/` subtree scan after every bash command that touches the filesystem is potentially expensive. What trigger set warrants a reconcile, and is the reconcile gated on a cheap pre-check (mtime/size delta of the `.agents/` tree)? | the architect must judge the cost/safety tradeoff | reconcile on command shapes that can write under `.agents/`; gate on a cheap delta check | architect |
| **Q-J** | The **edit-of-committed copy-on-write** (§2.3.2): should the mirror be **seeded** from the committed original's bytes before the edit is applied, or should the edit be refused when the mirror is absent? | seeding changes the edit engine's read/CAS bookkeeping semantics; refusing breaks a legitimate workflow | seed atomically, then edit the mirror; the committed original stays byte-identical | architect |
| **Q-K** | The **tool-scope interaction**: the scoped `grep_files`/`glob_files` tools anchor to `project.main_directory`, which is the **stale** main checkout (POK `skill-scope-01-anchor-is-stale-tree`). A file written in a worktree is not found by a project-scoped grep — the mirror makes this more visible | a pre-existing tool-scope hazard that the mirror makes more visible | out of scope for this commission; recorded so the architect sees the interaction | architect |

### 11.3 Source-of-truth pointers

- Emperor requirement: verbatim in the commission brief; restated in `decisions.md` §0.
- R1–R8 leader rulings: the commission brief; adjudicated in `decisions.md` §1; superseding rulings (R1'–R8', A1–A6, B1–B6, C1–C2) folded in this revision.
- Research digest D1–D10: the commission brief; citations here are file:line at HEAD `5a4fc688b`.
- Sibling interface: branch `sonic/disk-auto-mgmt` @ `d50e47a2` (read-only object reads; newest local successor `c6b45f6f`).
- Guideline template: `docs/guidelines/TEMPLATE.md` (90 lines); owed-when checklist `docs/guidelines/README.md:37-57`.
- Plan contract: blueprint `plan-contract-conventions`; `agents/planner/skills-template/plan-creation.md` v1.2.0.
- POK: `integration-01-one-spec-one-truth`; `plan-body-ledger-agreement`; `release-01-bump-tag-then-stage-order`; `release-02-fetch-tag-clobber-two-locals`; `executor-family-03`; `skill-scope-01-anchor-is-stale-tree`.
- The ledger: `decisions.md` (this design consumes it; divergences are D-1…D-7 above).
- The wanderer's inventory: `inventory.md` (persisted, verbatim report + reconciled class list).

---

## Handoff status — architect verdict folded; what REMAINS

The architect's 8 rulings are folded (§13). The remaining open items, exactly:

### `[EMPEROR-DECISION]` ×1 at this fold (now ×2 — the A3 write-time-refusal item was added at review cycle 1; see the closing census and plan-overview.md:330-331)

**L3 — the `ephemeral-dir` byte budget.** Question for the Emperor, verbatim: **"What byte budget (bytes) authorizes reclamation for the `.ephemeral/` class `ephemeral-dir` — per class, with per-`<agent>/`-subtree equal share derived at runtime?"** Until he rules: `byte_budget` stays `0` and the policy version stays `1.3.0`; the janitor ships **MEASURE-ONLY** (`--apply` refuses with rc=2 while `byte_budget == 0`). When the ruling lands, the four-file policy bump is mandatory and must move together (doc frontmatter; `agents/ari/skill-set.yaml` `version`; `EXPECTED_POLICY_VERSION`; the guard's pinned budgets dict) — bumping the doc alone silently disables the drift tripwire.

### `[PENDING-SIBLING-CONFIRM]` ×7 (architect §2.3, each with its stated assumption)

| # | Question (one line) | Our unconfirmed assumption |
|---|---|---|
| S1 | Our `.ephemeral/<agent>/` roots live INSIDE registered checkouts ⇒ `REGISTERED_DESCENDANT` blocks every candidate. Accept the narrow LOCAL override of ONLY the registration blocker under six recorded conditions — or a class-scoped 'registered managed root' concept inside `resolve_registration`? | Local override (§5.3 leg 5); never for a registered non-canonical worktree. |
| S2 | We do not run `evaluate_liveness()` on a residue unit (structurally UNKNOWN); we protect with ownership + the OWNER's live-ness + a creator-PID marker. Accept that scope? | Accepted scope; an unmarked unit is never reclaimed. |
| S3 | `select_by_bytes()` orders largest-first; our removal order is oldest-first over the set it returns. Accept, or must the order live inside `select_by_bytes()`? | Oldest-first over the returned set. |
| S4 | Which file/transport does our janitor append its `run-residue` event to, and is append-only correct? | Append to `$XDG_STATE_HOME/ensemble/disk-events.json` in the `DiskEvent.as_dict()` shape. |
| S5 | How does a `scripts/maintenance/` module obtain the `wt.active.*` / `wt.claim.*` census rows? No reader exists yet. | **No reader ⇒ the ownership leg cannot be evaluated ⇒ the class reclaims NOTHING (fail-closed).** Blocks removal-enablement, not measure-only. |
| S6 | Our exit code 3 = census-incomplete; `retire_stage_trees.sh` uses 2/4/5. Is 3 acceptable? | Use 3; reserved for census-incomplete. |
| S7 | The registration is an EDIT of your reserved `ephemeral-dir` row, not an inserted second key. Accept an in-place edit with `byte_budget` left at `0` until the Emperor's class ruling? | In-place edit; `byte_budget` untouched until ruled. |

### `[PENDING-REBASE]` — **CLEARED** (re-anchored @6e27995e)

Every sibling file:line the architect verified at `origin/latest 772d1e8cb` was re-anchored against **OUR HEAD `6e27995e`** — the giter's fast-forward landed (66 commits past `5a4fc688b`; contains `772d1e8cb`; tip = the sibling's HANDOFF "re-dispatch #1 (v0.32.27)"), so `scripts/maintenance/disk_class_budget.py` is now **PRESENT** in our tree and every sibling anchor was re-verified by read and re-pointed with an `@6e27995e` suffix. **The marker is CLEARED** — the canonical anchor map is decisions.md **§2K**; this document's **§14** carries the compact map. (The architect's §3.7 step 1 — merge `origin/latest` — is DONE: the fast-forward receipt landed.) The anchor set (POST-fast-forward numbers, verified against our HEAD `6e27995e`; the compact map is §14.1 — the PRE-fast-forward set listed here before this correction was stale): `disk_class_budget.py` (`BudgetEntry :222` with the ninth field `executability :233`; `BudgetStatus :213-218`; `BUDGET_TABLE :285` closing `:424`; the reserved `ephemeral-dir` row `:386-399` with `executability=NOT_EXECUTABLE :394`; `EXPECTED_POLICY_VERSION :123`; `DEFAULT_POLICY_PATH :126`; `NO_OWNERSHIP_CLASSES :164`; `resolve_ownership :167`; `LANE_OWNED_CLASSES :428`; `CLASS_KEYS :431`; `BUDGET_TABLE_BY_KEY :433`; `entry_for() :437`; `evaluate_class() :482`; `select_for_action() :519`); `disk_reclaim_eligibility.py` (`decide_reclaim_eligibility :1653`; `protected: bool :1662`; blockers `:1694-1697`/`:1699-1700`/`:1730-1733`; `evaluate_liveness :1122`; `evaluate_lane_ownership :1230`; `lane_ownerships_from_kv_rows :1394`; `census_read_is_complete :1383`; `compute_ceiling_budget :1552`; `select_by_bytes :1586` largest-first `:1609`; `max_descendant_mtime :2040` clobber note `:2043`; `resolve_registration :866`; `evaluate_unpushed_commits :1436`; vocabulary REGISTRATION/LIVENESS/OWNERSHIP/NOT_APPLICABLE `:248-264`/`:266-268`/`:292-295`/`:325`; UNPUSHED/verdicts/`DEFAULT_STALE_AFTER_S` `:350-352`/`:384-386`/`:392`); `disk_velocity.py` (SAME as the architect's read: `KNOWN_EVENT_KINDS :210-215`; `VELOCITY_EVENT_DEFAULTS :223`; `evaluate_velocity :797`; `DiskEvent.as_dict :542-564`; `parse_event :567`); `disk_inflight_detector.py` (SAME: `ENGAGED_INSTANCE_STATES :535`; `DEFAULT_IDLE_GRACE_S :589`; `RECENT_LANE_WINDOW_HOURS :612`); `tests/unit/test_disk_class_budget.py` (`test_drift_tripwire :372-429`, skip predicate `:354-361`; NEW `test_drift_tripwire_executability :430`; revision guard `test_resource_threshold_response_revision.py` pins `:48`/`:65`/`:280`/`:297`); `tests/unit/test_disk_executor_family_declaration.py` (`NEW_MEMBERS :33`; `NON_EXEC_NEW :41`); `daemon/tools/upgrade_journal.py` (`EXECUTOR_FAMILY_PATHS :5276` — SAME); `retire_stage_trees.sh` (`--ceremony-closed` legacy no-op `:72-74`/`:113`; held check `:343-364`/`:401-402`/`:431-437`; removal `:581-582`); `scripts/pytest_scratch.py` (`DEFAULT_KEEP :75`; marker precedent `:99-130`); policy doc `agents/ari/skills-template/resource-threshold-response.md` (PROTECTED PATHS `:100`; Guard `:157`; exceptions `:161`; the class substring `:201`; frontmatter `:2`; OUR class = **Class 8 — the `.ephemeral/` class name — not-executable** `:198-203`, table row `:311`; the leak-detection reserved row `:312`). Our own-tree anchors were re-verified at our HEAD `6e27995e` and stay unmarked (moved per §14.2: `proc_tools.py` `_systemctl_guard` import `:2623`; `stage.sh` `stage_scripts_pin_advance` call `:1096` with the `executor_family.sh` def moving `:653`→`:659`; giter `workflow.md` landing-order sentence `:97`, landing Steps 6-7 `:191-192` SAME, Step 8 `:193`; unchanged: filesystem.py, bash.py, service_tools.py, doc_commit_service.py, _systemctl_guard.py, .gitignore, PACKS.md).

### RESOLVED (no marker remains)

| Former marker | Resolution |
|---|---|
| `[PENDING-ARCHITECTURE-VERDICT]` | **RULED (architect §1)** — A-extended + D + C-reduced (§3.4) |
| `[PENDING-INTERFACE-CONFIRM]` | → S1–S7 `[PENDING-SIBLING-CONFIRM]` (§5.2–§5.4) |
| `[PENDING-CLASSIFICATION]` | → the first-manifest-review-candidates table, no marker, ships as `durable` with `pending: true` (§1.7) |
| `[PENDING-BASELINE-CEREMONY]` | → the ONE sealed-prompt amendment ceremony, mechanism verified (leader L7) — only edit-time values remain, which are not a planning pending (§7.7) |
| `[PENDING-INVENTORY]` | historical only (the landed inventory resolved it) |


## Folding record (leader fold, 2026-12-05)

Every ruling folded, with the section it landed in, so the approver can audit coverage without diffing.

| Ruling | Summary | Landed in |
|---|---|---|
| **A1** | D-4 — bash-seam commit-intent guard IN SCOPE, ACCEPTED; fail-closed; must not break the giter's Close Gate; inert for correctly-routed files; refusal names path + class + destination | §3.4 (**RULED architect §1**: A-extended + D + C-reduced) |
| **A2** | OQ-5 — doc_write / comment_edit coverage IN SCOPE (deny `.ephemeral/`); `doc_write.py:57-64`, `comment_edit.py:64-71`, `doc_commit_service.py:99` | §2.8 (coverage boundary table) + §6.5 (four code writers) + §7 (step 1) |
| **A3** | OQ-8/10 — write-time daemon credential detector DEFERRED, explicitly; precondition: move classifier from test module to daemon module | §6.4 (named follow-up) |
| **A4** | OQ-4 — repo-root legacy RESULTS/ OUT OF SCOPE | §7.3 + §11.1 (OQ-4) |
| **A5** | stage leg becomes a GITER BRIEF, not code; slot at push time; tag verified absent; explicit refspec; never force-push; no promote; split not live before promote | §7.6 (A5) |
| **A6** | A-1 — receipts path: NO NEW PATH CLASS; durable receipt class IS direct dated `RESULTS/<YYYY-MM-DD>-<slug>.md`; manifest splits RESULTS/ by shape; "a path router cannot split a file" limitation + prompt rule | §1.6 (A-1) |
| **B1** | R2' — two-layer manifest (daemon default + per-project override); unmatched→durable; most-specific-wins; project-over-daemon; self-exclusion; class list D | §1.1, §1.2, §1.4, §1.5, §1.7 |
| **B2** | R1' — enforcement MUST cover bash; bash write-side instrument (tripwire + post-call reconciler); 13 bash-only writers + 3 with no write path (F2) | §2.8, §2.9, §7 (step 2) |
| **B3** | R3' — every allowlist gains an `.ephemeral` arm (never a swap); 5 arms with file:line; prompt-regex ordering constraint; `.ephemeral/` skills rejected (not missed) | §3.5 (5 arms) + §7 (step 3) |
| **B4** | R5' — credential gate + four code writers (re-point vs exempt per writer) | §6.1–§6.5 |
| **B5** | R6' — sibling integration: module name right; BudgetEntry row (no path/glob/age); insert into literal (not append); 3-file registration patch with exact diff text; merge-order rule; reuse `decide_reclaim_eligibility` (never reimplement liveness); existing event kinds only; census obligation; long-lived roots only | §5 (all subsections) |
| **B6** | R8' — measurement basis corrected (tip vs brief, both timestamps); non-reproducible rows reported; gap is a finding | §4.2, §4.3, §8.1 |
| **C1** | R4's modification confirmed — shared-context store is tempdir, NOT `.agents/shared/`; no `.ephemeral/shared/` loader question; mirror of `shared/` is for writes only | §2.6.4 (C1 confirmed) |
| **C2** | `agents/giter/workflow.md:102` is the decisive policy line; the prompt edit touches a sealed baselined artifact; ceremony invocation quoted from `scripts/protection/generate_prompt_artifact_baseline.py` | §3.4 (policy line) + §7.7 (C2 ceremony) |
| **D** | Canonical manifest class list (v1) — durable/ephemeral/first-manifest-review-candidates (L4: no `[PENDING-CLASSIFICATION]` marker remains; ships as `durable` with `pending: true`) | §1.7, §1.8 |
| **E** | What to write (design.md only, 11 sections + Handoff + Folding record) | this document |

---

## Closing statement of the design's three answers

1. **A new `.ephemeral/` at the project root mirroring the `.agents/` agent-directory structure** — anchored at the parent of the `.agents/` segment in the path itself, so the mirror is per-checkout by construction and needs no configuration (§2.2). The mirror of `shared/` is for **writes only**; the shared-context loader is unaffected (§2.6.4, C1).
2. **Agents split their writes between the two** — not by choosing, but by a two-layer manifest-driven router that rewrites the path string invisibly at the two post-resolve write sites (§2.3), plus a bash write-side instrument (tripwire + reconciler) for the 13 bash-only writers (architect F2; 3 more deny bash too and have no write path), with a read-side shadow so the agent still finds and reads back what it wrote (§2.6).
3. **The git diff gets smaller for NEW writes** — by construction, not by hope: bulk evidence moves out of the committed tree (write-time redirect + bash reconciler), a stray ephemeral-shaped file refuses the commit (commit-time guard, fail-closed, **RULED architect §1**), and `.ephemeral/` is ignored by a narrow anchored rule (the backstop). **The split does NOT stop the incident class** — all three real historical exposure files (`tester/RESULTS/2026-09-22-…`, `tester/RESULTS/2026-09-29-…`, `shared/planning/langgraph-checkpoint-perf-v2/phase0-t0607-results.md`) are **durable-class** under manifest v1 (`tester/RESULTS/<YYYY-MM-DD>-*.md` → durable; `shared/planning/*/*.md` → durable); the router and the guard classify **PATHS, not VALUES**. VALUE protection comes from the credential sweep's **RUNNERS** — the giter pre-merge leg + the pytest pack (T4.3) — which are therefore a **REQUIRED deliverable of this lane**, not a nicety. With the honest limit stated in the open: **`.ephemeral/` is not a security boundary against local readers** (§6.6), the existing committed tree does not shrink (§8.4), the split is not live before a promote (§7.6), and the planning-evidence subdirs are **DURABLE in v1** (M4 correction: the served root is the whole planning tree; §4.5 SUPERSEDED, §1.7).

---

*End of design.md — wave 1, design planner; leader fold 2026-12-05 applied. ONE file written; no code, no prompt edits, no git operations, no builds or tests.*

---

## 12. Reconciliation note (leader fold, 2026-12-05)

Two live divergences between this design and the folded ledger/inventory were found in the final sweep and reconciled here. The authority for each change is stated.

### Divergence 1 — the receipts path (RESOLVED under A6)

**Stale text:** design.md named `.agents/<agent>/receipts/**` as the durable receipts path in three places: §1.6 (the receipts class), §11.2 Q-F, and §11.3 row 10.

**Authority:** leader ruling A6 (2026-12-05) — "NO NEW PATH CLASS — the durable receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB, gate verdicts)". decisions.md §2C already records this (Q-F → RESOLVED-PARTIALLY under A6; test-strategy A-1' RESOLVED).

**What changed:**

- **§1.6** — restated the durable-receipt class as the direct dated RESULTS report; the `.agents/<agent>/receipts/**` pattern is retired; the "a path router CANNOT split a file" limitation + the prompt rule (bulk output → the run dir; the report links to it) + size-based demotion as a named follow-up are retained.
- **§11.2 Q-F** — marked RESOLVED under A6 with the correct path and the deciding rule.
- **§11.3 row 10** — updated to the A6 ruling.
- **§4.6 I-7** — updated to reflect that the receipt sub-path question is answered (A6: NO NEW PATH CLASS).

No historical text was deleted; the superseded `.agents/<agent>/receipts/**` references are marked SUPERSEDED or struck through so the change is auditable.

### Divergence 2 — §4.5/§4.6 and §11.1 described the PRE-inventory state

**Stale text:** §4.6 was headed "The `[PENDING-INVENTORY]` markers — consolidated, with owner" and listed I-1…I-8 as things the WANDERER must supply; §4.5's interim posture (".agents/shared/planning/*/evidence/** is durable until the wanderer's shape report and a leader ruling say otherwise") was stale; §11.1 listed OQ-1 and OQ-3 as pending.

**Authority:** the landed inventory (persisted verbatim in `inventory.md`, 400 lines, reconciled classification + canonical class list) + leader OQ-3 disposition (RESOLVED-PARTIALLY — named planning-evidence subdirs are EPHEMERAL, 749 files / 19.22 MiB; 6 gray shapes carry [PENDING-CLASSIFICATION]) — **(SUPERSEDED by M4 — the planning tree is DURABLE in v1; see §1.7)**. [HISTORICAL marker — retained as record; not a live open]

**What changed:**

- **§4.5** — updated the interim posture to the leader's ruling: named subdirs ephemeral; the 6 gray shapes [PENDING-CLASSIFICATION] with their deciding rules; unmatched → DURABLE fail-safe. The previous interim posture is marked SUPERSEDED. [HISTORICAL marker — retained as record; not a live open]
- **§4.6** — retitled to "The inventory markers — ANSWERED (reconciliation, 2026-12-05)"; for each I-1…I-8 a STATUS + answer column was added, pointing into `inventory.md` (the reconciled classification table for I-2/I-4/I-5, the per-agent breakdown in the report's §1 for I-1/I-6, the report's A.3 roster for I-3, the A6 receipts ruling for I-7, the report's "Path-class → manifest-pattern mapping notes" for I-8). The historical wording is retained.
- **§11.1** — OQ-1 → RESOLVED (the wanderer report landed; `inventory.md` is persisted with the reconciled class list); OQ-3 → RESOLVED-PARTIALLY with the marker `[PENDING-CLASSIFICATION]` (not `[PENDING-INVENTORY]`). [HISTORICAL marker — retained as record; not a live open]
- **Other `[PENDING-INVENTORY]` occurrences** — the only remaining occurrence is in the purely historical parenthetical "(Previously headed "The `[PENDING-INVENTORY]` markers — consolidated, with owner".)" which is marked as historical; all open-slot occurrences have been resolved.

**Verification:** `grep -c 'PENDING-INVENTORY' design.md` returns 1 (the historical parenthetical only). No open `[PENDING-INVENTORY]` slot remains in design.md.

---

*End of design.md — wave 1, design planner; leader fold 2026-12-05 applied; reconciliation note 2026-12-05. ONE file written; no code, no prompt edits, no git operations, no builds or tests.*
---

## 12A. Leader rulings L1–L7 + architect rulings 4/8 (final fold, 2026-12-05)

### L1 — Git hook B: ACCEPT v2 (NAMED FOLLOW-UP, not v1)

**WHAT:** a repo-local pre-commit hook — `core.hooksPath` + a `.githooks/` directory. It is the only surface covering operator/terminal/out-of-daemon commits (the daemon-side guard covers agent-issued commits only). **WHO installs it:** NOT this lane — a v2 item owned by the leader/giter lane. **WHERE it lives:** `.githooks/` in the repo + ONE `core.hooksPath` line in the shared `.git/config`; a relative path resolves per worktree root. **WHY deferred:** it is a new infra class; `--no-verify` / `-c core.hooksPath=` bypasses it; trees lacking `.githooks/` run hook-free **silently**. **Named v2 FOLLOW-UP** (architect §1.1 approach B / §11.1).

### L2 — Break-glass: NONE at runtime

**The gate has no runtime break-glass. The ONLY lawful reclassification is an explicit, reviewed manifest override at project level — never a runtime toggle.** (If a break-glass is ever insisted on: a DB-backed operator-settings surface, never an env var — but the ruling is NONE. Architect §5 concurs: "the true escape hatch is disk-first: fix the manifest in the worktree, commit the fix.")

### L3 — `ephemeral-dir` byte budget: EMPEROR'S DECISION `[EMPEROR-DECISION]`

The janitor ships **MEASURE-ONLY** (`--apply` refuses with rc=2 while `byte_budget == 0` — architect §3.6); the four-file policy bump (doc frontmatter; `agents/ari/skill-set.yaml` `version`; `EXPECTED_POLICY_VERSION`; the guard's pinned budgets dict — **ALL FOUR TOGETHER**, or the drift tripwire silently stops guarding) follows his ruling. Question for the Emperor, verbatim: **"What byte budget (bytes) authorizes reclamation for the `.ephemeral/` class `ephemeral-dir` — per class, with per-`<agent>/`-subtree equal share derived at runtime?"** `byte_budget` stays `0` and the policy version stays `1.3.0` until he rules.

### L4 — The `[PENDING-CLASSIFICATION]` rows: ACCEPT durable-by-default (R2' fail-safe)

Put in the **"first manifest review candidates"** table (§1.7): id, pattern, interim class = **durable**, deciding rule, owner. NO `[PENDING-CLASSIFICATION]` marker remains; they ship as `durable` with `pending: true`.

### L5 — Router-written marker sidecar: ACCEPT — deferred to v1.1

**NAMED FOLLOW-UP** (architect §3.8.2): router-owned, dot-prefixed, excluded from listings, scoped to the removal-enabled revision (v1.1). v1 ships with **"no marker ⇒ not reclaimable"** — inert by construction under measure-only.

### L6 — Guard trigger: BOTH

The **settled-index rule is MANDATORY and authoritative** (closes architect §1.2 holes 1/2/6/7: refuse a commit intent paired in the SAME command with an index-mutating verb). The **`add`-under-`.agents/` trigger is ALSO v1 as early feedback** (hole 2), gated by the same tripwire regex so unmatched commands pay nothing.

### L7 — Giter pre-merge credential leg: ONE sealed-prompt amendment ceremony

ONE ceremony covering BOTH the G2-line rewrite (`agents/giter/workflow.md:102`) and the pre-merge credential obligation (pointing at the runnable pack script `test/packs/credential_literal_scan_test.sh`) — ONE baseline regeneration + ONE seal re-pin, not two. **This RESOLVES the former `[PENDING-BASELINE-CEREMONY]` marker** (the mechanism is verified; only edit-time values remain, which are not a planning pending).

### Architect §4 — the manifest: id-keyed overlay + the default INSIDE the daemon binary

- **Merge = class-keyed overlay on `id` over ONE merged rule list**, then most-specific-wins (segments → literal-prefix length; exact tie → project over default; a differing-durability tie inside one layer ⇒ fail loud). A project entry with a known `id` REPLACES the default entry **field-wise** (omitted fields inherit); an unknown `id` ADDS a class; **omitting a default class leaves it in force — omission is never a disable.** **UNMATCHED → DURABLE** in both layers.
- **Opt-out is explicit:** `class: durable` re-declaration of the same `id` (keeps patterns + audit trail), or `class: disabled` + required `reason:`/`disabled_by:` **and the loader verifies no other effective pattern re-matches the disabled class's patterns with differing durability** (else the disable is a lie).
- **Asymmetry (fail-safe made mechanical):** a project may tighten (→ durable) freely; may loosen (→ ephemeral) ONLY with a `regenerability_test` block — fail loud without it.
- **Version:** every log/tool/gate line renders ONE token `manifest=default:<dv>+project:<pv>` (`project:none` when absent); `project_version` must be ≥ `default_version` on the MAJOR — lower ⇒ fail loud.
- **Broken project layer:** the default does **NOT** rescue routing — the router routes nothing (all durable), the gate REFUSES every anchored path it cannot classify, LOUDLY (daemon WARN once per root per process + a visible note on affected write results + the refusal names the manifest path and the parse error).
- **Q-C/Q-D answered:** no `.agents` anchor ⇒ no manifest ⇒ redirect no-op AND the gate has nothing to classify ⇒ **no refusal** (it refuses only anchored paths).
- **The DEFAULT ships INSIDE the daemon binary:** `daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` (a YAML **string**, so both layers share ONE parser/validator) + `DEFAULT_MANIFEST_VERSION`. Zero `stage.sh` change; zero executor-family impact; version-locked to the interpreter that reads it. Rejected: packaged data file; under `agents/`.
- **Drift tripwire:** `tests/unit/test_ephemeral_default_manifest_doc_parity.py` — parse `DEFAULT_MANIFEST_YAML` with the SAME loader; extract the fenced ```yaml block from the shipped guideline anchored by `# ephemeral-default-classes-v1`; assert id SETS equal, (id → durability) MAPS equal, doc version == `DEFAULT_MANIFEST_VERSION`, every id has a one-line description. Mutation-proof: the pack must go RED on a seeded doc row the manifest lacks.
- **`**/*.log`** kept for completeness, not counted toward the estimate (already ignored by `.gitignore:58`).

### Architect §8 — the release leg (exact sequence)

1. Merge `origin/latest` into `feature/ephemeral-split` FIRST (the architect's measurement at `772d1e8cb`: 41 commits ahead of the design baseline; OUR HEAD `6e27995e` is 66 commits past `5a4fc688b` and the fast-forward has LANDED ⇒ this step is DONE; L1 tip-identity requires HEAD == the integration tip).
2. Resolve the executor-family conflict ONCE in the merge — carry BOTH sets in the `executor_family_paths()` heredoc.
3. `bash scripts/bump-pipeline-floor.sh <MERGE_SHA>` — the single writer for `PIPELINE_SCRIPTS_REV` (`lib.sh:105`) + `PIPELINE_SCRIPTS_FLOOR_COMMIT` (`upgrade_tools.py:4932`); never hand-edit either.
4. `scripts/bump_version.py` → a BUMP commit on top (it runs `uv sync` AFTER the edits — run it as its own commit; verify a clean tree before tagging).
5. **Resolve the slot AT PUSH TIME.** `v0.32.26` is TAKEN (`refs/tags/v0.32.26` → `49411714d`) AND `v0.32.27` is TAKEN (the sibling's re-dispatch #1 — our HEAD's tip commit IS that HANDOFF). **BOTH are TAKEN; the slot resolves at push time ≥ `v0.32.28`** via `git ls-remote --tags origin`. Re-check with `git ls-remote --tags origin` immediately before tagging; never `git fetch --tags`; never push `--tags`.
6. Annotated tag AT THE BUMP commit: `git tag -a <slot> <BUMP_SHA>`.
7. Push by explicit refspecs only: `git push origin <branch>:refs/heads/latest` and `git push origin refs/tags/<slot>:refs/tags/<slot>`. Never force-push.
8. `VERSION=<slot> bash scripts/upgrade/stage.sh <target>` — VERSION explicit; `git describe --tags --exact-match HEAD` must equal VERSION (`:203-207`); staging never flips `current` (`:78`); rollback = discard the staged dir.
9. `stage_scripts_pin_advance` (`executor_family.sh:653`; `stage.sh:1081-1121` @ our tree) — a foreign-clone pin refuses ⇒ the stage refuses (exit 78).
10. **NO PROMOTE.** The nonce ceremony is a separate act.

**MAY claim:** "built, tagged and staged at `<slot>`; the payload carries the router, the two-layer loader and the default manifest"; the stage receipts. **MAY NOT claim:** "the split is live"; "agents' writes are redirected"; "the diff is smaller".

**Post-split commit cadence (the Emperor's second goal):** BEFORE — a results-only commit lists `.agents/tester/RESULTS/<run-dir>/…` bulk in `git show --stat` (e.g. `001aa21e3` 2,040 files). AFTER — none of those paths; the reviewer sees the durable dated verdict `.md` (T1, by instrument), LESSONS, PACKS.md, planning `*.md`, and the code. **Honest caveat:** the ≈7,274 already-committed `.agents/` files stay (R7, no rewrite); the first release carries the entire accumulated history; the diff shrinks only for NEW writes and only after a promote.

### Architect §6 — the credential gate moves to a DAEMON module

**M8 — Classifier module API (executed; CG-2 CLOSED):**

- **Public function names (moved into `daemon/services/credential_literal_scan.py`):** `classify(text, *, shapes=PINNED_NET_SHAPES) -> list[Verdict]`; `find_occurrences(path, text) -> list[Occurrence]`; `scan_text(path, text) -> list[Verdict]`; `tracked_files(repo_root: Path) -> list[str]`; `scan_tree(repo_root: Path) -> TreeScan`; `password_candidates(text)`; `scan_tree_for_pinned_credentials(repo_root: Path) -> list[tuple]`; `ephemeral_files(repo_root: Path) -> list[str]` (NEW — the merged SECOND enumeration).
- **`repo_root` is a PARAMETER, not a module constant** — the module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`) is derived from the TEST file's location and is unusable in daemon code; every function that used `REPO_ROOT` now takes `repo_root: Path` and the test supplies it.
- **The control test's `tracked_files` monkeypatch retargets** (`:1311-1313`) — the monkeypatch now patches the DAEMON module's `tracked_files` (imported by name), not the test module's; the nine-shape control drives the REAL `scan_tree` with a monkeypatched enumeration as before.
- **TOKEN stays parts-assembled** (`:148` — `TOKEN = "ensemble_" + "dev"`) so a lexical grep can never flag the gate itself; the scan text is assembled at import, not read from a literal.
- **DISCLOSED: the pinned digest ships in code** — `PINNED_CREDENTIAL_SHA256` (`:156-158`) is a sha256-set, not the secret; it moves into the daemon module verbatim.
- **Behavior-preserving:** the nine `PINNED_NET_SHAPES` byte-identical; the test imports from the module; ONE truth. `.ephemeral/` = a merged SECOND enumeration — `(repo_root / ".ephemeral").rglob`, the path supplied by the caller as the `repo_root` PARAMETER (the module-level `REPO_ROOT` constant is retired; see above), source-tagged, SEPARATE census counters (`ephemeral_files` / `ephemeral_text_files`), scanned FRESH each call; the `>1000` assertion stays on the tracked set.

The classifier and the `.ephemeral/` enumeration move to **`daemon/services/credential_literal_scan.py`** (behavior-preserving — the nine `PINNED_NET_SHAPES` byte-identical; the test imports from the module; ONE truth). `.ephemeral/` = a merged SECOND enumeration, source-tagged, SEPARATE census counters, scanned FRESH each call; the `>1000` assertion stays on the tracked set. **The ONLY runner today is the pack** (`test/packs/credential_literal_scan_test.sh`, ~54 s, registered PACKS.md:6320-6328) and **NOTHING in the release lane runs it** ⇒ per SE-1: **(a) giter pre-merge leg** — run the pack in the lane tree before `merge --no-ff` (riding the L7 C2 ceremony amendment) + the pytest pack — these are the v1 deliverables; **(b) stage-time tracked sweep in `stage.sh`** = **NAMED FOLLOW-UP, NOT v1** (SE-1 rules the stage.sh credential sweep OUT; the ONLY stage.sh change in this lane is the lightweight `.ephemeral`-tracked exit-78 leak-gate leg, Phase 7); **(c) accepted residual** — `.ephemeral/` in long-lived roots is scanned only when someone runs the pack there. The write-time refusal's precondition (the module move) is then met — still a named follow-up.

### F5 — the `test-results/` trap makes L2 a STANDING leg

`.gitignore:68` ignores `test-results/*` — yet **40 files under `test-results/` are tracked** (`git ls-files -- test-results | wc -l` = 40). An ignore rule neither untracks nor prevents a later `-f`. Therefore **L2 (`git ls-files -- .ephemeral` empty) must be a STANDING leg** (every gate run + every stage), never a one-time Phase-1 proof — and the gate must refuse ANY `.ephemeral/` path in the delta regardless of manifest classification (hard rule #25).

---

## 13. Architecture fold record (2026-12-05)

The architect's 8 rulings, the leader's 7 rulings, the errata, the findings, and the marker migration — each with the section it landed in. The architect's document (`architecture-recommendation.md`, 411 lines) is BINDING where it rules; this design references its sections rather than restating its tables.

### Architect rulings 1–8 → section

| # | Ruling | Landed in |
|---|---|---|
| 1 | D-4: sound as PRIMARY but NOT as designed — adopt **A-extended + D + C-reduced** (settled-index rule + merge-family range check + `.ephemeral` hard rule + FOUR seams; fail-closed semantics table binding; C-reduced = tripwire is the TRIGGER only, reconciler relocates NEW untracked only / REPORT-ONLY for modified-tracked) | §3.4 (RULED — architect §1); §2.9 (re-wording); §9.2 (kill-switch) |
| 2 | Pending slots filled: manifest v1 canonical; dated verdict `.md` DURABLE; D4 vocabulary + `BudgetEntry` shape extracted at origin/latest → re-anchored @6e27995e; S1–S7 `[PENDING-SIBLING-CONFIRM]` | §5.2–§5.4; Handoff status (S1–S7) |
| 3 | Janitor: ONE class key `ephemeral-dir` (EDIT the RESERVED row); equal-share allocation; age = `max_descendant_mtime`/`st_btime`; floors aliased; oldest-first; EXCESS only; deepest classified leaf; five legs; tap = owner terminal event; pump bounded; long-lived roots; `--apply` refuses at `byte_budget == 0` ⇒ MEASURE-ONLY; `run-residue` only; exit codes 0/2/3/4/5; census edits (a)+(c) atomically in-branch ((b) is NOT in the ceremony — Emperor's budget bump); ownership VALUES corrected; merge order DECIDED | §5.3, §5.4 |
| 4 | Manifest: id-keyed overlay, field-wise inheritance, omission NEVER disables, explicit opt-out, UNMATCHED ⇒ durable both layers; loosen only with `regenerability_test`; version token; broken project layer does NOT rescue routing; DEFAULT inside the daemon binary (`ephemeral_default_manifest.py`); doc-parity tripwire; pending rows ship `durable`+`pending: true`; `**/*.log` kept but not counted | §12A (architect §4); §1.1–§1.8 |
| 5 | Kill-switch: the report-only clause is a DEFECT — STRUCK; three-row table verbatim; read ONCE at daemon start from the PROCESS environment (the bash env overlay is NOT a channel) | §9.2 (struck + replaced); §12A (architect §5) |
| 6 | Credential gate: classifier + `.ephemeral/` enumeration move to `daemon/services/credential_literal_scan.py`; merged SECOND enumeration, source-tagged, separate counters, FRESH each call; the ONLY runner is the pack ⇒ (a) giter pre-merge leg + the pytest pack only; (b) stage-time sweep in `stage.sh` = **NAMED FOLLOW-UP, not v1** (SE-1; v1 runners = the giter pre-merge leg + the pytest pack only); (c) named residual; write-time refusal precondition met — still a named follow-up | §12A (architect §6); §6 |
| 7 | Read side: shadow by NEWER (`st_mtime_ns`) supersedes shadow-by-PRESENCE; `+` marker under the same rule; glob/grep v1 = allowlist ONLY, no walk-root union (Q-D ruled); `.ephemeral` walkable CONTEXTUALLY (sibling of a `.agents` dir) + REQUIRED mirror sub-budget; COW CONFIRMED with three amendments; mirror root stays anchor-derived | §2.6.1–§2.6.3 (rewritten); §12A (architect §7) |
| 8 | Release: merge `origin/latest` FIRST → resolve the executor-family conflict ONCE → `bump-pipeline-floor.sh` → `bump_version.py` as its OWN commit → slot AT PUSH TIME (v0.32.26 TAKEN) → annotated tag AT THE BUMP → explicit refspecs → `stage.sh` → `stage_scripts_pin_advance` → NO PROMOTE; MAY/MAY-NOT-claim lists; post-split commit cadence | §12A (architect §8); §7.6 |

### Leader rulings L1–L7 → section

| # | Ruling | Landed in |
|---|---|---|
| L1 | Git hook B: ACCEPT v2 — repo-local `core.hooksPath` + `.githooks/`; NOT this lane; v2 item owned by the leader/giter lane; deferred (new infra class; `--no-verify` bypass; hook-free trees run silently) | §12A (L1) |
| L2 | Break-glass: NONE at runtime — "The gate has no runtime break-glass. The ONLY lawful reclassification is an explicit, reviewed manifest override at project level — never a runtime toggle." | §12A (L2); §9.2 |
| L3 | `ephemeral-dir` byte budget: EMPEROR'S DECISION `[EMPEROR-DECISION]`; janitor ships MEASURE-ONLY; four-file policy bump ALL TOGETHER | §12A (L3); Handoff status; §5.4 |
| L4 | `[PENDING-CLASSIFICATION]` rows: ACCEPT durable-by-default → first-manifest-review-candidates table; NO marker remains | §1.7; §12A (L4) |
| L5 | Router-written marker sidecar: ACCEPT — deferred to v1.1 (NAMED FOLLOW-UP) | §12A (L5) |
| L6 | Guard trigger: BOTH — settled-index rule MANDATORY + `add`-under-`.agents/` trigger ALSO v1 | §12A (L6); §3.4 |
| L7 | Giter pre-merge credential leg: ONE sealed-prompt amendment ceremony — RESOLVES `[PENDING-BASELINE-CEREMONY]` | §12A (L7); §7.7 |

### Errata (architect §13) → fixed where

| Erratum | Fixed in |
|---|---|
| §1.5 `tester-results = .agents/tester/RESULTS/**` → ephemeral misclassifies 1,071 durable verdicts | §1.6/§1.7 (already carried the leader's fold — T1 dated `.md` durable, T7 run-dirs ephemeral); §1.8 points at `inventory.md:288-345` as the canonical source |
| §2.6.1 shadow-by-PRESENCE → shadow by NEWER | §2.6.1 (rewritten); reconciliation table D-6 updated |
| §2.6.3 flat `.ephemeral` allowlist → contextual sibling-of-`.agents` + mirror sub-budget | §2.6.3 (rewritten) |
| §3.4/§2.9 "leak gate is the backstop" → for prevention it is the ONLY daemon-side mechanism | §3.4 (RULED section); §2.9 (re-worded) |
| §5 anchors → origin/latest 772d1e8cb, **re-anchored @6e27995e** (see §14 + decisions.md §2K); registration = EDIT of the reserved row; ownership VALUES corrected | §5.2–§5.4 (rewritten) |
| §9.2 → struck | §9.2 (struck + replaced with the architect's three-row table) |
| §5.5 "(6) merge order: whichever lane merges second" → DECIDED: sibling first, we are second | §5.4 (rewritten) |
| the mandate's "16 bash-only writers" → 13 + 3 | §2.8 (corrected); Design-at-a-glance; folding record B2; closing statement |
| "ceremony-closed condition" → legacy no-op on latest | §5.4/§12A (F1); `retire_stage_trees.sh:72-74`/`:66` @6e27995e |

### Findings F1–F6 → section

| # | Finding | Landed in |
|---|---|---|
| F1 | sibling MERGED + RELEASED v0.32.26 and RESERVED `ephemeral-dir`; every sibling anchor stale → re-anchored @6e27995e; `--ceremony-closed` is a legacy no-op | §5.2–§5.4 (anchors + merge order); §12A (architect §8) |
| F2 | roster = 13 bash-only writers + 3 with NO write path | §2.8; Design-at-a-glance; folding record B2; closing statement |
| F3 | baseline = R8' (already folded) | §4.2 (both timestamps, no averaging) |
| F4 | four seams/writers (bash string+argv; `proc_run` FAIL-CLOSED; `service_start`; `doc_commit_service` denylist) | §3.4 (RULED); §6.5 (four code writers) |
| F5 | `test-results/` carries 40 tracked files despite `.gitignore:68` ⇒ L2 is a STANDING leg | §12A (F5); §3.2 leg L2 |
| F6 | Phase-3 prompt notes must pass `test_prompt_section_reference_integrity.py:255-273` (regex extended BEFORE any prompt names `.ephemeral/`) | §3.5 arm #3 (ordering constraint); §7 (step 3) |

### Marker migration (the leader will grep)

| Retired marker | Replaced by |
|---|---|
| `[PENDING-ARCHITECTURE-VERDICT]` | "RULED (architect §1)" + pointer (§3.4) |
| `[PENDING-INTERFACE-CONFIRM]` | S1–S7 `[PENDING-SIBLING-CONFIRM]` (architect §2.3; §5.2–§5.4; Handoff status) |
| `[PENDING-CLASSIFICATION]` | the first-manifest-review-candidates table (§1.7), ships `durable` + `pending: true`, no marker |
| `[PENDING-BASELINE-CEREMONY]` | the ONE sealed-prompt amendment ceremony (leader L7; §7.7) — resolved |
| `[PENDING-INVENTORY]` | historical only (the landed inventory resolved it; §4.6 carries the answers) |

**Remaining markers after this fold:** `[EMPEROR-DECISION]` ×1 (L3); `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7). `[PENDING-REBASE]` is **CLEARED** — the giter's fast-forward landed and every sibling anchor is re-anchored @6e27995e (§14; decisions.md §2K). Historical mentions of retired markers appear only inside this migration table and the §12 reconciliation note.


---

## 14. Re-anchor record (HEAD 6e27995e)

**Why this section exists.** The architect read the sibling's interface at `origin/latest 772d1e8cb` (the sibling's `v0.32.26` + HANDOFF). The giter's fast-forward has since landed: **our HEAD is `6e27995e2b16e7aa64d0a1132b670d1554301b71`** — 66 commits past the design baseline `5a4fc688b`, **containing `772d1e8cb`**, tip = the sibling's HANDOFF *"docs(sonic): HANDOFF — re-dispatch #1 (v0.32.27)"*. The sibling's files are now **IN our tree**, but they moved again after the architect's read. **Every sibling anchor in §5 has been re-verified against our HEAD and re-pointed**; `[PENDING-REBASE]` is **CLEARED**.

**The canonical anchor map is `decisions.md` §2K** (anchor | architect @772d1e8cb | ours @6e27995e | status | verified-by-read). This section is the compact view.

### 14.1 Compact map — the anchors that MOVED

| Anchor (file) | architect @772d1e8cb | **ours @6e27995e** | Status |
|---|---|---|---|
| `disk_class_budget.py` `EXPECTED_POLICY_VERSION` | `:111` | **`:123`** | MOVED |
| `disk_class_budget.py` `DEFAULT_POLICY_PATH` | `:114` | **`:126`** | MOVED |
| `disk_class_budget.py` `NO_OWNERSHIP_CLASSES` | `:152` | **`:164`** | MOVED |
| `disk_class_budget.py` `resolve_ownership` | `:155-166` | **`:167`** | MOVED |
| `disk_class_budget.py` `class BudgetEntry` | `:178` | **`:222`** (+ new field `executability` at `:233`) | **CONFIRM-CHANGED** |
| `disk_class_budget.py` `BudgetStatus` | `:109-114` | **`:213-218`** | MOVED |
| `disk_class_budget.py` `BUDGET_TABLE` (literal) | `:171` (closes `:257`) | **`:285`** (closes `:424`) | MOVED |
| `disk_class_budget.py` reserved `ephemeral-dir` row | `:333-344` | **`:386-399`** (+ `executability=NOT_EXECUTABLE` at `:394`) | **CONFIRM-CHANGED** |
| `disk_class_budget.py` `LANE_OWNED_CLASSES` / `CLASS_KEYS` / `BUDGET_TABLE_BY_KEY` / `entry_for` | `:371-373` / `:374` / `:376` / `:380` | **`:428` / `:431` / `:433` / `:437`** | MOVED |
| `disk_class_budget.py` `evaluate_class` / `select_for_action` | `:425` / `:462` | **`:482` / `:519`** | MOVED |
| `disk_reclaim_eligibility.py` REGISTRATION_* / LIVENESS_* / OWNERSHIP values / NOT_APPLICABLE | `:194-210` / `:212-214` / `:238-241` / `:271` | **`:248-264` / `:266-268` / `:292-295` / `:325`** | MOVED |
| `disk_reclaim_eligibility.py` UNPUSHED_* / verdicts / `DEFAULT_STALE_AFTER_S` | `:297` / `:300-302` / `:308` | **`:350-352` / `:384-386` / `:392`** | MOVED |
| `disk_reclaim_eligibility.py` `resolve_registration` / `evaluate_liveness` / `evaluate_lane_ownership` | `:727` / `:983` / `:1091` | **`:866` / `:1122` / `:1230`** | MOVED |
| `disk_reclaim_eligibility.py` `census_read_is_complete` / `lane_ownerships_from_kv_rows` / `evaluate_unpushed_commits` | `:1244` / `:1255` / `:1297` | **`:1383` / `:1394` / `:1436`** | MOVED |
| `disk_reclaim_eligibility.py` `compute_ceiling_budget` / `select_by_bytes` (largest-first sort) | `:1347` / `:1381` (`:1398`) | **`:1552` / `:1586` (`:1609`)** | MOVED |
| `disk_reclaim_eligibility.py` `decide_reclaim_eligibility` / `protected: bool` / blockers | `:1448` / `:1456` / `:1481-1484`, `:1486-1487`, `:1516-1517` | **`:1653` / `:1662` / `:1694-1697`, `:1699-1700`, `:1730-1733`** | MOVED |
| `disk_reclaim_eligibility.py` `max_descendant_mtime` (clobber note) | `:1814` (`:1817-1821`) | **`:2040` (`:2043`)** | MOVED |
| `disk_velocity.py` (contract/window/samples/cadence/kinds/defaults/`evaluate_velocity`/`parse_event`) | `:161/:171/:173/:177/:210/:223/:797/:567` | **SAME** | SAME |
| `disk_inflight_detector.py` (`ENGAGED_INSTANCE_STATES`/`DEFAULT_IDLE_GRACE_S`/`RECENT_LANE_WINDOW_HOURS`) | `:535`/`:589`/`:612` | **SAME** | SAME |
| `retire_stage_trees.sh` "ceremony" / "held" / `git worktree remove` | `:17` / `:45` / `:66` | **SAME** | SAME |
| `retire_stage_trees.sh` legacy no-op note / `--ceremony-closed` arg / held check / removal | `:36-38` / — / `:122`, `:167-168` / `:189` | **`:72-74` / `:113` / `:343-364`, `:401-402`, `:431-437` / `:581-582`** | MOVED |
| policy doc PROTECTED PATHS / Guard / exceptions / `ephemeral/ commission (5f863964)` / frontmatter | `:100` / `:165` / `:169` / `:149` / `:2` | **`:100` / `:157` / `:161` / `:201` / `:2`** | MOVED |
| policy doc **our class** / table row | "Class 10" `:202-206` / `:301` | **"Class 8 — the `.ephemeral/` class name — not-executable" `:198-203` / `:311`** | **CONFIRM-CHANGED** |
| `test_disk_class_budget.py::test_drift_tripwire` (skip predicate) | `:281-323` (`:281-291`) | **`:372-429` (`:354-361`)**; NEW `test_drift_tripwire_executability` `:430` | **CONFIRM-CHANGED** |
| `test_resource_threshold_response_revision.py` pins | `:152-183` | **`:48` (`"ephemeral-dir": "not-executable"`), `:65`, `:280`, `:297`** | MOVED |
| `test_disk_executor_family_declaration.py` `NEW_MEMBERS` / `NON_EXEC_NEW` | `:34-41` / `:43-47` | **`:33` / `:41`** | MOVED |
| `executor_family.sh` `executor_family_paths()` / heredoc / strict-census comment / exec-path EOF | `:99` / `:99-122` / `:141-143` / — | **`:99` / `:99-126` / `:149` / `:179`** | MOVED |
| `upgrade_journal.py` `EXECUTOR_FAMILY_PATHS` / `lib.sh` `PIPELINE_SCRIPTS_REV` / `upgrade_tools.py` `PIPELINE_SCRIPTS_FLOOR_COMMIT` | `:5276` / `:105` / `:4932` | **SAME** (the floor value is now `239dce4ff…`; the file is `daemon/tools/upgrade_tools.py`) | SAME |

### 14.2 Own-tree anchors that MOVED

| Anchor | architect | ours @6e27995e |
|---|---|---|
| `proc_tools.py` `_systemctl_guard` import | `:2633-2651` | **`:2623`** |
| `stage.sh` `stage_scripts_pin_advance` call | `:1081-1121` | **`:1096`** (the function def moved `:653` → `:659` in `executor_family.sh`) |
| giter `workflow.md` landing-order sentence / landing Steps 6-7 / Step 8 | `:96` / `:191-192` / — | **`:97` / `:191-192` (SAME) / `:193`** |

### 14.3 CONFIRM-CHANGED (content, not just line numbers)

1. **`BudgetEntry` gained a ninth field** — `executability: str = NOT_EXECUTABLE` (`:233`), validated in `__post_init__` (`:235-237`). The reserved `ephemeral-dir` row carries `executability=NOT_EXECUTABLE` (`:394`). **Our in-place EDIT must preserve it** (§5.4 patch (a) carries the field explicitly).
2. **The policy doc renumbered our class** — it is **Class 8** (`:198`), not Class 10 (which is now *leak detection*, `:213`); the table gained an **Executability** column (`:302`) and a new reserved row `leak-detection` (`:312`). The revision guard now also pins `"ephemeral-dir": "not-executable"`.
3. **The sibling reserved a `leak-detection` class** (not-executable, budget 0) — a home for the deferred **write-time credential detector** (leader A3 / our §6 follow-up).

### 14.4 Slot hazard

**BOTH `v0.32.26` AND `v0.32.27` tags EXIST** (the sibling's release + its re-dispatch #1; our HEAD's tip commit is that HANDOFF). **Both are TAKEN.** Our slot resolves **at push time** via `git ls-remote --tags origin`; never assume either (§7.6).

### 14.5 Marker status

`[PENDING-REBASE]` — **CLEARED** (all live occurrences removed; the two remaining mentions are the historical retirement heading and the "is CLEARED" statement). Remaining live markers: **`[EMPEROR-DECISION]` ×1**, **`[PENDING-SIBLING-CONFIRM]` ×7**.

---

*Re-anchor applied by the decisions planner, 2026-12-05. Every sibling anchor re-verified by read at HEAD `6e27995e`; the canonical map is decisions.md §2K. No code written; no prompt edited; no git operations performed.*

---

## 15. Review cycle 1 fold (2026-12-05)

The reviewer's 8 must-fix items (M1–M8), the must-add lower-severity list, the scope rulings (SE-1 to SE-4), and the open-question rulings — all folded. The review artifact is `plan-review.md` (423 lines — the cycle-1/2/3 delta sections included; N-1…N-9 verified, D-1 carried); the councilor reports are not edited here.

### Must-fix → section

| # | Finding | Landed in |
|---|---|---|
| M1 | Router placement: overview was wrong; design §2.3 is correct — resolver stays resolution-only (shared with reads, no discriminator; abs glob/grep roots bypass via `_resolve_search_root`); READ-side shadowing is §2.6's job, NOT the resolver's | §2.3.0 (new subsection) + §2.8 (read-side note) |
| M2 | Executor-family sequencing: land (c) + stamp re-pin ATOMICALLY with the module in-branch; NEVER scope the census test to skip undeclared files; fix "41 commits ahead" → 66 ahead with our HEAD `6e27995e`; (a) BUDGET_TABLE in-place edit + (c) executor-family declaration land with the module; (b) policy-doc row rides the Emperor's budget bump | §5.4 (`:657-710`, rewritten to the ATOMIC IN-BRANCH posture; see the Phase-5 exit criterion at `:156` of plan-overview) |
| M3 | Outcome (c) overclaimed — reworded closing statement item 3 + §1.6/§1.7 framing; router/guard classify PATHS not VALUES; all three historical exposures are durable-class; VALUE protection = sweep runners (REQUIRED deliverable); `[EMPEROR-DECISION, NEW]` for A3 | Closing statement item 3; §6.4 |
| M4 | live_views finding — `/views/planning` 404 after redirect; decide reclassify served subdirs durable in v1 (smallest) or state the limitation | §1.7 (M4 note) |
| M6 | Merge-range pathspec: drop `-- .agents/` limiter (`-- .agents/ .ephemeral/`); specify index/untracked legs; allow `D` status; add `test_merge_range_with_ephemeral_first_segment_is_refused`; quote the 40-tracked-files trap | §3.4 (M6 section) |
| M7 | `git pull` refusal (fix line `git fetch origin latest && git merge --no-ff origin/latest`; ADD `:188` to the ceremony edit list) + settled-index scope (INERT in no-`.agents` checkouts; UNCONDITIONAL within such checkouts) | §3.4 (M7 section) + §7.7 |
| M8 | Classifier module API: public function names; `repo_root` PARAMETER (replacing module-level `REPO_ROOT`); control test `tracked_files` monkeypatch retarget (`:1311-1313`); keep TOKEN parts-assembled (`:148`); disclose pinned digest (`:156-158`) ships in code | §6 (M8 section) — **CLOSED (CG-2)**: the §6 body now carries the API. The landed lines are: "Public function names (moved into `daemon/services/credential_literal_scan.py`): `classify(text, *, shapes=PINNED_NET_SHAPES) -> list[Verdict]`; `find_occurrences(path, text) -> list[Occurrence]`; `scan_text(path, text) -> list[Verdict]`; `tracked_files(repo_root: Path) -> list[str]`; `scan_tree(repo_root: Path) -> TreeScan`; `password_candidates(text)`; `scan_tree_for_pinned_credentials(repo_root: Path) -> list[tuple]`; `ephemeral_files(repo_root: Path) -> list[str]` (NEW)" and "`repo_root` is a PARAMETER, not a module constant — the module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`) is derived from the TEST file's location and is unusable in daemon code" and "The control test's `tracked_files` monkeypatch retargets (`:1311-1313`) — the monkeypatch now patches the DAEMON module's `tracked_files` (imported by name)" and "TOKEN stays parts-assembled (`:148` — `TOKEN = "ensemble_" + "dev"`)" and "DISCLOSED: the pinned digest ships in code — `PINNED_CREDENTIAL_SHA256` (`:156-158`) is a sha256-set, not the secret; it moves into the daemon module verbatim" |

### Must-add → section

| Item | Landed in |
|---|---|
| `.gitignore` rule committed before T2.x — exit criterion | §3.5 (exit criterion) |
| `pending: true` in the §1.5 manifest schema | §1.5 (schema) |
| Kill-switch empty string — `"0"` ⇒ OFF; all else ⇒ ON + ERROR; name the boot read site; tripwire emits at `0` | §9.2 (empty-string row + parsing) |
| Patch (a) text — `executability=NOT_EXECUTABLE,` duplicates the kwarg; change ONLY guard/needs/provenance TEXT | §5.4 (PATCH (a) TEXT FIX note) |
| `_atomic_write_bytes` needs `mkdir(parents=True)` on a fresh mirror; `write_file(append=True)` COW seed rule | §2.3.2 (implementation requirements) |
| `CROSS_AGENT_PATH_RE` (`:239`, test `:609`) lacks an operational-path exclusion — widen BOTH regexes before any prompt edit | §10 (CROSS_AGENT_PATH_RE) |
| `byte_budget == 0` tripwire until the Emperor rules | §5.2 (`byte_budget == 0` tripwire) |
| Refusal text = "REFUSED … mv, do NOT rm" | §3.4 (architect §1.3 table) + §2.3.2 |
| F-21(b) sha pin → pin CONSTRUCTS, not shas | §10 (F-21(b)) |
| Shadow-by-NEWER tie-break → prefer mirror + `shadow_tie` log | §2.6.1 (tie ⇒ read M + log `shadow_tie`) |
| `gen_tool_usage_allowlists.py:12` is a docstring; `--out` required (`:369`, `:390-392`); committed snapshot (`stage.sh:506-509`) ⇒ EXEMPT | §6.5 (gen_tool_usage_allowlists row revised) |
| §3.4 "WARNING" paragraph vs table "REFUSE" reconcile | §3.4 (reconciliation paragraph) |
| Deliverable 8 — no single AFTER number | §8.6 (revised) |
| M5 kill-switch test name rename | §10 (M5) |

### Scope rulings (SE-1 to SE-4) → section

| Ruling | Landed in |
|---|---|
| SE-1: classifier + enumeration + giter pre-merge leg IN SCOPE; stage.sh CREDENTIAL sweep OUT (NAMED FOLLOW-UP); "zero stage.sh credential change" CONSISTENTLY; ONLY stage.sh change = lightweight `.ephemeral`-tracked exit-78 leg | §7.5A (SE-1) |
| SE-2: scoped as in M7(b) | §7.5A (SE-2) + §3.4 (M7) |
| SE-3: v1 = read-through shadow-by-NEWER + `.ephemeral` allowlist sibling-only + listing union + mirror sub-budget; v1.1 = walk-root union (Q-D), Q-I out of scope, marker sidecar | §7.5A (SE-3) |
| SE-4: in scope (deliverable 5) | §7.5A (SE-4) |

### Open-question rulings → section

| Ruling | Landed in |
|---|---|
| byte budget `[EMPEROR-DECISION]`: ship MEASURE-ONLY; Emperor asked ONCE the janitor can measure (OI-11); `[EMPEROR-DECISION, NEW]` (A3 write-time refusal) joins it | §11.1 (open-question rulings) + §6.4 |
| S1: verify registration verdict by READ in a fixture before Phase 5; override inert under measure-only | §5.3 (leg 5) + §11.1 |
| S2: accept liveness reuse (unmarked ⇒ never reclaimed) | §5.3 (leg 2) + §11.1 |
| S3: oldest-first ACCEPT; document `select_by_bytes` skips non-fitting entries (`:1586-1591`, `:1609`) | §5.3 (leg 3) + §11.1 |
| S4: append to `disk-events.json` — accept | §5.3 (events) + §11.1 |
| S5: measure proceeds with ownership UNKNOWN; exit 3 only for apply | §5.3 (leg 1) + §11.1 |
| S6: exit 3 — accept | §5.3 (exit codes) + §11.1 |
| S7: in-place edit, budget 0, land with the module (M2) | §5.4 + §11.1 |
| Q-A: extract `_scan_segments` into a SHARED MODULE before Phase 1 | §11.2 (Q-A) |
| Q-B: combine the executor-family sets, re-pin ONCE | §11.2 (Q-B) |
| Q-C: inert in no-`.agents` checkouts | §3.4 (M7) + §11.2 (Q-C) |
| Q-D: v1.1 | §2.6.3 + §11.2 (Q-D) |
| Q-I: out of scope | §11.2 (Q-I) |
| Release slot: resolved at push time, ≥ v0.32.28, never planned against a number | §7.6 + §8.1 |
| M4 (live_views): reclassify served subdirs durable in v1 (smallest fix) | §1.7 (M4 note) |
| M5 (kill-switch test name): rename + docstring | §10 (M5) |
| CROSS_AGENT_PATH_RE: widen both regexes before any prompt edit | §10 (CROSS_AGENT_PATH_RE) |

### Marker migration (final — the leader will grep)

| Retired marker | Replaced by |
|---|---|
| `[PENDING-ARCHITECTURE-VERDICT]` | "RULED (architect §1)" + pointer (§3.4) |
| `[PENDING-INTERFACE-CONFIRM]` | S1–S7 `[PENDING-SIBLING-CONFIRM]` |
| `[PENDING-CLASSIFICATION]` | first-manifest-review-candidates table (§1.7), ships `durable` + `pending: true`, no marker |
| `[PENDING-BASELINE-CEREMONY]` | the ONE sealed-prompt amendment ceremony (leader L7; §7.7) — resolved |
| `[PENDING-INVENTORY]` | historical only (the landed inventory resolved it; §4.6 carries the answers) |

**Remaining markers:** `[EMPEROR-DECISION]` ×2 (L3 byte budget + A3 write-time refusal); `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7); `[PENDING-REBASE]` — **CLEARED** (the fast-forward landed; every sibling anchor is re-anchored @6e27995e, §14.1). Historical mentions of retired markers appear only inside this migration table, the §12 reconciliation note, and the §15 fold record.

### M4 correction cascade (2026-12-05)

The inventory worker enumerated the served set and the code read confirms it: the `planning` live_views root is `project_scoped` at `.agents/shared/planning` with NO `required_rel_subpath` and NO `allowed_extensions` (`daemon/config.py:5594-5661`; `daemon/services/live_views.py:60-70` URL shape `/views/planning/<project_shortname>/<rel>`, `:1099-1100` dispatch, `:1141`, `:1205-1208`), so the **ENTIRE `.agents/shared/planning/` tree is served** — and with no `.ephemeral` fallback root in v1 (leader M4), **NOTHING under that served root may be redirected**. Folded:

- **§1.7** — revised the M4 note: the whole `shared/planning/**` subtree is DURABLE in v1; served surfaces are never redirected; no `.ephemeral` fallback root in v1; accepted cost stated with sources (planning evidence-like 749 files / 19.22 MiB + plan record 1,663 files / 48.90 MiB; pixels ~2.9 MiB is a sub-line; the leader's original estimate covered only the pixels subdirs). Cited `inventory.md` as the canonical class list — design.md carries the same list (the `evidence/*` → `evidence/**` glob fix — 74 nested files — is the load-bearing correction).
- **§1.5 schema** — `pending: true` already present; class patterns synced to inventory.md's canonical list.
- **§3.4 / §2.6** — no change needed beyond what was already folded (the `.ephemeral` read-through/listing union still applies to the non-planning classes).
- **§5.2/§5.4** — one sentence added: the janitor's per-subtree allocation covers `.ephemeral/` subtrees only; the planning tree never lands there.
- **§15** (renumbered from §14 — the review-cycle-1 fold) — this row. **The review-cycle-2 B-3 correction extends this cascade to §4.4, §4.5, §4.6, §11.1, §11.2, §12** — the M4 correction (the whole `shared/planning/**` subtree is DURABLE in v1; the served `planning` root decides) applies to those sections too, and each carries its own [CORRECTED iteration 002 — M4: `shared/planning/**` DURABLE in v1; served by the whole `planning` root].

### Open items not reconciled (carried, not hidden)

- The two architect open questions (§12) remain leader-level: the `add`-trigger scope (answered by L6: BOTH) and the giter pre-merge credential leg shape (answered by L7: prompt amendment). No unresolved conflict between architect and leader rulings was found.
- The `gen_tool_usage_allowlists.py:12` docstring exemption is a code-level fact, not a design decision; the §6.5 row is revised accordingly.
- The `byte_budget == 0` tripwire is a named follow-up until the Emperor rules; the measure-only interlock (architect §3.6) is the v1 enforcement.
