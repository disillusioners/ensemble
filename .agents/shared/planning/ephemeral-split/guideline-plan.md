# guideline-plan

> **Draft of the future `docs/guidelines/guideline-ephemeral-split.md`.** Planning artifact (filled draft, revision 4 — review cycle 1 fold). NOT yet the shipped guideline — the shipped file is written in Phase 3 (R7 step 3) at `docs/guidelines/guideline-ephemeral-split.md` per `docs/guidelines/TEMPLATE.md` (90 lines: copy → rename → fill every section IN ORDER; "a section with nothing to say says 'none' — it is never deleted"). This draft mirrors the template's ten sections verbatim and fills each from `design.md` (1,516 lines, M4-corrected), `decisions.md` (1,427 lines, §2L = review cycle 1 fold), `inventory.md` (538 lines — the canonical class list), `plan-overview.md`, `test-strategy.md`, `architecture-recommendation.md` (BINDING) and `plan-review.md` (the review artifact) at HEAD `6e27995e`.
>
> **Fold provenance:** revision 4 folds `plan-review.md` (576 lines — 🔴 CRITICAL GAPS, reviewer v2, council `agentic` + `coding`; the cycle-1/2/3 delta sections are appended: N-1…N-9 verified, D-1 carried) as adjudicated by `decisions.md` §2L. Items that landed in **other owners'** docs (M1, M2, M3, M5, M6, M7, M8, CG-3/BC-2 and the must-add items) are recorded as **CLOSED** in §9's table; items that landed in **these two files** are folded here.

**Status:** draft (planning artifact — revision 4, review cycle 1 fold 2026-12-05)
**Feature:** ephemeral-split — split project file-writing into a committed `.agents/` tree and an ephemeral `.ephemeral/` tree (two-layer manifest; write-time router + bash write-side instrument; commit-intent guard; anchored `.gitignore` backstop; credential-sweep enumeration extension + code-writer dispositions; measure-only janitor). Wave 1 = design + plan documents only; no code, no prompt edits.
**Audience:** operator / agent / both
**Date:** 2026-12-05

---

# guideline-ephemeral-split

**Status:** draft
**Feature:** ephemeral-split — new `.ephemeral/` at the project root mirroring `.agents/`, so bulk evidence (run output, logs, junit, coverage, scratch, raw assets) never reaches git; agents keep their path habits via a manifest-driven router.
**Audience:** operator / agent / both

---

## 1. Purpose & doctrine

The feature splits project file-writing into two trees — `.agents/` (committed) and `.ephemeral/` (git-ignored, mirrored agent-directory structure) — so that bulk artifacts never reach git and the diff shrinks, without changing the path strings agents already use.

The Emperor's words (verbatim):

> "currently agent write project file under '.agents' but lot of files/things actually not need to commited to git, they are ephemeral (example test artifact above, test result... is ephemeral). i want agents when working with project will split file writing to .agents (will commit to git) and new '.ephemeral' dir (with same agents dir structure like tester, planner...). This help sensitive info like password not write to git, the git is change smaller."

**Doctrine (R1):** REDIRECT, do not ask every agent to choose per write. An agent does not decide "is this result document ephemeral?" at write time — the manifest decides, and the agent's path string is rewritten silently at the two post-resolve write sites (`daemon/tools/filesystem.py:1978` and `:2458`). Path habits are preserved; the redirect is invisible to them.

**Doctrine (R1', superseding):** enforcement covers bash too. The filesystem router covers the 26 agents that hold `write_file`/`edit_file`; the other **13 have file tools DENIED and write via bash** (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper), and **3 deny bash as well** (maintenancer, project-manager, skill-keeper) and have **no file-write path at all** through the standard tools (`architecture-recommendation.md` F2). Bash therefore gets its own instrument: a **command-text tripwire** plus a **post-call reconciler** that relocates new/modified ephemeral-shaped files into `.ephemeral/` and reports `[ephemeral-reconciled] <orig> → <mirrored>` in the tool result (`design.md` §2.8–§2.9).

**Doctrine (R2', fail-safe):** UNMATCHED → DURABLE. An unknown artifact stays committed rather than vanishing — churn is recoverable; a lost artifact of record is not.

**Scope note (C1, confirmed twice):** the shared-context loader is UNAFFECTED. `list_context` / `read_context` read `{tempdir}/ensemble/context/<context_key>/` (`daemon/services/context_tools.py:24-40`), **not** `.agents/shared/` — so there is no `.ephemeral/shared/` loader question. The `shared/` mirror exists for **WRITES only**; the read-through and listing union live in the filesystem tools.

**ACCEPTED COST (M4, leader-ruled) — the served planning surface is never redirected.** The served planning surface is `/views/planning/<project_shortname>/<rel>`; it serves the **ENTIRE** `.agents/shared/planning/` tree — the `planning` live_views root is `project_scoped` at `.agents/shared/planning` with **NO `required_rel_subpath` and NO extension restriction** (`daemon/config.py:5594-5661`; `daemon/services/live_views.py:60-70`, `:1099-1100` dispatch, `:1141`, `:1205-1208`). With no `.ephemeral` fallback root in v1, **nothing under that served root may be redirected**: the whole `shared/planning/**` subtree is **DURABLE in v1**. The accepted cost is stated, not caveated: planning evidence-like subdirs **749 files / 19.22 MiB** + the plan record `*.md` **1,663 files / 48.90 MiB** stay committed — of which **~2.9 MiB** are pixels alone (the served root is the whole tree, so the cost is larger than the original pixels-only estimate). The other served surfaces follow the same rule: `/views/designer-artifact` serves `design/mockups`, `/views/video-artifact` serves `video/`.

**What the split does NOT do (M3, stated plainly).** The router and the guard classify **PATHS, not VALUES**. All three real historical exposures were durable-class files the split leaves committed (`inventory.md`: the dated result `.md` and the planning `*.md`). The split shrinks the diff and moves bulk out of git; **value-level protection comes from the credential sweep's runners** (the giter pre-merge leg and the pytest pack), which are required deliverables. The split alone does not stop the incident class — the write-time credential refusal stays deferred unless the Emperor rules otherwise (`[EMPEROR-DECISION]` #2).

**The ordering rule (architect mandate item #1, `design.md` §3.4):** **the commit-intent guard is the last line; the reconciler is the first; the prompt line is policy, not a mechanism.**

**The honest limit (R5), in a callout:**

> **`.ephemeral/` IS NOT A SECURITY BOUNDARY AGAINST LOCAL READERS — a password written there is still a password on disk. The split protects against GIT exposure and shrinks the diff; the real discipline is that the value is never written to a file at all.**

Named design owner: the ephemeral-split commission (leader) — planning dir `.agents/shared/planning/ephemeral-split/` (design.md, decisions.md, inventory.md, plan-overview.md, test-strategy.md, research-findings.md, architecture-recommendation.md, plan-review.md). Stated once.

## 2. States

**Kill-switch `ENSEMBLE_EPHEMERAL_REDIRECT` — the architect's three-row table (verbatim, `architecture-recommendation.md` §5 / `design.md` §9.2):**

| Value | Router | Tripwire | Reconciler | Gate | Loudness |
|---|---|---|---|---|---|
| absent / `"1"` | ON | ON | ON | **ENFORCING**; fix line = "the router maps it" | one INFO status line at startup |
| `"0"` | OFF | ON (trigger only) | OFF | **STILL ENFORCING** (same refusal set); fix line = manual `mkdir -p .ephemeral/<rest> && mv …` | **ERROR at startup** (`redirect=off, operator acknowledgement, gate=enforcing`); health field `ephemeral_redirect:"off"` on the status surface; per violation = refusal + journal row + WARNING |
| garbage (`yes`, `off`, `false`, ` 0`, `00`) | treated as **ON** | ON | ON | ENFORCING | ERROR at startup naming the literal; never silently parsed |

**The empty-string row (leader ruling 2026-12-05 — review must-add #3):**

| Value | Router | Tripwire | Reconciler | Gate | Loudness |
|---|---|---|---|---|---|
| `""` (empty) / whitespace-only | treated as **ON** | ON | ON | ENFORCING | **GARBAGE ⇒ ON + ERROR** (loud); the empty value is named in the startup ERROR — never silently parsed |

**Parsing, stated exactly (leader-ruled NO-STRIP, cycle 2):** the value is read **exact match on the RAW value** — exactly `"0"` ⇒ OFF (the gate stays ENFORCING + the startup ERROR still fires); **every other value** — including `" 0"`, `0.0`, `false`, `off`, `""` — ⇒ ON + ERROR (loud). **No value yields report-only** — every degradation row is REFUSE. (Fold 1 carried a whitespace-trimming phrasing; it is STRUCK: trimming whitespace would silently turn `" 0"` into `"0"` ⇒ OFF. No-strip is the stricter posture — a stray space yields ON + ERROR.)

**Boot read site:** the value is read **once at daemon start from the daemon PROCESS environment**. The bash tool-call `env` overlay is **NOT a channel** (the `ENSEMBLE_FENCED_TEST_CONTEXT` ambient-only precedent, `bash.py:1379-1387`) — an agent cannot flip it.

**What the tripwire emits at `"0"`:** trigger-only — the tripwire still fires on command shapes that can write under an ephemeral-class `.agents/` path, but **no reconcile runs**; the reconciler is OFF.

**Manifest layers (R2'):** daemon-shipped DEFAULT (inside the daemon binary — `daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION`) vs per-project override at `.agents/shared/ephemeral-manifest.yaml` (committed, reviewed, versioned). Project override wins; most-specific-wins within a layer; UNMATCHED → DURABLE. **A broken project layer does NOT fall back to the default:** the router routes nothing (all durable) and the gate REFUSES every anchored path it cannot classify, LOUDLY (daemon WARN once per root per process + a visible note on affected write results + the refusal names the manifest path and the parse error). Routing by a vocabulary the project did not choose is the "agent's files vanished" failure.

**Janitor:** MEASURE-ONLY until the Emperor rules the byte budget — `--apply` refuses while `byte_budget == 0` (the structural interlock). Removal is impossible in v1; the pass is **measurement only — NO `run-residue` event is emitted while measure-only** (an event is emitted only when the reclaimed delta > 0), and **every emitted event carries `bytes_total` EXPLICITLY** (the consumer defaults an absent `bytes_total` to 10 GiB — `disk_velocity.py:225` — against a ≈6.95 GiB trigger, so a record without the field would trip the floor).

## 3. EXACT enablement steps

The feature is **ON by default**; absence of the environment variable means ON. There is nothing to enable for the normal case.

- **Env key:** `ENSEMBLE_EPHEMERAL_REDIRECT`
  - **Prefix:** none (bare env var, read **once at daemon start** from the daemon PROCESS environment — the bash tool-call `env` overlay is NOT a channel, `bash.py:1379-1387`).
  - **Default:** ON. Absent or `"1"` ⇒ ON (redirect active; bash tripwire + reconciler active; gate enforcing). `"0"` ⇒ redirect + reconciler OFF, **gate STILL ENFORCING** (same refusal set), **louder** (ERROR at startup). Garbage (including `""`) ⇒ treated as ON with an ERROR naming the literal.
  - **Truth table (verbatim):** the four rows in §2 — absent/`"1"`, `"0"`, garbage, `""`.
  - **Read at:** boot time (process environment). A change requires a **daemon restart**. (Contrast: the **manifest** does not need a restart — its cache is invalidated by `(mtime, size)`.)
- **Restart requirement:** a change to the env key requires a daemon restart; a change to either manifest layer does not.
- **The TWO manifest layers, and how a project override is added:**
  - **Layer 1 — daemon-shipped default manifest:** ships inside the daemon binary (`daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION`); every project gets sensible behaviour with no per-project work beyond the one ignore line — which is also the activation switch (a checkout without `/.ephemeral/` in its root `.gitignore` gets NO redirect: status quo; the ignore line is read once per REPOSITORY ROOT per process — keyed and invalidated with the manifest cache by that root `.gitignore`'s `(mtime, size)`); zero `stage.sh` **CREDENTIAL** change (the only `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg — rule (s) at :148); version-locked to the interpreter that reads it.
  - **Layer 2 — per-project override:** `.agents/shared/ephemeral-manifest.yaml` (committed, reviewed, versioned with a `version` bump + a `review` block, self-excluded from routing). It may **add** classes, **reclassify** a daemon-default class (`class: durable` re-declaration of the same `id` keeps patterns + audit trail), or **narrow** a pattern; it may not **delete** a daemon-default class without an explicit `class: disabled` entry carrying `reason:` and `disabled_by:` (and the loader verifies no other effective pattern re-matches the disabled class's patterns with differing durability — else the disable is a lie). Loosening (→ ephemeral) requires a `regenerability_test` block (fail loud without it); tightening (→ durable) is free.
  - **Merge rule:** class-keyed overlay on `id` over ONE merged rule list; omitted fields inherit (field-wise inheritance); an unknown `id` adds a class; **omitting a default class leaves it in force — omission is never a disable.** Most-specific-wins within a layer (segments, then literal-prefix length; exact tie ⇒ project over default; a differing-durability tie inside one layer ⇒ fail loud). UNMATCHED → DURABLE in both layers.
  - **Version token:** every log/tool/gate line renders one token `manifest=default:<dv>+project:<pv>` (`project:none` when absent); `project_version` must be ≥ `default_version` on the MAJOR — lower ⇒ fail loud.
  - **A manifest error is a one-line revert, not a deployment.**
- **What NOT to do:**
  - Do NOT try to disable the gate via the environment — **the gate has no runtime break-glass.** The ONLY lawful reclassification is an explicit, reviewed manifest override at project level — never a runtime toggle. (`docs/guidelines/README.md:41-43` trigger.) The true escape hatch is disk-first: fix the manifest in the worktree, commit the fix.
  - Do NOT `rm` or discard evidence on a refusal — **relocate it with `mv`** to the named mirror. The giter's Close Gate G2 says "discard your own scratch", but evidence must move, not vanish; the refusal text says so explicitly.
  - Do NOT gitignore `.agents/**/RESULTS/` (or any broad `.agents/**` glob) — that recreates the silent-failure mode in the other direction. The `.gitignore:95-96` tight-leaf ruling is honored: only the anchored `/.ephemeral/` leaf is added.
  - Do NOT hand-write verdicts into `RESULTS/` by convention — the receipt is written BY INSTRUMENT; the manifest's `written_by_instrument` is a review surface, not the enforcement mechanism.
  - Do NOT commit through bash to bypass the guard — the bash seam (`daemon/tools/_git_commit_guard.py`) is the authoritative commit-time surface for the 13 bash-only writers **and** for the giter's own commits.
  - Do NOT write secrets into `.ephemeral/` believing they are safe — `.ephemeral/` is not a security boundary against local readers (R5).
  - Do NOT name `.ephemeral/` in a prompt before the prompt-section-reference-integrity regex is extended — `tests/unit/tools/test_prompt_section_reference_integrity.py:239` (`CROSS_AGENT_PATH_RE`) and the test at `:609` must BOTH be widened BEFORE any prompt names `.ephemeral/`. The regex extension is a **binding ordering constraint** (R3' arm #3) and lands in Phase 3 **before** any prompt note.
  - Do NOT hand-edit the sibling's policy constants without the doc — the four-file bump (doc frontmatter + `agents/ari/skill-set.yaml` `version` + `EXPECTED_POLICY_VERSION` + the guard's pinned budgets dict) goes together, or the drift tripwire silently stops guarding while the suite stays green.

### What this lane delivers vs what the prompt-versioning lane lands (CG-3 — leader-ruled)

**THIS LANE DELIVERS (four artefacts):**
1. **The regex widening** — BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`tests/unit/tools/test_prompt_section_reference_integrity.py:255`) and `CROSS_AGENT_PATH_RE` (`:239`) — the test at `:609` exercises the latter — widened BEFORE any prompt names `.ephemeral/`.
2. **The guideline text** — `docs/guidelines/guideline-ephemeral-split.md` (this draft is its source).
3. **The prompt-notes TEXT** — all 33 one-liners, exact and copy-pasteable (`prompt-notes.md` is the draft register).
4. **ONE ceremony REQUEST** whose edit list is exactly three items — addressed by **ANCHOR TEXT** (line numbers drift; the anchor text cannot) and applied **BOTTOM-UP** so earlier edits never shift later targets (order: Step 3 → G2 → the insertion):
   - **(1) `agents/giter/workflow.md` — Step 3** — the line reading **"Step 3: git pull origin latest"** → rewrite to `git fetch origin latest && git merge --no-ff origin/latest` (per M7(a)); *(today at `:188`)*
   - **(2) `agents/giter/workflow.md` — Close Gate G2 CLEAN** — the line reading **"commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`)"** → the new G2 wording (row 4 of `prompt-notes.md`); *(today at `:102`)*
   - **(3) `agents/giter/workflow.md` — the pre-merge credential obligation** — INSERTED at the quiescence slot, anchored on the line reading **"ORDER: quiescence … happens BEFORE the merge"** — run the pack `test/packs/credential_literal_scan_test.sh` in the lane tree BEFORE `merge --no-ff`; *(today at `:96` — an insertion, so it goes last)*

**THE PROMPT-VERSIONING LANE APPLIES (not this lane):** the `agents/**` edits themselves, the **baseline regeneration**, the **seal re-pin**, and the **DB approval** — the sealed tree refuses agent writes at `daemon/tools/filesystem.py:1985`/`:2466` via `daemon/tools/prompt_artifacts.py`. Registration patch (b) — the policy-doc row — is **NOT** in the ceremony; it rides the Emperor's budget bump (`[EMPEROR-DECISION]` #1).

**Consequence:** until the ceremony lands, the ceremony leg is a **VISIBLE-SKIP**, not a silent pass.

## 4. The rules that bite

| # | Wrong move | Silent consequence | Signal |
|---|---|---|---|
| 1 | Writing to canonical `.agents/tester/RESULTS/...` expecting it to stay tracked | The router rehomes the **bulk shapes** to `.ephemeral/tester/RESULTS/...`; the tracked tree is unchanged. Note the shape split: the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` is DURABLE and stays put; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**` are ephemeral | The `[ephemeral] … → …` result line (tool result) + the `ephemeral_redirect` log line |
| 2 | Editing a committed ephemeral-shaped file expecting the committed original to change | Copy-on-write: the committed original stays byte-identical; the edit lands on the mirror (seeded from the committed bytes at the redirect hook, before `check_write` and record capture) | The `[ephemeral]` result line (redirect field in the edit_file payload) |
| 3 | *(SUPERSEDED by (a) — bash is no longer a bare escape hatch; the bash lane now carries the tripwire + reconciler. Kept as the historical entry so the change is auditable.)* | — | — |
| 4 | Grepping/globbing for a file the agent just wrote under `.agents/` and finding nothing | `.ephemeral/` is a dot-dir; it is invisible to glob/grep unless allowlisted | The `[read surface]` footer in tool output; `WALK_ALLOWED_HIDDEN_DIRS` (`daemon/tools/filesystem.py:142`) gains the `.ephemeral` arm **contextually** (sibling of a `.agents` dir only) plus a mirror sub-budget, so an explicit `.ephemeral/…` glob finds it |
| 5 | Writing a password (or any secret) into `.ephemeral/` believing "ephemeral = safe" | The value is still on disk and readable by any local reader; the split only protects against GIT exposure | **None at write time** — the test-time credential sweep catches pinned shapes under `.ephemeral/` (enumeration extension) |
| 6 | Committing a stray ephemeral-shaped file under `.agents/` (NEW or MODIFIED) | The commit is REFUSED loudly — no silent pass, no skip | Loud refusal naming the path, the class, the manifest version, the mirror, and the fix |
| 7 | Turning the kill-switch OFF and expecting the gate to keep refusing | With the redirect off, every ephemeral-class write lands back under `.agents/`; the redirect + reconciler go off — but the **commit-intent guard stays enforcing** and gets **louder** (ERROR at startup, health field `ephemeral_redirect:"off"`, per-violation refusal + journal row + WARNING). No value yields report-only | **None** — there is NO downgrade: the gate STAYS ENFORCING for every value of the switch (no WARN mode, no report-only mode); the redirect + reconciler go off but the commit-intent guard stays enforcing and gets LOUDER (ERROR at startup, health field, per-violation refusal + journal row + WARNING); garbage (including `""`) is treated as ON with an ERROR naming the literal |
| 8 | Removing a worktree and expecting its `.ephemeral/` content to survive | `.ephemeral/` is per-checkout — the mirror root is the parent of the `.agents/` segment, so a worktree's `.ephemeral/` is lost with the worktree | **None — by design** (per-checkout is the point: no cross-contamination between lanes) |
| 9 | *(AMENDED by (c) — the separate `receipts/` path class is RETIRED. The "BY INSTRUMENT" rule survives: the receipt is written by the gate tooling, never hand-written by an agent.)* | — | — |
| **a** | Assuming a **bash** write (heredoc, `cat >`, `tee`, `sed -i`, a script) is redirected by the file router | The filesystem router never sees it — 13 agents have file tools denied and write only via bash (3 more have no write path at all). The bash lane's **tripwire** (pre-call, command text, the TRIGGER) + **reconciler** (post-call, working-tree delta) cover it, but the tripwire is best-effort: a novel one-liner or obscure shell construct can be missed | The `[ephemeral-reconciled] <orig> → <mirrored>  (class=…, manifest=…)` line in the bash tool result. **None** if the reconciler missed it too — then the commit-intent guard is the last line |
| **b** | Treating `agents/giter/workflow.md:102` (Close Gate G2) as harmless wording | That single line tells the giter to **commit `.agents/tester/RESULTS/*` at lane clearance** — it is why bulk reaches git. It is a SEALED, BASELINED prompt artifact, so changing it requires the baseline regeneration + seal re-pin ceremony | The giter's commit would be **REFUSED** by the commit-intent guard, naming path + class + destination |
| **c** | Embedding bulk output inside the durable dated report | A path router **cannot split a file** — the prose stays durable and the bulk stays inside it, committed. The rule: **bulk output → the run dir; the report links to it** | The report's link to the run dir; a report that inlines bulk instead of linking is a prompt-discipline violation caught by the review lane. Size-based demotion is a named follow-up, not v1 |
| **d** | Assuming an unknown path is ephemeral because the split's goal is to shrink the diff | **UNMATCHED → DURABLE** — the fail-safe. An unknown artifact stays committed rather than vanishing | **None — by design** (churn is recoverable; a lost artifact of record is not) |
| **e** | Expecting the daemon's own writers to follow the redirect | **ONE re-pointed + THREE exempt** (approver iteration 002, R-C5 — supersedes the review cycle 1 correction). RE-POINT to `.ephemeral/`: install-audit (`daemon/services/install_audit.py:53`, with `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233` re-pointed together — the install-audit.jsonl has been side-carred five times by lanes). EXEMPT: `scripts/gen_tool_usage_allowlists.py:12` (a **docstring example**; `--out` is REQUIRED at `:369`/`:390-392`; the committed snapshot `.agents/shared/planning/tool-usage-metrics-p1/allowlists.json` is read by `scripts/upgrade/stage.sh:506-509` and shipped as release payload); `daemon/checkpoint_metrics.py:420` (`tool-categories.json` — durable by necessity; missing ⇒ every category folds into the reserved bucket; `stage.sh` reads it committed at `:506`/`:558`); `daemon/services/tool_usage_digest.py:55/:104` — **ALREADY-EPHEMERAL-BY-IGNORE** (default output `.agents/shared/planning/tool-usage-metrics-p1/digests/` = the leaf `.gitignore:96` ignores; `git check-ignore -v` confirms; 0 tracked under `digests/`; the stage leg reads the committed `allowlists.json`/`tool-weights.json`, not the digests; env override `ENSEMBLE_TOOL_USAGE_DIGEST_ROOT` can relocate — the exemption is for the default location) | The re-pointed artifact lands under `.ephemeral/`; the three exempt artifacts stay in `.agents/shared/` (the digest needs NO code change at the default location) |
| **f** | Expecting a skill to be loadable from `.ephemeral/` | The project-skill loader's containment refuses anything outside `realpath(root)/.agents` — `.ephemeral/` skills are **REJECTED, not missed**. This is a **deliberate** v1 decision (skills are durable artifacts of record), and the refusal must be explicit and tested, not an accident of the path check | A fail-loud `path_escape` from the loader |
| **g** | Naming `.ephemeral/` in a prompt before the prompt-section-reference-integrity regex is extended | The integrity check FAILS on any prompt naming `.ephemeral/...` — the split's own documentation would go RED. The regex extension is a **binding ordering constraint** (R3' arm #3) and must widen **BOTH** `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239` — the test at `:609` exercises it) | A hard FAIL from `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273` |
| **h** | Expecting a worktree's `.ephemeral/` to survive the Close Gate | `.ephemeral/` is **per-checkout**: a worktree's copy dies with the worktree at Close Gate (`git worktree remove`). The janitor's real target is **long-lived roots**, not worktrees | **None — by design** |
| **i** | Assuming the split is live because the code is merged | The daemon change lands in the write path of the shipped tools; it only takes effect **at a release**. The stage-only release is the FINAL phase; there is **no promote** | **None** — the stage is inert by construction; the Emperor's nonce ceremony is a separate act |
| **j** | `git add -A && git commit` in ONE command | The pre-spawn check sees the index BEFORE the same command line's `git add` runs (only non-ignored untracked are visible); the leak passes the gate | **REFUSED** — "stage in a separate call" (the settled-index rule) |
| **k** | `git merge --no-ff` / `cherry-pick` / `revert` / `rebase` / `pull` / `am` (the giter's landing path) | No `commit` token in the command — the original trigger was blind to these; the incoming range reaches `origin` with no prevention | The incoming range `git diff --name-status HEAD...<rev> -- .agents/ .ephemeral/` is classified (the `-- .agents/` limiter is DROPPED so `.ephemeral/**` is visible at the pre-origin point); a durable-only range proceeds; an unresolvable operand ⇒ fail-closed |
| **l** | Force-adding a `.ephemeral/**` path (`git add -f .ephemeral/x`) | The manifest defaults UNMATCHED → DURABLE, so `.ephemeral/**` would pass as "durable" — a **classifier inversion** that lets a force-add hide behind "unmatched ⇒ durable" | **REFUSED regardless of classification** — the manifest-independent hard rule: first path segment `.ephemeral` ⇒ refuse (hole #25) |
| **m** | Assuming one seam covers every writer | Four seams, not one: `bash` (string + argv forms), `proc_run` (must be wired fail-CLOSED — the N9 import-error fail-open must not propagate), `service_start` (detached, survives the daemon — no command guard today), `doc_commit_service` (daemon-internal git via `subprocess.run(shell=False)` — invisible to the bash seam) | A write/commit through ANY of them is guarded; `doc_commit_service`'s `DOC_PATH_DENYLIST` gains `.ephemeral/` for defense in depth |
| **n** | On a refusal, running `rm`/discard instead of relocating | The giter's Close Gate G2 says "discard your own scratch"; without the explicit rule, evidence gets destroyed instead of moved | The refusal says **"REFUSED … do NOT `rm`/discard — relocate with `mv`"**; the giter's G2 prompt amendment says the same |
| **o** | Expecting a stale mirror to shadow a freshly-pulled committed file | Shadow-by-presence (the old D-6 rule) would let a stale `.ephemeral/` copy shadow a `git pull` rewrite of the committed file | Shadow by **NEWER** (`st_mtime_ns`): M newer ⇒ read M; C newer ⇒ read C (the committed copy wins); **tie ⇒ read M + log `shadow_tie`**. Header lines: `[ephemeral shadow of <committed>]` / `[committed copy is newer than <mirror>; mirror ignored]` |
| **p** | Expecting `.ephemeral/` to be walkable anywhere | A flat allowlist would let `<checkout>/src/.ephemeral` be walked; the walk guard's near-misses (`.ephemeral-x`, `.ephemerals`) would also slip through | `.ephemeral` is traversable **only as the sibling of a `.agents` directory** (`(current / ".agents").is_dir()`); exact-name matching preserved; plus a **mirror sub-budget** (files + bytes) with its own `stopped_reason` (`ephemeral_budget`) so the mirror cannot starve the committed tree of the 10,000-candidate cap |
| **q** | Expecting the janitor to reclaim residue before the Emperor rules | With `byte_budget == 0`, the sibling's semantics select EVERYTHING as over budget; one guard failure would then be a deletion | `--apply` **refuses (rc=2) while `byte_budget == 0`** — v1 ships **MEASURE-ONLY**; removal is gated on the Emperor's byte-budget ruling (`[EMPEROR-DECISION]` #1) |
| **r** | Assuming the credential sweep runs in the release lane | Nothing today runs it: no CI, no pre-commit, no hook runner, no `stage.sh` leg; the ONLY runner is the pack `test/packs/credential_literal_scan_test.sh` (~54 s) | The extension lands in a daemon module (`daemon/services/credential_literal_scan.py`) so a runtime consumer can call it. **SE-1, one voice (cycle 2): the giter pre-merge leg + the pytest pack are the v1 runners; the stage-time credential sweep is a NAMED FOLLOW-UP; the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg.** Long-lived roots are scanned only when someone runs the pack there. Cross-lane dependency: the giter pre-merge leg rides the Phase-3 prompt-versioning ceremony (CG-3). FALLBACK: if that ceremony has not landed when this lane merges, the giter runs the pre-merge credential leg MANUALLY under the leader's dispatch (script invocation), and the release brief names the dependency. |
| **s** | Expecting the git hook to cover v1 | Option B (`core.hooksPath` + `.githooks/`) is **deferred to v2** (leader Q-G) — it is a new infra class with a bootstrap obligation, even though one `core.hooksPath` line covers all 64 worktrees | Out-of-daemon commits (operator terminals, spawned scripts, subprocesses outside the bash tool) are a **named residual** until v2; the daemon-side guard + the lightweight `.ephemeral`-tracked exit-78 leg (the ONLY `stage.sh` change in this lane) are the v1 answer — the stage-time credential sweep is a NAMED FOLLOW-UP (SE-1) |
| **t** | Running `git pull` in a checkout that carries a project `.agents/`/`.ephemeral/` root | A pull is a fetch+merge with an **unknowable pre-state** — the merge-family range check has no deterministic operand to classify, and the giter's sealed Step 3 (`agents/giter/workflow.md:188`) runs `git pull origin latest` on every landing | **REFUSED**, with the fix line **`git fetch origin latest && git merge --no-ff origin/latest`** — the `fetch` provides the `refs/remotes/origin/latest` the range check needs, deterministically, and the fetch+merge form is already the house landing pattern. The giter's Step 3 is rewritten to that form in the ONE ceremony |
| **u** | Assuming the settled-index rule applies to every repository on the host | A fail-closed refuse in repos **without** `.agents/` would break every other project's commits | The guard is **ACTIVE ONLY in checkouts with a project `.agents/` or `.ephemeral/` root at the repo root**; **INERT elsewhere** (Q-C resolved: inert, documented). **Within such checkouts the settled-index check is UNCONDITIONAL on index content** — not limited to `-A`/`.`/literal pathspecs |
| **v** | Expecting a planning screenshot to be reachable after it is redirected | The served planning surface (`/views/planning/<project_shortname>/<rel>`) serves the **ENTIRE** `.agents/shared/planning/` tree with **NO `required_rel_subpath` and NO extension restriction** (`daemon/config.py:5594-5661`; `daemon/services/live_views.py:60-70`); there is **NO `.ephemeral` fallback root in v1** — so a redirected screenshot would 404 | Nothing at runtime — the prevention is that the whole `shared/planning/**` subtree is **DURABLE in v1**. **Accepted cost:** 749 files / 19.22 MiB (planning evidence-like) + 1,663 files / 48.90 MiB (plan `*.md` record) stay committed, of which ~2.9 MiB are pixels |

## 5. Verification & probe

How to PROVE the feature works in its current state. A skipped probe is an open risk, not a pass.

**Standing leg (L2) — every gate run and every stage:** `git ls-files -- .ephemeral` MUST be empty. Precedent: 40 tracked files under `test-results/` despite `.gitignore:68` (F5). An ignore rule neither untracks nor prevents a later `-f`; L2 is therefore a STANDING leg, never a one-time Phase-1 proof. The gate must refuse ANY `.ephemeral/` path in the delta regardless of manifest classification (hole #25).

**BEFORE — the corrected measurement basis (R8').** Use the SHA, not HEAD (HEAD moves). Present BOTH readings with both timestamps; the gap is a finding — do not average it.

| Metric | Brief (older reading, at `bf4bfde6e`, 2026-11-14) | **Tip (at `5a4fc688b`, 2026-12-05 — USE THIS)** |
|---|---|---|
| Whole tree | 15,921 files / 318.54 MiB | **18,110 files / 370.24 MiB** |
| `.agents/` | 5,756 files / 143.60 MiB (45% of tracked bytes) | **7,274 files / 179.60 MiB (48.5% of tracked bytes)** |
| Growth between | — | 2,224 commits added 1,518 files / ≈36.0 MiB under `.agents/`, **ZERO deletions** (≈72 files / ≈1.7 MiB per day) |
| Ephemeral-candidate | ≈3,900 files / ≈115 MiB (≈36% of tracked tree) | **≈3,775 files / ≈113 MiB = 52% of `.agents/` files, 63% of its bytes** |

**Non-reproducible rows — report the gap, do not assert a baseline the repo cannot reproduce:** the brief's `evidence/ 1,329 / 57.36 MiB` row does not reproduce under three counting rules (substring 1,145→1,183; exact dir segment 661→664; dir-segment-contains 1,105→1,131); the brief's `.log 698 / 22.74` counting rule is unknown. Keep those numbers labelled as the brief's. **There is no single AFTER number** — the tracked tree is unchanged by construction; the proof is behavioural (deliverable 8's limitation, stated here rather than implied).

```bash
# total tracked tree at 5a4fc688b
git -C /home/nea/ensemble-src ls-tree -r -l 5a4fc688b54dd9adebd01a70de97093083e27fbe \
  | awk '{s+=$4; n++} END {printf "%d files  %d bytes  (%.2f MiB)\n", n, s, s/1048576}'
# the .agents/ share
git -C /home/nea/ensemble-src ls-tree -r -l 5a4fc688b54dd9adebd01a70de97093083e27fbe -- .agents/ \
  | awk '{s+=$4; n++} END {printf "%d files  %d bytes  (%.2f MiB)\n", n, s, s/1048576}'
```

**AFTER (behavioural receipts — there is no rewrite, so the proof is a set of receipts):**

```bash
# R1 — redirect fires (tool result carries this line):
#   [ephemeral] .agents/tester/RESULTS/<name>.md → .ephemeral/tester/RESULTS/<name>.md
#   (class=tester-results, manifest=1.0.0)
ls -l .ephemeral/tester/RESULTS/<name>.md          # the bytes are there
cat .agents/tester/RESULTS/<name>.md               # read-through returns the SAME bytes (shadow)

# R1' — bash reconciler fires (tool result carries this line):
#   [ephemeral-reconciled] .agents/tester/RESULTS/raw/<name>.txt → .ephemeral/tester/RESULTS/raw/<name>.txt

# Shadow-by-NEWER header lines (read_file):
#   File: <mirror> (<n> lines total) [ephemeral shadow of <committed>]
#   [committed copy is newer than <mirror>; mirror ignored]
#   (tie) => the MIRROR is read + a `shadow_tie` log line is written

# R3(a) — standing L2 leg (every gate run + every stage):
git ls-files -- .ephemeral                        # MUST be empty

# R3(b) — nothing under .ephemeral/ shows up as a change:
git status --porcelain | grep '\.ephemeral/'      # MUST be empty

# R3(c) — the rule that keeps it that way, named:
git check-ignore -v .ephemeral/<probe>            # MUST name the anchored rule /.ephemeral/

# R3(d) — the commit diff excludes bulk result files (NEW writes only, after a promote):
git show --stat <commit-sha> | grep -c '\.agents/.*RESULTS/'   # MUST be 0 for a bulk-only commit

# R3(e) — the stray-write gate fires (seeded violation refused):
#   FAIL: ephemeral-shaped file under the committed tree.
#     path: .agents/tester/RESULTS/raw/<name>.txt ...

# Settled-index refusal (holes 1/2/6/7): stage in the SAME command as the commit → REFUSED
# Merge-range refusal (hole 9): a commit-producing verb carrying an ephemeral-class path in the incoming range → REFUSED
# .ephemeral hard rule (hole 25): git add -f .ephemeral/x && commit → REFUSED
# Pull refusal (M7(a)): `git pull` in a checkout carrying a project .agents//.ephemeral/ root → REFUSED
#   with the fix line `git fetch origin latest && git merge --no-ff origin/latest`
# Settled-index scope (M7(b)): the same command OUTSIDE a checkout with a project .agents//.ephemeral/ root → INERT
```

**Canary (L3):** write `.ephemeral/canary/probe.txt`, run `git status --porcelain`, assert zero entries whose path starts with `.ephemeral/`, then remove **that one file** (scoped delete of the canary only — never `rm -rf`, never a directory sweep).

**Gate non-vacuity (L7):** seed a canary stray file under `.agents/tester/RESULTS/` → the gate must go RED and name the path; remove the canary (scoped) → GREEN. A gate that has never gone RED is not a gate.

**Commit-intent guard:** seed a staged ephemeral-class path and attempt a `git commit` through the bash seam → RED, naming path + class + correct destination; and confirm the guard is **INERT** for correctly-routed files (a file already relocated to `.ephemeral/` must not trigger it).

**Kill-switch probes:** startup ERROR line when `ENSEMBLE_EPHEMERAL_REDIRECT=0` (`redirect=off, operator acknowledgement, gate=enforcing`); health field `ephemeral_redirect:"off"` on the status surface; garbage values (`yes`, `off`, `false`, ` 0`, `00`, `""`) produce an ERROR naming the literal; absent/`"1"` produces one INFO status line. **Every value leaves the gate ENFORCING** — no value yields report-only.

**Measure-only receipt:** `--apply` refuses (rc=2) while `byte_budget == 0`; dry-run produces path, bytes, class, owner lane, age (+btime/mtime provenance), tap seen, verdict, `blockers[]`, `unknowns[]`, `notes[]`, class header, summary.

**The giter brief's own checks (A5 / §8 — the stage leg is a brief, not code):** the release slot is resolved **at push time** (never `v0.32.26`/`v0.32.27` — both taken; resolve at ≥ `v0.32.28`, never planned against a number); the tag is verified absent immediately before creation; the tag is annotated with an explicit refspec (**never `--tags`**); **never force-push**; **NO promote**. The stage succeeds and nothing is flipped — staging never flips `current`.

**What an unrun check means:** a skipped probe is an open risk, not a pass. The stray-write gate is the layer that *refuses*; removing it returns the tree to today's behaviour, so every probe above must be green before the lane is relied upon.

## 6. Evidence discipline

What the feature's operation leaves behind and where:

- **Tool result line (every redirected write):** `[ephemeral] <original> → <target>  (class=<class_id>, manifest=<version>)` (write_file returns a string; edit_file carries it as a `redirect` field in the payload).
- **Bash reconciler line (every relocated bash write):** `[ephemeral-reconciled] <original> → <mirror>` — the tool result names every relocation, so the agent and a human reading the transcript can audit it.
- **Daemon log (one INFO line per redirected write, in the journal style of `daemon/tools/filesystem.py:1070-1082`):** `ephemeral_redirect agent=<agent_id> tool=<write_file|edit_file> original=<relpath> target=<relpath> class=<class_id> manifest_version=<version>`. No file **content** is logged; relative paths are operational necessity.
- **Stray-write gate refusal (exact text):** `FAIL: ephemeral-shaped file under the committed tree.` naming `path`, `class`, `manifest_version`, `mirror`, and `fix`. It never echoes file content and never says "skipping".
- **Commit-intent guard refusal:** the offending path + class + the correct destination; no content echoed; **REFUSED**, not a warning; fail-closed (no "cannot verify ⇒ allow"). The refusal text says **"REFUSED … do NOT `rm`/discard — relocate with `mv`"**; when the redirect is OFF the fix line is the manual `mkdir -p .ephemeral/<rest> && mv …`.
- **Kill-switch state:** visible as the env var `ENSEMBLE_EPHEMERAL_REDIRECT` in the daemon's environment. **With it OFF, the gate STAYS ENFORCING — each refusal is journalled, and the startup ERROR line plus the health field `ephemeral_redirect:"off"` make the state visible. There is no downgrade, no WARN mode, no report-only mode.** The manifest version is carried in every log line and gate message, so a verdict is attributable to the vocabulary that produced it.
- **The durable receipt class IS the direct dated report (A-1 / A6):** `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (1,071 files / 10.56 MiB of gate verdicts). **No new receipt path class is created.** The manifest splits `RESULTS/` **by shape**: direct `*.md` → durable; `raw/**`, `assets/**`, `evidence/**`, `<dated-run-dir>/**`, and `*.{py,txt,png,json,sh}` → ephemeral. The receipt is written **BY INSTRUMENT**; an agent never hand-writes a verdict into `RESULTS/`. Where a verdict needs bulk, the bulk goes under the run dir and **the report links to it** — a path router cannot split a file.
- **Doc-parity tripwire (architect):** `tests/unit/test_ephemeral_default_manifest_doc_parity.py` — parses `DEFAULT_MANIFEST_YAML` with the SAME loader; extracts the fenced ```yaml block from this shipped guideline anchored by `# ephemeral-default-classes-v1`; asserts id SETS equal, (id → durability) MAPS equal, doc version == `DEFAULT_MANIFEST_VERSION`, every id has a one-line description. Patterns are NOT restated in the doc (they are pinned BEHAVIOURALLY by the router's classification tests). Mutation-proof: the pack must go RED on a seeded doc row the manifest lacks.
- **What is deliberately NOT recorded:** secret values — never. Content-free provenance (ids/hashes/scores) only. The redactor boundary in `daemon/_redact.py` remains the runtime redactor and is a distinct system from the file scanner.
- **Router-OFF path (no redirect — the gate still refuses):** if the router is OFF, writes land where the agent wrote them (today's behaviour) **and the gate STILL REFUSES every ephemeral-class write** — **STILL ENFORCING** (ERROR at startup; health field `ephemeral_redirect:"off"`; per violation = refusal + journal row + the design's WARNING-level log line — a log level accompanying the refusal, never a mode). There is **NO** "nothing happened" path for ephemeral-class writes. The only true no-op is the manifest-missing/unparseable case, where the redirect is a no-op while the gate refuses (fail-closed per `design.md:425`: refuses when the index contains any path under `.agents/`; otherwise proceeds with a WARNING-level notice — an SE-2 scope fact, not a switch mode). If `.ephemeral/` has no content, `git ls-files -- .ephemeral` is empty and `git status --porcelain | grep '\.ephemeral/'` is empty — that is the healthy inert state, not a failure.

## 7. Rollback

- **Kill-switch first:** set `ENSEMBLE_EPHEMERAL_REDIRECT=0` in the daemon's environment and **restart the daemon**. The redirect and the bash write-side become pass-throughs (no code revert, no data migration). Files already relocated into `.ephemeral/` **stay there and remain readable** (read-through prefers the mirror; the mirror is simply a shadow of nothing when the router is off). The commit-intent guard **stays enforcing** — the tree is never left unguarded by the kill-switch; with it off the gate gets **louder**, not quieter.
- **Revert second (code):** unregister the pack; remove the bash-seam wiring; the `.gitignore` rule may stay (an ignored directory with no content is inert); the manifest may stay (inert without the router). The gate is the only layer that *refuses*; removing it returns the tree to today's behaviour.
- **Data:** no data migration in either direction. The existing 7,274 `.agents/` files (179.60 MiB at the tip) do not move; new writes only are redirected. No history rewrite, no credential-history purge (separate pending decision), no repo-root legacy `RESULTS/` migration (out of scope, A4).
- **Migration delta:** zero tables, zero columns, zero migrations for this feature (the credential-sweep extension is test-time only; the janitor is a maintenance script).
- **Prompt/doc rollback:** revert the one-line notes through the prompt-versioning lane (a DB-versioned, human-session-approved change) and re-run the sealed-baseline ceremony.

## 8. First real use

**Has not happened yet** — the lane must not be relied upon until it does. The unit-level contract (redirect fires, read-through, listing union, walker allowlist, bash tripwire + reconciler, kill-switch default ON, gate refuses on a seeded violation, commit guard inert on correctly-routed files, shadow-by-newer, settled-index and merge-range refusals, the `pull` refusal) is covered by `test-strategy.md`; the live exercise — a real agent session writing `.agents/tester/RESULTS/...` through BOTH the filesystem tools and bash, and reading it back through the redirect on a live daemon — is still owed. Steady-state diff shrinkage is an ESTIMATE (labelled), not a measured result. And per A5, **the split is not live before a promote** — a staged release is inert by construction.

## 9. Status

**Draft** — 2026-12-05. Ratifier pending (approver). Honest gap line:

- `[EMPEROR-DECISION]` ×2 — (1) the byte budget for the `ephemeral-dir` class (the activation switch for janitor removal; the four-file policy bump rides on it; the question is asked ONCE the janitor can measure — OI-11 makes it unmeetable before then); (2) whether the **A3 write-time credential refusal** enters scope — the recommendation is to stay DEFERRED, and the Emperor is told plainly that the split alone does not stop the incident class (its precondition — the classifier module move — IS met by this lane).
- `[PENDING-SIBLING-CONFIRM]` ×7 (S1–S7) — the sibling's D4 protect-class vocabulary, how a class with sub-units is represented in the sibling's `BudgetEntry` table, the per-subtree allocation rule, the census reader for a maintenance module, the marker-sidecar write (router-owned, scoped to v1.1), the registration override shape (local, six conditions), and the `select_by_bytes` ordering (oldest-first over the returned set). The sibling's registration is an **in-place EDIT of the reserved `ephemeral-dir` row**, landed with the module (M2's atomic landing).
- **v1.1 follow-up (CG-5, council-synthesized line):** "v1.1: a **confined `.ephemeral` served root** — an `.ephemeral` fallback under the `planning` live_views root, project-scoped, serving only the mirror subtree behind its own passcode lane, never exposing ephemeral content publicly — recovers the 19.22 MiB planning-evidence cost. Deferred in v1 because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral — potentially secret-bearing — content behind the public passcode lane. Owner: leader/architect."
- **The review's must-fix items — ALL CLOSED** (each verified closed on disk at this fold; landing = file + section):

| Item | The gap as filed | Where it landed | Status |
|---|---|---|---|
| **M1** | plan-overview T2.1 said "Implement the router in `_resolve_within_workdir`" — the shared resolver | `plan-overview.md:114` — T2.1 **REWRITTEN (M1)**: post-resolve hooks at the two WRITE call sites (`:1978→:1985`, `:2458→:2466`), BEFORE `check_write`; the resolver stays RESOLUTION-ONLY | **CLOSED** |
| **M2** | plan-overview T5.4 deferred the executor-family declarations to merge-second ⇒ the strict census would go RED | `plan-overview.md:156` — T5.4 lands the census/registration edits (a)+(c) **ATOMICALLY with the module in-branch** ((b) is NOT in the ceremony — it rides the Emperor's budget bump); `plan-overview.md:393` — Phase 5/6 exit criterion states it (never scope the census test to skip undeclared files) | **CLOSED** |
| **M3** | plan-overview §2(c) overclaimed outcome (c) — the split classifies PATHS, not VALUES | `plan-overview.md:19` — §2(c) **HONESTLY reworded (M3)**: all three real exposures are durable-class; value protection = the credential sweep's runners (a required deliverable, T4.3); the diff-shrink comes from the non-planning ephemeral shapes | **CLOSED** |
| **M4** | `/views/planning` serves the whole planning tree; redirecting it 404s the screenshots | `plan-overview.md:19` + `:114` — the M4 cost carried in §2(c) and T2.1 (the whole `shared/planning/**` subtree DURABLE in v1; no `.ephemeral` fallback root) | **CLOSED** |
| **M5** | The kill-switch test name read as the struck defect | `test-strategy.md:270` — renamed to `test_no_value_of_switch_yields_report_only_gate`, docstring "for every value the gate is ENFORCING"; `:129` (the M5 row), `:510`/`:514` (M-KILL-1', M-GUARD-3) | **CLOSED** |
| **M6** | The merge-range pathspec `-- .agents/` can never return `.ephemeral/**` | `test-strategy.md:157`/`:158` — the limiter DROPPED (`-- .agents/ .ephemeral/`) + the new test `test_merge_range_with_ephemeral_first_segment_is_refused`; `V-43` (`:57`); `:130` (M6 row) | **CLOSED** |
| **M7** | `git pull` in the giter's sealed Step 3 + the settled-index scope unstated | `test-strategy.md:164` (`TestGitPullAndScope` — pull refused in a project checkout with the fetch+merge fix line; inert without a project root; unconditional within); `:131` (M7 row, M-PULL-1); the ceremony edit list gains `workflow.md:188` | **CLOSED** |
| **M8** | The classifier module API was unspecified (`repo_root`, the monkeypatch retarget, public names) | **RE-CLOSED in cycle 2 — the earlier certification's "T4.1/T4.2 carry the API" was FALSE at fold-1 time** (the review verified it: `plan-overview.md:142` then named the RETIRED `REPO_ROOT/.ephemeral` rglob and none of the five API items). It is TRUE NOW: `plan-overview.md:142` (T4.1, N-1 parameterised) carries the `repo_root` ARGUMENT replacing the module-level `REPO_ROOT` (`tests/unit/test_credential_literal_scan.py:138`, location-derived today) with the move to `daemon/services/credential_literal_scan.py`, and `:143` (T4.2) carries the API facts (monkeypatch retarget `:1311-1313`; TOKEN parts-assembled `:148`; the pinned digest `:156-158` now ships in code, disclosed). Supporting: `test-strategy.md:56` (V-42), `:132`, `:405` (`test_module_exposes_the_public_function_names`) | **CLOSED** (as of this fold; quote-verified at `plan-overview.md:142`) |
| **CG-3 / BC-2** | Phase-3 prompt-edit ownership unresolved on the text | `test-strategy.md:133` — BC-2 is a **VISIBLE-SKIP until the ceremony lands**; the ownership split is stated in this file §3 and in `prompt-notes.md`'s header; `plan-overview.md` T3.1/T3.2/T3.3 carry the two deliverable sets | **CLOSED** |
| **must-add #5** | The patch (a) diff text duplicated the `executability` kwarg (SyntaxError as written); `needs` cited the row's own guard | **RE-CLOSED in cycle 2 — the earlier CLOSED certification (fold 1) was PREMATURE:** at fold-1 time `design.md:672` was still a `+` line adding the duplicate kwarg and `needs` cited the row's own guard (`:391-392`). The design worker has NOW fixed it: `design.md:674` shows `executability=NOT_EXECUTABLE,` as a **CONTEXT line (no `+`)** — the field already exists at `disk_class_budget.py:394` and the edit preserves it — and `design.md:685` re-points `needs` to the sibling's real unruled-class precedent, **`disk_class_budget.py:421-422`**. The fix text (change ONLY `guard`/`needs`/`provenance`; preserve `class_key`, `measured_bytes=None`, `byte_budget=0`, `executability`) landed at `design.md:661` | **CLOSED** (as of this fold; quote-verified at the two pasted lines) |
| **must-add #12** | V-13 vs F-17 — test-strategy said "the sibling's modules are absent on our base" while V-13 said they are present | `test-strategy.md:535` — **F-17 reconciled with V-13** (the fast-forward landed; at `6e27995e` the modules are PRESENT ⇒ the sibling-facing legs are enforceable); `:32` (V-13 CHANGED at the rebase) | **CLOSED** |
| **must-add #17** | design §6.5's `gen_tool_usage_allowlists` row contradicted its own disposition row | `design.md` §6.5 — the table row now reads **EXEMPT (durable by necessity)** (a docstring example; `--out` REQUIRED at `:369`/`:390-392`; the committed snapshot read by `stage.sh:506-509` and shipped as release payload); the canonical **ONE re-pointed + THREE exempt** count is carried by `design.md` §6.5, `plan-overview.md` `:38`/`:122`/`:124`/`:289` and `test-strategy.md` (V-40, §2.13); `decisions.md` (R5' + §2L row 17 + the C-5 stamps + §2P) now ALSO carries the ONE re-pointed + THREE exempt count (approver iteration 002) | **CLOSED** |

- **The remaining items are CLOSED AS OF THIS FOLD** — not earlier. Fold 1's blanket "no remaining OPEN items" inherited a false claim: must-add #5 was still OPEN at that time (the patch (a) diff was the defect), and the M8 certification's "T4.1/T4.2 carry the API" was false. Both are re-closed above on pasted lines verified at this fold (`design.md:674`/`:685`; `plan-overview.md:142`). The live slots remain exactly: the two `[EMPEROR-DECISION]` items and the seven `[PENDING-SIBLING-CONFIRM]` rows above, plus the Phase-3 ceremony itself (a human-session act, not a doc gap).
- **CG-3 — settled by the leader; the ownership split is stated in §3** and in `prompt-notes.md`'s header: this lane delivers the regex widening + the guideline text + the prompt-notes TEXT + ONE ceremony REQUEST (3-item edit list); the prompt-versioning lane applies the `agents/**` edits, the baseline regeneration, the seal re-pin and the DB approval.
- The credential sweep catches the VALUE (dev token / pinned digests) but not an arbitrary live DSN — that would be a new detector, out of scope for v1 (A3, named follow-up whose first task is moving the classifier out of the test module).
- No daemon-side write-time credential detector in v1 (A3 — DEFERRED, with its precondition stated).

## 10. Source-of-truth pointers

- **Runbook:** none yet. Propose `docs/runbooks/ephemeral-split.md` as a Phase 3 item (or say none) — the guideline points at the runbook; the runbook walks the procedure. The stage leg's procedure is the **giter brief** (`design.md` §7.6 / architecture-recommendation.md §8), not a runbook yet.
- **Planning dir:** `.agents/shared/planning/ephemeral-split/` — `design.md` (design of record, 1,516 lines, M4-corrected), `decisions.md` (ruling ledger R1–R8 + the leader fold §2B–§2E + the architect fold §2G–§2K + the review fold §2L + the iteration-002 fold §2P — 1,427 lines), `inventory.md` (538 lines — the wanderer's verbatim report + the canonical class list), `plan-overview.md` (442 lines — phases 0–7), `test-strategy.md` (810 lines — §1–§12, the §11 and §12 addenda appended), `research-findings.md` (101 lines — D1–D10), `architecture-recommendation.md` (BINDING, 411 lines), `plan-review.md` (576 lines — the review artifact; the cycle-1/2/3 delta sections are appended), `guideline-plan.md` (549 lines — this document) and `prompt-notes.md` (162 lines — the draft prompt-note register).
- **Critical notes:** none yet (none recorded for this commission).
- **CHANGELOG:** pending the release (Phase 6 T6.3).
- **Board item id:** none.
- **Primary source files:** `daemon/services/ephemeral_router.py` (router, entry `route_write_path()`); `daemon/services/ephemeral_default_manifest.py` (DEFAULT manifest, `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION`); `daemon/tools/filesystem.py` (write sites `:1978`/`:2458`, `WALK_ALLOWED_HIDDEN_DIRS` `:142`, `_resolve_within_workdir` `:909-959`, `_canonical_path_lock` `:1758`, `_atomic_write_bytes` `:1819`, `_bounded_walk` `:1110`, `:1467` header); `daemon/tools/_git_commit_guard.py` (bash-seam commit-intent guard); `daemon/services/ephemeral_leak_gate.py` (policy core); `tests/ephemeral_leak_gate.py` (checker + CLI); `tests/packs/ephemeral_split_gate_test.sh` (pack wrapper); `daemon/tools/bash.py:1315`/`:1379-1390`/`:1506`/`:1516` (the bash lane — tripwire + reconciler seam; the `env` overlay is NOT a channel); `daemon/tools/proc_tools.py:1721/:1731/:2633-2651` (proc_run — fail-CLOSED wiring); `daemon/tools/service_tools.py:61` + `service_spawner.py:196` (service_start — no guard today); `daemon/services/doc_commit_service.py:98-104/:422/:444/:472-474` (daemon-internal git — denylist gains `.ephemeral/`); `daemon/config.py:5594-5661` + `daemon/services/live_views.py:60-70`/`:1099-1100`/`:1141`/`:1205-1208` (the served planning surface — M4); `tests/unit/tools/test_prompt_section_reference_integrity.py:255` (`OPERATIONAL_AGENTS_PATHS_RE`) / `:239` (`CROSS_AGENT_PATH_RE`, exercised by the test at `:609`) / `:255-273` (the regexes that must be widened FIRST); `.agents/shared/ephemeral-manifest.yaml` (project override vocabulary); `scripts/maintenance/disk_class_ephemeral.py` (janitor class); `tests/unit/test_credential_literal_scan.py` (enumeration extension); `daemon/services/install_audit.py:53` + `scripts/migrations/kms_lite_raw_row_migrate.py:63/:89/:233` (the ONE re-pointed code writer); `scripts/gen_tool_usage_allowlists.py:12`/`:369`/`:390-392` + `daemon/checkpoint_metrics.py:420` + `daemon/services/tool_usage_digest.py:55/:104` (the THREE exempt code writers — the digest is ALREADY-EPHEMERAL-BY-IGNORE at its default `digests/` output; `stage.sh:506-509`/`:558` reads the committed copies); `daemon/tools/doc_write.py:57-64`, `daemon/tools/comment_edit.py:64-71`, `daemon/services/doc_commit_service.py:99` (the `.ephemeral/` deny); `.gitignore` (anchored `/.ephemeral/` rule).

### Default manifest classes (fenced block — doc-parity tripwire)

The shipped guideline MUST carry this fenced block, anchored by the comment `# ephemeral-default-classes-v1`, so the doc-parity tripwire (`tests/unit/test_ephemeral_default_manifest_doc_parity.py`) can compare it against the daemon default (`daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` + `DEFAULT_MANIFEST_VERSION`). Patterns are NOT restated here — they are pinned BEHAVIOURALLY by the router's classification tests. The **whole `shared/planning/**` subtree is DURABLE in v1** (M4 — the served surface is never redirected); the six first-manifest-review candidates ship as `durable` with `pending: true` so their amendment is a visible diff. Version token: `manifest=default:<dv>+project:<pv>`. The `version` value below is a **draft placeholder** — the implementation pins it to `DEFAULT_MANIFEST_VERSION` exactly (the tripwire asserts equality).

```yaml
# ephemeral-default-classes-v1
version: "1.0.0"   # draft placeholder — the implementation pins this to DEFAULT_MANIFEST_VERSION
classes:
  - id: tester-results-dated-report
    durability: durable
    description: "Gate verdicts (1,071 files / 10.56 MiB); instructed by tester rule.md:119/:121/:83, workflow.md:724/:331/:673."
  - id: tester-results-sonic-report
    durability: durable
    description: "Sonic-agent dated result reports (sonic-<slug>-results.md)."
  - id: tester-lessons
    durability: durable
    description: "Knowledge notes under tester/LESSONS/*.md."
  - id: tester-packs-md
    durability: durable
    description: "The pack registry tester/PACKS.md (read by pack tooling)."
  - id: tester-harness-code
    durability: durable
    description: "Test code under tester/harness/**/*.py."
  - id: tester-skills
    durability: durable
    description: "Runtime-read skill files under tester/skills/** (project-skill loader)."
  - id: tester-quarantine-md
    durability: durable
    description: "Governance state tester/QUARANTINE.md."
  - id: tester-mock-tests-md
    durability: durable
    description: "Mock-test spec tester/MOCK_TESTS.md."
  - id: tester-readme-md
    durability: durable
    description: "tester/README.md."
  - id: tester-rules
    durability: durable
    description: "User-owned spec under tester/rules/**."
  - id: tester-mutation
    durability: durable
    description: "Mutation artifacts under tester/mutation/**."
  - id: shared-planning-tree
    durability: durable
    description: "THE WHOLE served planning subtree shared/planning/** — never redirected in v1 (M4: /views/planning serves it with no required_rel_subpath and no extension restriction, and there is no .ephemeral fallback root)."
  - id: shared-context-md
    durability: durable
    description: "shared/context.md (not read by the daemon runtime)."
  - id: shared-conventions-md
    durability: durable
    description: "shared/conventions.md (read-instructed)."
  - id: shared-metrics-tool-categories
    durability: durable
    description: "Generated tool-categories.json; durable by necessity (missing => every category folds into reserved)."
  - id: shared-incident
    durability: durable
    description: "Incident post-mortems shared/incident-*.md, cited as canonical in daemon source."
  - id: shared-analysis
    durability: durable
    description: "Analysis post-mortems shared/analysis-*.md, cited as canonical in daemon source."
  - id: shared-writing-block
    durability: durable
    description: "shared/writing-block.md, shared/tasks-job-investigation.md, shared/job-system-review.md."
  - id: approver-all
    durability: durable
    description: "Approver tracking files, active.md and displaced history."
  - id: reviewer-results-dated-report
    durability: durable
    description: "Reviewer verdicts under reviewer/RESULTS/<YYYY-MM-DD>-*.md."
  - id: tidier-notes
    durability: durable
    description: "tidier/notes.md."
  - id: project-skills
    durability: durable
    description: "Runtime-read skill files under project-skills/**."
  - id: planning-nonmd-data
    durability: durable
    description: "Feature-depth data files shared/planning/*/*.{json,tsv,csv,jsonl}; first manifest review candidate (committed reader check)."
    pending: true
  - id: plan-adjacent
    durability: durable
    description: "Plan-adjacent implementation-plan/research subdirs; first manifest review candidate."
    pending: true
  - id: planning-other-deeper
    durability: durable
    description: "Other deeper planning subdirs (un-ignored in .gitignore); first manifest review candidate."
    pending: true
  - id: pok-metadata-cap
    durability: durable
    description: "POK metadata cap captures; first manifest review candidate (committed reader check)."
    pending: true
  - id: designer-specs
    durability: durable
    description: "Designer specs; first manifest review candidate (contract of record?)."
    pending: true
  - id: oversized-reports
    durability: durable
    description: "Receipt class durable but individual reports embed bulk output; size-based demotion is a named follow-up."
    pending: true
  - id: tester-results-bulk-files
    durability: ephemeral
    description: "Raw command output files under tester/RESULTS/*.{py,txt,png,json,sh}."
  - id: tester-results-raw
    durability: ephemeral
    description: "Bulk stdout dumps under tester/RESULTS/raw/**."
  - id: tester-results-assets
    durability: ephemeral
    description: "Screenshots and binary assets under tester/RESULTS/assets/**."
  - id: tester-results-evidence
    durability: ephemeral
    description: "Ad-hoc evidence files under tester/RESULTS/evidence/**."
  - id: tester-results-run-dir
    durability: ephemeral
    description: "Receipts, logs, json, png and harness scripts under tester/RESULTS/<dated-run-dir>/**."
  - id: tester-evidence
    durability: ephemeral
    description: "Bulk evidence incl. 7 junit .xml under tester/EVIDENCE/**."
  - id: tester-harness-raw
    durability: ephemeral
    description: "Raw json/out/evidence under tester/harness/**/{raw,out}/**."
  - id: tester-harness-out
    durability: ephemeral
    description: "Per-run .out files under tester/harness/**/*.out."
  - id: coder-results
    durability: ephemeral
    description: "Mutation-run outputs under coder/RESULTS/**."
  - id: devops-results
    durability: ephemeral
    description: "Devops results under devops/RESULTS/**."
  - id: worker-probes
    durability: ephemeral
    description: "Probe scripts under worker/probes/**."
  - id: tidier-scratch
    durability: ephemeral
    description: "Scratch files tidier/.scratch_*."
  - id: shared-working
    durability: ephemeral
    description: "Scratch/dead files under shared/working/**."
  - id: shared-handoff
    durability: ephemeral
    description: "Snapshots under shared/handoff/**."
  - id: shared-ensemble-reviews
    durability: ephemeral
    description: "Snapshots under shared/ensemble-reviews/**."
  - id: reviewer-memory
    durability: ephemeral
    description: "Scratch under reviewer/memory.md."
  - id: run-logs
    durability: ephemeral
    description: "Log files **/*.log (already ignored by .gitignore:58)."
  - id: junit-output
    durability: ephemeral
    description: "JUnit XML files **/*.junit.xml."
  - id: coverage-output
    durability: ephemeral
    description: "Coverage artifacts **/coverage*."
  - id: unmatched
    durability: durable
    description: "Fail-safe default: any path not matched by a class stays committed."
```

---

## Template compliance checklist

| Section (TEMPLATE.md) | Present | Filled from |
|---|---|---|
| 1 Purpose & doctrine | yes | design.md §1.1–§1.2 (R2'), §2.1–§2.2 (R1/R1'), §3.4 (the ordering rule), §6.6 (R5 verbatim), §5 (kill-switch), §9.3 (break-glass), §7.7 (sealed ceremony); decisions.md §2B (R1', R2', A1, C2), §2G–§2L; plan-review.md M3/M4 |
| 2 States | yes | design.md §2.7 (two manifest layers + cache), §9.1–§9.3 (guard has no switch), §9.2 (the four kill-switch rows incl. `""`), §9 (broken project layer loud refusal), §3.6 (measure-only) |
| 3 EXACT enablement steps | yes | design.md §9.1–§9.3 (four rows + exact match on the raw value, NO-STRIP), §1.1–§1.5 (two layers, override rules), §3.1 (tight-leaf honored), §3.5 arm #3 (ordering constraint), §4 (broken project layer), §7.7 (ceremony); decisions.md §2L.6 (CG-3 split) |
| 4 The rules that bite | yes | design.md §2.3.2, §2.6, §2.8–§2.9, §3.3–§3.5, §6.5, §7.2, §7.6, §1.6, §1.7 (M4), §7 (shadow-by-newer, contextual allowlist, mirror sub-budget, copy-on-write seeding), §9 (kill-switch); inventory.md §A.5/§A.6; decisions.md §2B/§2G–§2L; architecture-recommendation.md §1.2/§7/§5; plan-review.md M6/M7 |
| 5 Verification & probe | yes | design.md §8.1–§8.5 (R8' tip numbers + receipt set), §8.3 (no single AFTER number), §3.2 (L1–L8), §7.6 (giter brief checks); architecture-recommendation.md §1.3/§7/§8; plan-review.md M7 (pull + scope probes) |
| 6 Evidence discipline | yes | design.md §2.4, §2.8 (reconciler line), §3.3–§3.4 (refusals), §1.6 (A-1 receipt class), §6, §4 (doc-parity tripwire) |
| 7 Rollback | yes | design.md §7.4, §9.4, §2.7 (degradation), §5 (kill-switch louder-when-off) |
| 8 First real use | yes | design.md §8.4 (ESTIMATE), §10 (test pointers), §7.2 (not live before a promote), §8 (MAY/MAY-NOT claims) |
| 9 Status | yes | design.md §1.7, §2.8/§3.4, §5.3, §7.7, §6.5, §12/§13 (disposition tables); decisions.md §2I.2 (marker inventory), §2L.4/§2L.5 (must-fix dispositions), §2L.8 (open-question rulings), §2L.9 (the two `[EMPEROR-DECISION]` items) |
| 10 Source-of-truth pointers | yes | design.md §11.3, §1.5, §1.7, §2.8, §5.1, §6.5; decisions.md §2E/§2L.10; architecture-recommendation.md §13; inventory.md (canonical class list) |

## Owed-when triggers satisfied (docs/guidelines/README.md:37-57)

Quoting the triggers that apply here:

- README.md:23-25 — "non-obvious operational rules — the facts that bite silently: a kill-switch whose absence means ON, a refusal that is a design outcome and not an error, a budget that silently clamps instead of raising." → satisfied: §3 (env key whose absence means ON), §4 entries 6/7/a/b/j/k/l/t/u (refusals that are design outcomes), §4 generally.
- README.md:41-43 — "The feature has a kill-switch, enable-flag, or budget knob whose absence or garbage value resolves NON-obviously (fail-open vs fail-closed, clamp-not-raise, unset-means-ON)." → satisfied: §2/§3 (the four kill-switch rows, exact match on the raw value — no strip, no value yields report-only), §3 (the commit guard has NO switch), §9 (status).
- Also applicable: README.md:44-46 (arming requires an ordered human act — the manifest amendment + restart coupling, the sealed-baseline ceremony, the doc-parity tripwire ordering), README.md:47-48 (refusal codes carry contract meaning — the stray-write gate and the commit-intent guard messages, including "do NOT rm — relocate with mv"), README.md:51-52 (operational rules scattered across CHANGELOG + planning docs + runbook + critical notes — this guideline is the single entry point), README.md:53-54 (a future operator/Ari could enable, tune, or debug the feature wrongly from the code alone).

## Folding record (leader fold, 2026-12-05)

| Ruling | Summary | Landed in |
|---|---|---|
| **G1 / R1' (B2)** | Enforcement must cover bash — 13 bash-only writers (+ 3 with no write path); command-text tripwire + post-call reconciler; `[ephemeral-reconciled]` line; the reconciler RELOCATES (first defence), the commit guard REFUSES (last defence) | §1 (doctrine R1'), §2 (reconciler state row), §4 (a), §6 (reconciler line), §10 (`bash.py` seam) |
| **G2 / A1 (D-4)** | The commit-intent guard is IN SCOPE and ACCEPTED — fail-closed; must not break the giter's Close Gate; inert for correctly-routed files; refusal names path + class + destination; no switch | §1 (ordering rule), §2 (guard state row — no switch), §4 (b), §5 (guard probe), §6 (guard refusal), §9 (status) |
| **G3 / R2' (B1)** | Two manifest layers — daemon-shipped default + per-project override; project wins; most-specific-wins; UNMATCHED → DURABLE (fail-safe) | §1 (doctrine R2'), §2 (manifest state rows), §3 (the two layers + override rules), §4 (d) |
| **G4 / C2** | `agents/giter/workflow.md:102` is the decisive policy line; SEALED/BASELINED artifact ⇒ baseline regeneration + seal re-pin ceremony required | §4 (b), §3 (ceremony split), §9 (status), §10 (runbook pointer) |
| **G5 / A6 (A-1)** | The receipt class IS the direct dated report `.agents/tester/RESULTS/<YYYY-MM-DD>-<slug>.md`; NO new receipt path class; `RESULTS/` split by shape; bulk → run dir, report links; size demotion = follow-up | §4 (1, c, 9 amended), §6 (the receipt class), §7 (no data migration) |
| **G6 / R3' (B3)** | Every allowlist gains an `.ephemeral` arm, never a swap — 5 arms; the prompt-regex extension is a binding ORDERING CONSTRAINT; `.ephemeral/` skills are rejected (not missed) — deliberate; `.gitignore:95-96` tight leaf honored | §3 (what NOT to do: the ordering constraint), §4 (4, f, g), §9 (status) |
| **G7 / R5' (B4)** | The four code writers — dispositions per writer | §4 (e), §10 (primary source files) |
| **G8 / R8' (B6)** | Measurement basis corrected — tip numbers at `5a4fc688b` are BEFORE; the brief's numbers are the older reading at `bf4bfde6e` with BOTH timestamps; the `evidence/` and `.log` rows do not reproduce; the gap is a finding | §5 (BEFORE table + non-reproducible rows), §7 (rollback data counts) |
| **G9 / A5** | The stage leg is a GITER BRIEF, not code — slot at push time; tag verified absent; explicit refspec; never force-push; NO promote; the split is NOT live before a promote | §4 (i), §5 (giter brief checks), §8 (not live before a promote), §10 (runbook pointer) |
| **G10 / C1** | The shared-context loader is UNAFFECTED — it reads `{tempdir}/ensemble/context/<key>/`, not `.agents/shared/`; the `shared/` mirror exists for WRITES only | §1 (scope note C1) |
| **D5** | The guideline template: ten sections IN ORDER; "a section with nothing to say says 'none' — it is never deleted" | the whole draft; the Template compliance checklist above |

## Architecture fold record (2026-12-05)

| Ruling | Summary | Landed in |
|---|---|---|
| **G-A (§5)** | Kill-switch three-row table verbatim; no value yields report-only; garbage ⇒ ON with ERROR; read once at daemon start from the PROCESS env; break-glass is disk-first (no runtime toggle) | §2 (states table), §3 (enablement truth table), §4 (7), §6 (kill-switch state), §9 (status) |
| **G-B (L2)** | Break-glass policy sentence verbatim: "The gate has no runtime break-glass. The ONLY lawful reclassification is an explicit, reviewed manifest override at project level — never a runtime toggle." | §3 (what NOT to do) |
| **G-C (§1.2/§7)** | Rules that bite extended: (j) settled-index refusal; (k) merge-range refusal; (l) `.ephemeral/**` hard rule; (m) four seams; (n) "do NOT rm — relocate with mv"; (o) shadow-by-NEWER; (p) contextual allowlist + mirror sub-budget; (q) measure-only interlock; (r) credential sweep runner gap; (s) git hook deferred to v2 | §4 (j)–(s) |
| **G-D (§4/§9)** | States: router/tripwire/reconciler/gate per the three-row table; manifest daemon DEFAULT vs project override; broken project layer ⇒ router routes nothing, gate refuses loudly; janitor measure-only | §2 (states), §9 (status) |
| **G-E (§3/§4)** | Enablement: default ON; env key truth table; restart required (read once at start); project override rules; what NOT to do | §3 |
| **G-F (§4)** | Fenced doc-parity block `# ephemeral-default-classes-v1` + tripwire contract | §10 (fenced block subsection) |
| **G-H (§1.3/§7/§8)** | Verification: standing L2 leg; kill-switch probes; settled-index / merge-range refusals; shadow-by-newer header lines; measure-only receipt; post-split cadence probe | §5 (verification) |
| **G-I (§8)** | Release: 10-step giter brief with MAY/MAY-NOT claim lists | §5 (giter brief checks), §8 (not live before a promote) |
| **G-J (§5/§7/§9)** | Rollback / evidence / status | §7, §9 |
| **G-K (§12)** | Errata reconciled | §4 (o, p), §5 (tip numbers), §6, §9 |

## Review cycle 1 fold (2026-12-05) — what landed where

The review artifact is `plan-review.md` (🔴 CRITICAL GAPS). Items landing in **these two files** are folded here; items that landed in **other owners' docs** are listed in §9's CLOSED table (all CLOSED — M1, M2, M3, M4, M5, M6, M7, M8, CG-3 and the must-add items).

| Item | The gap (one line) | Where it landed in these two files |
|---|---|---|
| **CG-3** | Phase-3 prompt-edit ownership was unresolved on the text (the action was identical under both readings) | §3 gains the subsection **"What this lane delivers vs what the prompt-versioning lane lands"** — this lane delivers (1) the regex widening (BOTH regexes — `OPERATIONAL_AGENTS_PATHS_RE` at `:255` and `CROSS_AGENT_PATH_RE` at `:239`, the test at `:609` exercises the latter), (2) the guideline text, (3) the prompt-notes TEXT (all 33 one-liners, exact), (4) ONE ceremony REQUEST with the explicit 3-item edit list — addressed by ANCHOR TEXT and applied bottom-up since cycle 2 (Step 3 "git pull" → G2 CLEAN → the quiescence-slot insertion; today's positions `:188`/`:102`/`:96`); the prompt-versioning lane applies the `agents/**` edits, the baseline regeneration, the seal re-pin and the DB approval; registration patch (b) is NOT in the ceremony. `prompt-notes.md`'s header carries the same split. |
| **M7(a)** | `git pull` is in the merge-family list and the giter's sealed Step 3 runs `git pull origin latest` on every landing | §4 gains rule **(t)**: the guard REFUSES `git pull` in a checkout carrying a project `.agents/`/`.ephemeral/` root, with the fix line `git fetch origin latest && git merge --no-ff origin/latest` + the rationale; §5 gains the pull-refusal probe; `prompt-notes.md` gains row 32 (the `:188` Step-3 rewrite). |
| **M7(b)** | The settled-index rule was unconditional and daemon-wide — absent from the risk list | §4 gains rule **(u)**: the guard is ACTIVE ONLY in checkouts with a project `.agents/`/`.ephemeral/` root at the repo root; INERT elsewhere; WITHIN such checkouts the settled-index check is UNCONDITIONAL on index content; §5 gains the scope probe. |
| **M4** | `/views/planning` serves the whole planning tree; redirecting it 404s the screenshots; the finding was marked "planner's call" twice and never picked up | §1 gains the **ACCEPTED COST (M4)** paragraph (the served surface is never redirected; no `.ephemeral` fallback root in v1; 749 files / 19.22 MiB + 1,663 files / 48.90 MiB stay committed, ~2.9 MiB of pixels); §4 gains rule **(v)**; the fenced block's `shared-planning-tree` id is **durable** (the ephemeral `shared-planning-evidence` id is REMOVED). |
| **Kill-switch `""`** | No doc stated the empty-string case or the exact parsing | §2 gains the **empty-string row** (garbage ⇒ ON + ERROR, loud) and the **exact-match on the raw value (NO-STRIP)** parsing statement — STRUCK AGAIN in cycle 2 when the leader ruled NO-STRIP (fold 1's whitespace-trimming phrasing contradicted the garbage lists that include `" 0"`); §3 names the **boot read site** (daemon start, PROCESS environment; the bash `env` overlay is NOT a channel) and **what the tripwire emits at `"0"`** (trigger-only, no reconcile). The kill-switch table now has **4 rows**. |
| **The stale code-writer assertion** | `guideline-plan.md` said all four code writers were "re-pointed"; `gen_tool_usage_allowlists.py:12` is a docstring example, `--out` is REQUIRED (`:369`/`:390-392`), and the committed snapshot is read by `stage.sh:506-509` and shipped as release payload | §4 rule **(e)** corrected to **ONE re-pointed + THREE exempt** (approver iteration 002, R-C5 — supersedes this cycle-1 correction): install-audit (`install_audit.py:53`, with `kms_lite_raw_row_migrate.py:63/:89/:233`) re-pointed; `gen_tool_usage_allowlists.py` (docstring only; `--out` required; committed snapshot read by `stage.sh:506-509`), `checkpoint_metrics.py:420` (`tool-categories.json`) and `tool_usage_digest.py:55/:104` (ALREADY-EPHEMERAL-BY-IGNORE at its default `digests/` output) exempt. §10's file list split accordingly. **Note:** the canonical count is carried by `design.md` §6.5, `decisions.md` R5', `plan-overview.md` `:38`/`:122`/`:289` and `test-strategy.md` (V-40, §2.13) — the earlier "TWO + TWO" phrasing here is RETIRED. |
| **M3** | Outcome (c) overclaimed — the split classifies paths, not values | §1 gains **"What the split does NOT do (M3, stated plainly)"** — the three real exposures were durable-class files; value-level protection comes from the credential sweep's runners (a required deliverable); the split alone does not stop the incident class. §5 gains "there is no single AFTER number" as a stated limitation. |
| **M6** | The merge-range pathspec `-- .agents/` can never return `.ephemeral/**` | §4 rule **(k)** corrected to `-- .agents/ .ephemeral/` (the limiter dropped) so the `.ephemeral/**` hard rule has an input at the pre-origin point; §5's probe block says so. |
| **Shadow-by-NEWER tie-break** | The tie case was unspecified | §4 rule **(o)** corrected: **tie ⇒ read M + log `shadow_tie`** (the mirror wins the tie); §5's header-line list matches. |
| **M8 / classifier API** | The plan was silent on the `repo_root` parameter, the monkeypatch retarget and the public function names | NOT a guideline concern — no claim in these two files depends on it. **CLOSED**: landed in `test-strategy.md` V-42 (`:56`), the M8 row (`:132`) and `test_module_exposes_the_public_function_names` (`:405`) + `plan-overview.md` T4.1/T4.2 — recorded in §9's CLOSED table. |
| **M1 / M2 / M5** | Router placement in plan-overview T2.1; executor-family sequencing in plan-overview T5.4; the kill-switch test rename | NOT guideline concerns. **CLOSED**: T2.1 rewritten (`plan-overview.md:114`), T5.4 re-sequenced to land in-branch (`:156`, `:393`), the test renamed (`test-strategy.md:270`, `:129`, `:510`/`:514`) — all three recorded in §9's CLOSED table. |
| **Marker hygiene** | Live-marker count mismatch (9 vs 8) | §9 now carries **`[EMPEROR-DECISION]` ×2** (byte budget + the NEW A3 write-time refusal) and **`[PENDING-SIBLING-CONFIRM]` ×7** (S1–S7). `[PENDING-REBASE]` is **cleared** (the base advanced to `6e27995e`). Retired markers appear only inside the folding records and this migration table. |

## Review cycle 2 fold (2026-12-05) — what landed where

The cycle-2 artifact is `plan-review.md` §"Delta re-review — cycle 1" (🔴 CRITICAL GAPS REMAIN, 5 criticals + 2 notable + 8 optional). Items landing in **these two files** are folded here, each closed only on a pasted line.

| Item | The gap (one line) | Where it landed in these two files |
|---|---|---|
| **CG-2 · must-add #5** | Fold 1's CLOSED certification cited "`:672`, `:700` carry the corrected diff" — those were the DEFECT and the note at that time | §9's must-add #5 row **RE-CLOSED** on the pasted lines: `design.md:674` (`executability=NOT_EXECUTABLE,` now a CONTEXT line, no `+`) and `design.md:685` (`needs` re-pointed to `disk_class_budget.py:421-422`); the premature certification is named as such in the row |
| **CG-2 · M8 "T4.1/T4.2 carry the API"** | Fold 1's CLOSED certification was FALSE at that time (the review verified `plan-overview.md:142` then named the retired `REPO_ROOT`) | §9's M8 row **RE-CLOSED** on the pasted line: `plan-overview.md:142` (T4.1, N-1 parameterised — the `repo_root` ARGUMENT) + `:143` (the API facts) |
| **CG-2 · "no remaining OPEN items"** | Fold 1's blanket claim inherited the two false closures | §9's gap line rewritten: **CLOSED AS OF THIS FOLD** — not earlier — naming the two false certifications and the pasted lines they are now closed on |
| **CG-3 · SE-1 one-voice** | Rule (r) presented the stage.sh credential sweep as a v1 runner; the consistency claim was FALSE at fold-1 time (three docs still carried the stage.sh sweep as a v1 deliverable) | §4 rule **(r)** rewritten to ONE VOICE: "the giter pre-merge leg + the pytest pack are the v1 runners; the stage-time credential sweep is a NAMED FOLLOW-UP; the ONLY `stage.sh` change in this lane is the lightweight `.ephemeral`-tracked exit-78 leg" — no `scripts/upgrade/stage.sh` entry remains in any credential-sweep context in this file. The consistency claim is re-made ONLY on the pasted line above (rule (r) at its final line number) |
| **Q1 · kill-switch parsing** | Fold 1 said "exact match after whitespace stripping"; the leader ruled NO-STRIP | §2's parsing paragraph rewritten: **exact match on the RAW value** — exactly `"0"` ⇒ OFF; every other value (including `" 0"`, `0.0`, `false`, `off`, `""`) ⇒ ON + ERROR; read ONCE at boot from the PROCESS environment (`bash.py:1379-1387`); the `""` row STAYS in the table (it is a garbage value). The struck phrasing is removed from §2, the compliance checklist, the owed-when section and the fold record — the forbidden string's grep count is **0** in both files |
| **O-5 · regex-target naming** | `:609` (a test function) was labelled a regex; `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) was un-named | Fixed at **four sites**: §3 deliverable 1, §4 rule (g), §10's regex pointer, and the fold-1 CG-3 row — all now name BOTH `OPERATIONAL_AGENTS_PATHS_RE` (`:255`) and `CROSS_AGENT_PATH_RE` (`:239`), with `:609` described as the test that exercises the latter |
| **O-6 · ceremony line-shift** | The ceremony edit list addressed targets by line number, which shift under the edit | §3's ceremony block and `prompt-notes.md`'s header both rewritten: **ANCHOR TEXT** ("Step 3: git pull origin latest"; "commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`)"; "ORDER: quiescence … happens BEFORE the merge") with the **BOTTOM-UP order** Step 3 → G2 → the insertion (today's positions `:188`/`:102`/`:96` noted as secondary) |
| **CG-5 · M4 v1.1 follow-up absent** | Every doc said "no `.ephemeral` fallback root **in v1**" but none named the v1.1 path that reclaims the 19.22 MiB | §9 gains the council-synthesized **v1.1 confined `.ephemeral` served root** line verbatim (deferred because a served surface is never redirected and a served root over `.ephemeral/` would expose ephemeral content behind the public passcode lane; owner: leader/architect) |

*End of guideline-plan.md — wave 1, plan-creation worker, revision 5 (review cycle 2 fold). ONE file written; no code, no prompt edits, no git operations, no builds or tests.*
