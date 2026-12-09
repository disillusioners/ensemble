# Architecture Recommendation: ephemeral-split — architect enrichment

**Date:** 2026-12-05T14:10Z
**Commission:** ephemeral-split (architect enrichment — BIG scope). This document ENRICHES the plan set; it does not re-plan it and does not edit the planner's files.
**Worktree / base:** `/home/nea/ensemble-src-wt-ephemeral-split`, branch `feature/ephemeral-split`, HEAD `5a4fc688b54dd9adebd01a70de97093083e27fbe` (= v0.32.25). Sibling truth at merge time: `origin/latest` = `772d1e8cb` (= tag `v0.32.26` → `49411714d`), **41 commits ahead of our base**.
**Instances:** council governor `46597656-e866-472d-9715-31ffead6edeb` (security-design, 2 councilors: agentic + coding); worker `205d2876-8887-4207-8b05-f4dd730ffc69` (resilience-design — janitor); worker `64a28768-fcd1-43d1-aafd-091bd587bd7c` (data-flow-design — manifest/read/release).
**Provenance marks:** `[AV]` verified by the architect directly (read-only); `[C]` councilor-verified; `[J]` janitor worker-verified; `[M]` manifest worker-verified; `[INV]` from `inventory.md` (wanderer + leader fold, landed 14:00Z).
**Status:** Complete — all 8 items ruled. Every hole found is named in §1.2; nothing was smoothed.

---

## 0. Findings that change the plan's inputs (read before anything else)

### F1 — The sibling lane ALREADY MERGED and RESERVED our class key 🔴
`sonic/disk-auto-mgmt` is not a local ref. `d50e47a22` (the tip design.md/decisions.md pin) is an **ancestor of `origin/latest`**; the work shipped as **`v0.32.26`** (`49411714d`, 13:12Z) with a HANDOFF commit after it (`772d1e8cb`, 13:21Z). `[AV]` Consequences:
- Every sibling anchor in design.md §5 / decisions.md §2A.5–2A.6 is **stale**: `decide_reclaim_eligibility` `:1292`→`:1448`; `evaluate_liveness` `:880`→`:983`; `evaluate_lane_ownership` `:988`→`:1091`; `lane_ownerships_from_kv_rows` `:1099`→`:1255`; `census_read_is_complete` `:1088`→`:1244`; `compute_ceiling_budget` `:1191`→`:1347`; `select_by_bytes` `:1225`→`:1381`; `max_descendant_mtime` `:172`→`:1814`; `BudgetEntry` `:117`→`:178`; `BUDGET_TABLE` `:171`→`:238` (all `@ origin/latest`). `[AV][J]`
- **`BUDGET_TABLE` already carries a RESERVED row `class_key="ephemeral-dir"`** (`disk_class_budget.py:333-344` @ origin/latest): `measured_bytes=None`, `byte_budget=0`, `measured_label="UNMEASURED"`, `guard="reserved — class name held for the .ephemeral/ commission; no budget and no janitor rule invented here"`, `needs="owned by the .ephemeral/ commission (5f863964)"`. The policy doc v1.3.0 carries Class 10 `.ephemeral/` UNMEASURED (`agents/ari/skills-template/resource-threshold-response.md:202-206`) + the table row (`:301`); the revision guard pins `"ephemeral-dir": 0` and ten rows in order (`tests/unit/test_resource_threshold_response_revision.py:152-183`). `[AV]`
- **design.md's proposed NEW key `ephemeral-agent-artifacts` would be a SECOND class for one thing** (a second spec). Ruled out — see §3.1.
- **Merge order is DECIDED: the sibling merged FIRST; we are merge-second** and must merge `origin/latest` before landing (the stage freshness guard L1 requires HEAD == the tip). See §3.7 and §8.
- **Release slot `v0.32.26` is TAKEN.** Ours resolves at push time. `[AV]`
- `retire_stage_trees.sh` at origin/latest: `--ceremony-closed` is **"a legacy no-op — NOT required to act (the real hazard guard is the held check)"** (`:36-38`, `:66`). The leader's premise ("apply needs an explicit flag AND the ceremony-closed condition") is stale against the merged truth. `[AV]`

### F2 — Roster correction: 16 denied ⇒ **13 bash-only writers + 3 with NO write path** `[AV]`
16 agents deny both `write_file` and `edit_file`. Of those, **13 have `bash` in their allow-list** (aegis, approver, approver[v2], ari, canary, cracker, developer, developer[v2], hacker, sonic-developer, sonic-leader, sonic-reviewer, sweeper). **3 deny `bash` as well** — `maintenancer`, `project-manager`, `skill-keeper` — and therefore have **no file-write path at all** through the standard tools. The mandate's "16 bash-only writers" over-counts by three. (The council measured 13 and leaned 13; confirmed `[AV]` by parsing every `agents/<name>/meta.json` allow/deny list.)

### F3 — Baseline drift + the leader's folded manifest v1 `[INV][AV]`
- The Emperor-measured baseline (tree 15,921 / 318.54 MiB; `.agents/` 5,756 / 143.60 MiB) **reproduces at main-checkout HEAD `bf4bfde6e` (2026-11-14), not at `5a4fc688b`**. At `5a4fc688b`: tree **18,110 / 370.24 MiB**; `.agents/` **7,274 / 179.60 MiB (48.5 % of tracked bytes)**. `[AV: git ls-files and git ls-tree -r 5a4fc688b both give 18,110 / 7,274]` `[INV §0.3]`. Present both numbers WITH their timestamps; do not average.
- `inventory.md:232-345` now carries the **leader's "Manifest class list v1 (canonical, to be pinned in the daemon default layer + this repo's override)"**. Two consequences that **supersede design.md §1.5**:
  - **`tester/RESULTS/<YYYY-MM-DD>-<slug>.md` (T1, 1,071 files) is DURABLE** (gate verdicts; instructed by tester `rule.md:119/:121/:83`), while `tester/RESULTS/<dated-run-dir>/**` (T7, 730 files / 16.49 MiB) is EPHEMERAL. design.md's `tester-results = .agents/tester/RESULTS/**` → ephemeral would **misclassify 1,071 durable verdicts**. The manifest v1 content is the leader's fold (`inventory.md:288-345`), not design.md §1.5.
  - Planning evidence subdirs (S4: `evidence`, `pixels`, `screenshots`, `p3-*`, `*-evidence`, `selftest`, `mutation-harness`, `verdicts`, `observations`, `phaseC`, `c2-fe-gate`, `repair`, `*-gate`) are **EPHEMERAL** — resolving OQ-3 against design.md §4.3's interim "durable". `[PENDING-CLASSIFICATION]` rows (S2 planning non-md data, S5 implementation-plan/research, S6 other-deeper, S11 pok-metadata-cap-*, R4 designer/specs, T1-size) **default to DURABLE** (fail-safe) until ruled.

### F4 — There are more execution/write seams than "bash" `[AV][C]`
| Seam | Anchor | Guarded today? |
|---|---|---|
| `bash` (string → shell; list → exec) | `daemon/tools/bash.py:1315`, exec `:1506`, shell `:1516`, `input` = stdin | rogue-containment overlay only (`:1388-1390`, applied to `command` AND `input`) |
| **`proc_run`** (background) | `daemon/tools/proc_tools.py:1721/:1731`; imports the SAME overlay `:2633-2651` | **FAIL-OPEN on import error (N9)** — must not be inherited by a commit guard |
| **`service_start`** (detached, daemon-surviving) | `daemon/tools/service_tools.py` → `service_spawner.py` Popen | **no command guard anywhere in that track** `[C]` |
| **`doc_commit_service`** (daemon-internal git) | `daemon/services/doc_commit_service.py:422` `["add","--",*paths]`, `:444` `["commit","-m",msg,"--only","--",*paths]` via `subprocess.run(shell=False)` `:472-474`; its own `DOC_PATH_DENYLIST` `:98-104` lists `.agents/` but **not `.ephemeral/`** | never passes through the bash tool — **invisible to any bash-seam guard** |
| Four code writers into the project `.agents/` tree | `daemon/services/install_audit.py:53`; `daemon/services/tool_usage_digest.py:55/:104`; `scripts/gen_tool_usage_allowlists.py:12`; `daemon/checkpoint_metrics.py:420` `[INV §0.4]` | none goes through the filesystem-tool router |

### F5 — The `test-results/` trap is REAL and already fired `[AV]`
`.gitignore:68` ignores `test-results/*` — yet **40 files under `test-results/` are tracked** (`git ls-files -- test-results | wc -l` = 40; `git check-ignore -v` names the rule for a tracked file). An ignore rule neither untracks nor prevents a later `-f`. Therefore **L2 (`git ls-files -- .ephemeral` empty) must be a STANDING leg** (every gate run + every stage), never a one-time Phase-1 proof — and the gate must refuse ANY `.ephemeral/` path in the delta regardless of manifest classification (council hole #25).

### F6 — Inventory-surfaced hard-fail gates any redirect/notes must satisfy `[INV §A.5]`
LCA family-separation classifier `tests/integration/test_lcancheck_family_separation.py:967/:969/:971/:1087` (unclassified ⇒ FAIL); prompt-section integrity regex `tests/unit/tools/test_prompt_section_reference_integrity.py:255-273` (**prompts naming `.ephemeral/...` paths ⇒ FAIL** — Phase 3 one-line notes must be checked against it); stage reads committed `.agents/shared/planning/tool-usage-metrics-p1/*.json` (`stage.sh:506/:558`); project-skill loader confinement (`daemon/services/project_skill_source/manifest.py:150/:168/:216`). Deny-list symmetry: `doc_write.py:57-64`, `comment_edit.py:64-71`, `doc_commit_service.py:99` deny `.agents/` — `.ephemeral/` must be added or those agents gain write access to the ephemeral tree.

---

## 1. ITEM 1 — VERDICT ON D-4: the daemon-side bash-seam commit-intent guard

### 1.1 (a) Is the bash seam the right enforcement point? — **YES as PRIMARY; NOT sufficient as written; two design defects must be fixed**

Both planner claims verified `[AV]`: the giter Close Gate runs AFTER merge+push (`agents/giter/workflow.md:96` "merge -> push -> stage -> THEN the Close Gate"; `:191-192` Steps 6–8) and G2 only demands `status --porcelain` empty while literally instructing "commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`)" (`:102`). It is a post-merge **detector**, never a preventer. No commit-time machinery exists (`.githooks/`, `.pre-commit-config.yaml`, `.github/workflows/`, `core.hooksPath` all absent). The inventory confirms the landing policy is **one prompt line** (`workflow.md:102`) and that bulk evidence reaches git at lane clearance (`001aa21e3` 2,040 files/+119,427). `[INV §0.3]`

**Defect 1 — wrong instant, wrong verb set** `[C]`. A pre-spawn check of `git diff --cached` sees the index BEFORE the same command line's `git add` runs: `git add -A && git commit` shows only non-ignored untracked files (modified-tracked and force-added-ignored are invisible). And the trigger "a `git … commit` execution position" is blind to every commit-PRODUCING verb that carries no `commit` token — above all **`git merge --no-ff`, which is the giter's landing path and the point where a lane's leak actually reaches `origin`** (`workflow.md:96`).

**Defect 2 — classifier inversion on the mirror tree** `[C]`. design.md §1.4 rejects patterns not rooted at `.agents/` and defaults UNMATCHED ⇒ DURABLE. Therefore `.ephemeral/**` is *always durable*, and a force-added mirror file **passes the gate**. Counter: a manifest-INDEPENDENT hard rule in the gate — first path segment `.ephemeral` ⇒ refuse.

**Enforcement-point comparison (five axes)** `[C]`:

| Approach | Complexity | Scalability | Maintainability | Risk (bypass) | Cost | Recommendation |
|---|---|---|---|---|---|---|
| **A** bash-seam pre-spawn guard (planner) | Medium — reuse the private scanner (`_systemctl_guard.py:839/:950`; `__all__` `:180-196` exports predicates only) + 3 seams + cwd/env resolution | ~20 ms index + ~40 ms untracked per commit intent (warm, measured) | One classifier, two modules; drift risk = verb/alias list | Unobserved seams, run-time payloads, merge-family, env overlay | Lowest total; no bootstrap | **ADOPT, extended** (settled-index rule + merge-family range check + 4 seams, fail-closed) |
| **B** repo-local git hook (`core.hooksPath` + `.githooks/`) | Low code, NEW infra class; hook needs a Python interpreter | per commit for every caller | hook script versioned per worktree (relative `core.hooksPath` resolves per worktree root) | `--no-verify`, `-c core.hooksPath=`, trees lacking `.githooks/` run hook-free **silently** | lower than the planner assumes — ONE `core.hooksPath` line in the shared `.git/config` covers all 64 worktrees (`extensions.worktreeConfig=true`) | **DEFER to v2** — leader ruling (Q-G stands); strongest against out-of-daemon commits |
| **C** write-side tripwire + reconciler | Medium-high | 60–130 ms per *triggered* bash call (measured) | two mechanisms + a race surface | not a leak layer at all; false relocations | moderate | **ADOPT REDUCED** — ergonomics/G2 only, never the leak layer |
| **D** ceremony-only (Close Gate + `stage.sh` exit-78) | Low | 54 s pack at stage | prompt-only | cannot prevent commit or push | highest latency-to-detection | **ADOPT as release backstop** (exit-78 authoritative at RELEASE; Close Gate = detector) |

**Ruling:** the defensible combination is **A-extended + D**, with **C-reduced** for ergonomics. B is a leader decision (§11). The design's sentence "the leak gate is the backstop" (design.md §2.9/§3.6) must be re-worded: for leak PREVENTION the gate is the **only** daemon-side mechanism; the router prevents *creation*, the gate prevents *commit*.

### 1.2 (c) HOLES — every one named, with the countermeasure
Shape → seen by the planned index ∪ untracked check? → countermeasure. `[C]` unless marked.

| # | Hole | Seen? | Countermeasure (REQUIRED unless marked) |
|---|---|---|---|
| 1 | `git add -A && git commit` (one line) | **PARTIAL** — only non-ignored untracked | **Settled-index rule:** refuse a commit intent paired in the SAME command with an index-mutating verb (`add`/`rm`/`mv`/`update-index`/`apply --index`/`reset`/`restore --staged`/`checkout --`): "stage in a separate call". |
| 2 | `git add -A` / `git add .` alone (no commit token) | NOT covered | Rule 1; optionally extend the trigger to `add` under `.agents/`. Real path: 2,115 tracked RESULTS run-dir files + 384 tracked `*.log` under `.agents/` are modified-tracked. |
| 3 | `git commit -a` / `--all` / `--include` | NOT covered (reads worktree at commit time) | for `-a`/`-i`, also classify `git diff --name-status HEAD -- .agents/`; or refuse "stage explicitly". |
| 4 | `git commit -o <path>` / `--only` / pathspec | NOT covered | classify the pathspecs, or refuse. (`doc_commit_service.py:444` uses `--only` — see #26.) |
| 5 | `git commit --amend` | PARTIAL (newly staged covered; a leak already in HEAD is retained — out of scope, R7) | `--amend -a` → rule 3. |
| 6 | `git update-index --add\|--cacheinfo && commit` | NOT covered pre-spawn | Rule 1. |
| 7 | `git add -f .ephemeral/x && commit` | NOT covered — ignored paths never appear in `--exclude-standard` untracked; index leg pre-add | Rule 1 + intent-refuse `add -f/--force` carrying a `.ephemeral/` literal + hard rule #25. Precedent: 40 tracked files under `test-results/` despite `.gitignore:68` (F5). |
| 8 | `git stash` / `stash -u` / `stash store` | NOT covered — objects on `refs/stash`; **not pushed** by refspec pushes; leaks only via `--mirror`/`refs/*`/`bundle --all` | WARN-level intent or named residual (LOW). |
| 9 | **`git merge --no-ff` / `cherry-pick` / `revert` / `rebase` / `pull` / `am`** | **NOT covered — no `commit` token; the giter's landing path** 🔴 | Treat commit-PRODUCING verbs as intent; for merge-like verbs classify the incoming range `git diff --name-status HEAD...<rev> -- .agents/` (unresolvable operand ⇒ fail-closed); a durable-only range proceeds. This is the only PRE-origin point. |
| 10 | `git -C <dir> commit` | intent seen; the I/O check must run in `<dir>` | literal inside the project ⇒ check there; resolves to a different repository ⇒ refuse unless it has no `.agents/` tree. |
| 11 | `cd <dir> && git commit` | NOT covered — `_scan_segments` is a lexer with no cwd tracking (`_systemctl_guard.py:839-947`) | static `cd`/`pushd` tracking for literals; a non-literal target or `popd` before the intent ⇒ refuse. |
| 12 | `--git-dir`/`--work-tree`, `GIT_DIR=`/`GIT_WORK_TREE=`/`GIT_INDEX_FILE=` prefixes | NOT covered | run the check under the same resolved env, or refuse. |
| 13 | **bash tool `env` overlay** (`bash.py:1308`; merged unrestricted `daemon/services/spawn_env_policy.py:98-110`) setting `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE` — zero command text | **NOT covered** | on commit intent, refuse `GIT_*` repo-redirect keys in the overlay, or apply the overlay to the check's env. |
| 14 | LIST/argv form (`bash.py:1506`, `create_subprocess_exec`) | COVERABLE token-aware | the pkill guard already receives `command` in both forms (`:1388`) — pin BOTH forms in tests. |
| 15 | **`proc_run`** (`proc_tools.py:1721/:1731`; guard import `:2633-2647` is FAIL-OPEN, N9) | **NOT covered until wired** | wire; **fail-CLOSED** — do not inherit N9. |
| 16 | **`service_start`** (`service_tools.py:61` → `service_spawner.py:196` Popen; no command guard) — detached, survives the daemon; 5 of the 13 bash-only writers + giter hold `service` | **NOT covered** | wire before `spawn()`, fail-closed; argv form is scanner-friendly. |
| 17 | `bash <<EOF … git commit … EOF` / `input` stdin | COVERED if the commit scanner inherits the heredoc-as-interpreter-stdin rule (`_is_shell_stdin_line :1051-1068`) and the `input` scan precedent (`bash.py:1390`) | pin in tests. |
| 18 | `bash -c "$(cat s.sh)"`, `eval "$VAR"`, `source x.sh` — run-time payload | NOT covered (documented residual of the scanner) | nets = #9 range check + stage leg; a `git` PATH shim is a hardening target only. **Named residual.** |
| 19 | `git -c alias.x=commit x`, user aliases (`git ci`) | NOT covered (no verb-position `commit`) | allowlist provably inert subcommands (`status`/`log`/`diff`/`show`/`ls-files`…); ANY other first word ⇒ run the check (20–60 ms); parse `-c alias.*=`. |
| 20 | `git push <sha>` / `format-patch` / `bundle` / `push <url>` of an already-made commit | outside a commit gate | nets = #9 + stage leg. `push <url>` is an egress channel for ANY file incl. `.ephemeral/` — out of scope, NAMED. |
| 21 | `git fast-import` / `commit-tree` + `update-ref` | NOT covered | refuse outright at the agent seam. |
| 22 | Nested repository under the worktree | covered by construction (outer sees at most a gitlink; `rm -rf sub/.git && git add -A` ⇒ untracked ⇒ caught) | #10/#11 decide WHICH repository is checked. |
| 23 | Symlinked `.agents` / `.ephemeral` | PARTIAL — `.agents` is tracked (swap = mass-deletion diff); a symlink inside `.agents/` is a link blob; `.ephemeral -> .agents/…` redirects router writes into `.agents/` ⇒ untracked ⇒ caught if the untracked leg stays | L4 probes (design.md §3.2) must pin realpath. |
| 24 | `git commit -F -` (`--no-verify` / `-c core.hooksPath=`) | covered (message only; `--no-verify` defeats B, irrelevant to A) | — |
| 25 | **Classifier inversion: force-added `.ephemeral/**` passes as UNMATCHED ⇒ DURABLE** | **NOT covered** 🔴 | manifest-INDEPENDENT hard rule in the gate: first path segment `.ephemeral` ⇒ refuse. |
| 26 | **`doc_commit_service` daemon-internal git** (`:422` add, `:444` commit `--only`, `subprocess.run(shell=False)`) `[AV]` | **NEVER passes through the bash tool — invisible to A** | add `.ephemeral/` to `DOC_PATH_DENYLIST` (`:98-104`) for defense in depth; the `/.ephemeral/` ignore rule makes `git add -- .ephemeral/x` FAIL without `-f` — so **F5's standing L2 leg is the real net** here. Named residual: a doc-commit code change that passes `-f`. |

### 1.3 (b) FAIL-CLOSED semantics (exact) `[C]`
| Condition | Required behavior |
|---|---|
| Project manifest absent, daemon default present | Normal (two layers, §4) |
| Both absent, or any manifest unparseable / ambiguous tie / non-`.agents/` pattern | **REFUSE** any commit whose delta (index ∪ worktree-for-`-a` ∪ untracked) touches `.agents/` or `.ephemeral/`; a commit with no such path proceeds with a WARNING. The loader reads the **worktree** copy, never `HEAD:` — else the fix commit deadlocks; the refusal states the disk-first fix path. |
| `git` absent / cwd not a repository / `rev-parse --is-inside-work-tree` fails | **REFUSE** ("cannot verify index"). |
| Index check rc≠0 / error / timeout (hard cap ≈5 s) / classifier exception | **REFUSE**; a hung git must never hang the tool call; never copy N9 fail-open. |
| Refusal text | design.md §3.3 shape: path, class, `manifest=default:<v>+project:<v>`, mirror, fix; never echo content. **Two additions:** "do NOT `rm`/discard — relocate with `mv`" (G2 says "discard your own scratch", `workflow.md:102`; without this line evidence gets destroyed); when the redirect is OFF the fix line is the manual `mkdir -p .ephemeral/<rest> && mv …`. |

### 1.4 (d) THE BASH WRITE SIDE — the 13 bash-only writers (F2)
**Principle:** "out of the committed tree" is the **gate's** job (1.1–1.3); the write side serves G2 cleanliness + agent ergonomics. `[C]`

**Ruling — accept C-REDUCED:**
- **Pre-call tripwire** = the **TRIGGER** for the post-call check, not a preventer: a command-text tripwire (execution positions, same scanner discipline) that fires when a command carries a write shape into an ephemeral-class `.agents/` path, OR an `.agents` literal. **Not unconditional.**
- **Post-call reconciler** — two arms: (i) **NEW untracked** ephemeral-shaped files under `.agents/` ⇒ **relocate** into the mirrored `.ephemeral/` path (same-filesystem `os.replace` under `_canonical_path_lock`, `filesystem.py:1758`) and report `[ephemeral-reconciled] <orig> → <mirror>` in the tool result; (ii) **MODIFIED tracked** ephemeral-shaped files ⇒ **report-only** with the exact `cp`→mirror + `git checkout -- <path>` instruction (no auto-restore under a possibly-running writer).
- **Cost (measured, warm):** `git diff --cached --name-status -- .agents/` 10–20 ms; `git ls-files -o --exclude-standard -- .agents/` 40–50 ms; `git status --porcelain` 100–130 ms. Use the two narrow enumerations (~60–70 ms), only when triggered. Cold-cache unmeasured — measure in Phase 2. `[C]`
- **Race profile:** rename preserves open FDs ⇒ a background (`proc_run`) writer continues into the moved inode (content not lost); path-based re-opens create NEW files under `.agents/` AFTER the tool returned ⇒ **uncaught until the next bash call** — the gate's untracked leg is the backstop. `[C]`
- **False positives:** a durable artifact deliberately placed in an ephemeral-class path ⇒ relocated + reported; the next `git add` fails on the old pathspec ⇒ self-correcting. Dated verdict `.md` (durable T1) are never touched because the class list is the leader's fold (F3). `[C]`
- **What the gate must cover even with the reconciler:** the untracked enumeration, the `-a`/pathspec superset (#3/#4), and the merge-family range (#9). **If the leader rejects the reconciler outright:** leak prevention is unaffected; the cost is ergonomic (the giter meets the refusal at G2 and must relocate manually) ⇒ the C2 prompt amendment MUST say "relocate to the named mirror, never rm evidence".

**Also on the write side (beyond the 13):** the four code writers (`install_audit.py:53` — re-point `INSTALL_AUDIT_RELATIVE_PATH`; `tool_usage_digest.py:55/:104`; `gen_tool_usage_allowlists.py:12`; `checkpoint_metrics.py:420`) bypass the router by construction `[INV §0.4]` — covered only by the gate + credential sweep; and the deny-list symmetry in F6 must be applied.

### 1.5 Where the layers catch a leak
```mermaid
flowchart TD
    W[agent write_file / edit_file] -->|router redirects| E[.ephemeral/ ignored]
    B[bash / proc_run / service_start] -->|tripwire + reconciler| E
    B -->|stray stays under .agents/| A[.agents/ worktree]
    A -->|commit intent guard: refuse, name mirror| X[commit refused]
    A -.->|unobserved: run-time payload, -f, out-of-daemon| C[commit made]
    C -->|merge-family range check| X
    C -.->|leak reaches origin| S[stage.sh exit-78 + Close-Gate detector + credential sweep]
```

---

## 2. ITEM 2 — Pending slots filled

### 2.1 [PENDING-INVENTORY] → FILLED from `inventory.md` (landed 14:00Z)
- Per-agent at `5a4fc688b`: tester 4,364 / 104.23 MiB; shared 2,667 / 72.57; approver 136 / 1.06; coder 77 / 1.03; reviewer 23 / 0.32; tidier/designer/devops/worker/project-skills 2/1/1/1/2. Ephemeral-candidate ≈ 3,775 files / ≈ 113 MiB = 52 % of `.agents/` files, 63 % of its bytes (ESTIMATE). `[INV §1, §A.7]`
- Path classes: the leader's folded **Manifest class list v1** (`inventory.md:288-345`) is the canonical content for BOTH manifest layers. `[PENDING-CLASSIFICATION]` rows: S2 `shared/planning/*/*.{json,tsv,csv,jsonl}` (rule: regenerability test UNLESS a committed test/pack reads it ⇒ durable), S5 `{implementation-plan,research}/**` (plan-adjacent ⇒ durable unless the test passes), S6 other-deeper (explicitly un-ignored in `.gitignore` ⇒ durable), S11 `shared/metrics/pok-metadata-cap-*.md` (committed reader ⇒ durable; reader not found), R4 `designer/specs/**` (contract of record ⇒ durable), T1-size (bulk embedded in dated verdicts — a size-based demotion is a NAMED FOLLOW-UP, architect-owned). **All default to DURABLE until ruled.**
- Mirror structure: lazy creation (design.md §2.5) is confirmed — the write sites' `mkdir(parents=True)` (`filesystem.py:1991`) materializes `.ephemeral/<agent>/…`; AC (a)'s "`.ephemeral/<agent>/` exists for every agent dir" is satisfied by the router on first write, not by pre-creation.
- The `.gitignore` "40 tracked under `test-results/`" precedent (F5) and the four code writers (F4) are inventory findings adopted here.

### 2.2 [PENDING-INTERFACE-CONFIRM] → the sibling interface, EXACTLY (at `origin/latest` 772d1e8cb) `[AV]`
**D4 PROTECT vocabulary (Emperor's standing ground rule, verbatim from the policy doc v1.3.0):**
- `:165` "Guard: the D4 protect class (ABSOLUTE) + unpushed commits (verify per tree: clean/dirty, pushed/unpushed, held/unheld)."
- `:169` "THE TWO EXCEPTIONS ARE THE WHOLE RISK: (a) the D4 protect class is ABSOLUTE — a tree whose commits exist NOWHERE ELSE is NEVER reclaimable until its owning lane pushes or the Emperor rules; (b) a tree with unpushed commits is NOT garbage."
- `:100-108` "## PROTECTED PATHS — never reclaimable" — Android `system.img`, AVD `qcow2`, `/home/nea/reclaim-archive`; "No class rule or threshold may select these — excluded at class level, BEFORE matching."
- Code-level: `decide_reclaim_eligibility(..., protected: bool = False)` → blocker `protected:path_is_in_the_protected_set` (`disk_reclaim_eligibility.py:1456`, `:1486-1487`); the UNPUSHED leg `UNPUSHED_PRESENT = "UNPUSHED_COMMITS_PRESENT"` → blocker `unpushed:<n>_commits` (`:297`, `:1516-1517`); `UNPUSHED_UNKNOWN` → unknown ⇒ `REFUSED_UNKNOWN`.
- **Application to OUR class:** D4 is about trees whose *commits* exist nowhere else; `.ephemeral/` holds no commits, so the D4 leg is vacuous for our files — but the UNPUSHED leg still applies to the **containing checkout** (evaluated for real, §3.4), and "held/unheld" maps to the sibling's `/proc/*/cwd` held check (`retire_stage_trees.sh:122/:167-168`).

**`BudgetEntry` shape (`disk_class_budget.py:178-206`):** `class_key: str`, `measured_bytes: Optional[int]`, `byte_budget: int`, `measured_label: str = ""`, `guard: str = ""`, `needs: str = ""`, `provenance: str = ""`, `measured: bool = True` (`__post_init__`: `measured_bytes is None` ⇒ `measured=False`, label `UNMEASURED`). **No path, glob, or age fields.** `NO_OWNERSHIP_CLASSES = {journald-vacuum-keep-1GiB, user-caches}` (`:152`); `LANE_OWNED_CLASSES` = everything else (`:371-373`) ⇒ `ephemeral-dir` IS lane-owned ⇒ `resolve_ownership("ephemeral-dir")` without verdicts ⇒ `OWNERSHIP_UNKNOWN` ⇒ fail-closed (`:155-166`). `CLASS_KEYS` `:374`, `BUDGET_TABLE_BY_KEY` `:376` (derived at import), `entry_for()` `:380`, `evaluate_class()` `:425`, `select_for_action()` `:462`; `EXPECTED_POLICY_VERSION = "1.3.0"` `:111`; `DEFAULT_POLICY_PATH` `:114`.
**Ownership vocabulary (exact values):** `OWNED_BY_LIVE_LANE`, `OWNED_BY_DEAD_LANE`, `OWNERSHIP_UNKNOWN`, `NOT_OWNED` (`disk_reclaim_eligibility.py:238-241`), plus `NOT_APPLICABLE` (`:271`; declared locally in the budget module `:150`). Registration: `EXACT_REGISTERED`, `REGISTERED_ANCESTOR`, `REGISTERED_DESCENDANT`, `NOT_REGISTERED` (constant `REGISTRATION_UNREGISTERED`), `ABSENT`, `AMBIGUOUS`, `UNKNOWN` (`:194-210`). Liveness: `ALIVE`/`DEAD`/`UNKNOWN` (`:212-214`). Verdicts: `RECLAIMABLE`/`REFUSED`/`REFUSED_UNKNOWN` (`:300-302`). **Correction to design.md §5.3:** the names `OWNERSHIP_LIVE_LANE`/`…_UNREGISTERED` are CONSTANT names, not values; the values are above.
**Velocity (`disk_velocity.py`):** contract `disk-velocity/v1` `:161`; window 6 h `:171`; min samples 4 `:173`; sustained 2 `:175`; cadence 3600 s `:177`; ref peak 13.9 GiB/h `:179`; headroom 0.5 `:181`; horizon 6 h `:189`; `KNOWN_EVENT_KINDS` `:210-215` = `stage-tree-cut`, `run-residue`, `test-leak`, `stage-tree-superseded`; `VELOCITY_EVENT_DEFAULTS` `:223`; `evaluate_velocity()` `:797`; `DiskEvent.as_dict()` keys `:542-564`; `parse_event` `:567`, `parse_events` `:610`; events file `$XDG_STATE_HOME/ensemble/disk-events.json` (worker-cited 🟡). `[AV][J]`
**Drift tripwire (the sibling pattern to mirror):** `tests/unit/test_disk_class_budget.py::test_drift_tripwire` `:281-323` — class-key SET equality (`missing=`/`extra=`), per-class **byte-budget parity**, **measured-size parity**, skipped when the policy frontmatter version ≠ `EXPECTED_POLICY_VERSION` (a trap: a doc bump without the constant bump silently disables the tripwire). `[AV]`

### 2.3 [PENDING-SIBLING-CONFIRM] — exact questions (our module works under the UNCONFIRMED assumption stated)
| # | Question (exact) | Our unconfirmed assumption |
|---|---|---|
| S1 | "Our `.ephemeral/<agent>/` roots live INSIDE registered checkouts, so `resolve_registration()` returns `REGISTERED_DESCENDANT` and `decide_reclaim_eligibility()` blocks every candidate (`disk_reclaim_eligibility.py:768-772`, `:1481-1484`). We will not hand-build a `NOT_REGISTERED` resolution. Do you accept the narrow LOCAL override — `decide_ephemeral_eligibility()` calling `decide_reclaim_eligibility()` and overriding ONLY the registration blocker under six recorded conditions (verdict exactly REGISTERED_DESCENDANT; unit under a `.ephemeral/` segment; `git check-ignore` says ignored; `git ls-files` says untracked; unit not itself a registered path; no other blocker and no unknown) — or do you want a class-scoped 'registered managed root' concept inside `resolve_registration`?" | Local override (§3.4); never for a registered non-canonical worktree. |
| S2 | "We do not run `evaluate_liveness()` on a residue unit (its progress-file leg is structurally UNKNOWN for a residue file, `:983-1089`). We protect units with the ownership leg, the OWNER's live-ness via `disk_inflight_detector.py` `ENGAGED_INSTANCE_STATES` (`:535`) / `DEFAULT_IDLE_GRACE_S` (`:589`) / `RECENT_LANE_WINDOW_HOURS` (`:612`), and a creator-PID marker file (the `scripts/pytest_scratch.py:99-130` precedent: an unmarked dir is never deleted). Do you accept that scope?" | Accepted scope; an unmarked unit is never reclaimed. |
| S3 | "`select_by_bytes()` orders candidates LARGEST-FIRST (`:1398`). Our class's removal order is OLDEST-FIRST. Do you accept that we keep our oldest-first removal order over the set `select_by_bytes()` returns, or must the order live inside `select_by_bytes()`?" | Oldest-first over the returned set. |
| S4 | "Which file/transport does our janitor append its `run-residue` event to (`$XDG_STATE_HOME/ensemble/disk-events.json`?), and is append-only correct there?" | Append to that file in the `DiskEvent.as_dict()` shape. |
| S5 | "How does a `scripts/maintenance/` module obtain the `wt.active.*` / `wt.claim.*` census rows `lane_ownerships_from_kv_rows()` consumes? The READER is ours to supply; if none exists outside the daemon, must the janitor run daemon-side?" | **No reader exists yet ⇒ the ownership leg cannot be evaluated ⇒ the class reclaims NOTHING (fail-closed).** This blocks removal-enablement, not measure-only. |
| S6 | "Our exit code 3 = census-incomplete (nothing considered); `retire_stage_trees.sh` uses 2/4/5 for usage/now-held/removal-failure. Is 3 acceptable?" | Use 3; reserved for census-incomplete. |
| S7 | "The registration is an **EDIT of your reserved `ephemeral-dir` row** (`disk_class_budget.py:333-344`), not an inserted second key. Do you accept an in-place edit, with `byte_budget` left at `0` until the Emperor's class ruling?" | In-place edit; `byte_budget` untouched until ruled. |

---

## 3. ITEM 3 — THE JANITOR AS A CLASS (`scripts/maintenance/disk_class_ephemeral.py`) `[J]` + architect adjudications

### 3.1 Class identity — **consume `ephemeral-dir`; never author a second class**
ONE class row (`class_key="ephemeral-dir"`), EDITED in place (F1). The per-subtree allocation and the age policy live in OUR module; the class row's `provenance` names it. No second table of numbers: the RULE is one string in `provenance`; the NUMBERS are derived at runtime from `entry_for("ephemeral-dir").byte_budget` and aliases of existing sibling constants.

### 3.2 Per-subtree allocation + AGE policy
- **Equal share, derived:** `share_i = floor(B / n)`, `B = entry_for("ephemeral-dir").byte_budget` (read at runtime, never hardcoded), `n` = observed `.ephemeral/<agent>/` subtrees; the remainder is class headroom, never allocated. No proportional reallocation (a budget authorizes bytes, never taking another lane's). 🟡 equal share is a policy choice.
- **Age = `now − max_descendant_mtime(root)`** (`disk_reclaim_eligibility.py:1814`; the root's own mtime is CLOBBERED, `:1817-1821`); unit age = `now − st_btime(unit)`, `st_mtime` fallback **recorded in the receipt**.
- **Thresholds — each an ALIAS of an existing house constant:** universal floor `DEFAULT_STALE_AFTER_S` = 6 h (`:308`); `run-logs`/`junit-output`/`coverage-output`/`bulk-evidence` = `RECENT_LANE_WINDOW_HOURS` = 24 h (`disk_inflight_detector.py:612`); `scratch` = count rule `DEFAULT_KEEP = 3` newest dead units/root (`scripts/pytest_scratch.py:75`, `:196-210`). A file younger than the floor STAYS; the receipt names it `below_floor` with bytes + age; no override.

### 3.3 Reclaim ordering
Unit = the **deepest classified leaf** (a dated run directory reclaimed atomically, else a single file) — never the `.ephemeral/<agent>/` subtree, never the agent dir. **Oldest-first** by unit age (btime, mtime fallback), tie-break path lexicographic. Bound = the class **EXCESS only** (`measured − byte_budget`, ceiling from `compute_ceiling_budget` `:1347`); we REMOVE in our order over the set `select_by_bytes()` (`:1381`) returns. 🟡 `select_by_bytes` re-sorts largest-first ⇒ the set can differ from the oldest-first prefix (S3).

### 3.4 Live-lane protection — five legs, all the sibling's, none reimplemented
1. **OWNERSHIP** — `evaluate_lane_ownership` (`:1091`) over `lane_ownerships_from_kv_rows` (`:1255`) with `census_complete = census_read_is_complete(rows)` (`:1244`). LIVE ⇒ blocker; UNKNOWN ⇒ refusal; DEAD ⇒ permissive note; NOT_OWNED ⇒ permissive **only on a complete census**. **`census_read_is_complete` False ⇒ the WHOLE pass is a NO-OP (exit 3)**; empty and unreadable are distinguished and BOTH fail closed.
2. **LIVENESS** — the OWNER's live-ness via the in-flight detector (`ENGAGED_INSTANCE_STATES :535`, `DEFAULT_IDLE_GRACE_S :589`, `RECENT_LANE_WINDOW_HOURS :612`) **plus** the unit's creator-PID marker. `evaluate_liveness()` is NOT applied to residue units (structurally UNKNOWN ⇒ permanent no-op) — S2.
3. **UNPUSHED** — evaluated **for real** on the containing checkout (`evaluate_unpushed_commits` `:1297`, per-tree `origin/latest..HEAD`); PRESENT ⇒ blocker; UNKNOWN ⇒ refusal.
4. **CLEANLINESS = trackedness probe** — `git ls-files` (tracked ⇒ `clean=False`, blocker "durable content misfiled") + `git check-ignore` (not ignored ⇒ blocker).
5. **REGISTRATION** — `resolve_registration` (`:727`) puts every in-checkout unit at `REGISTERED_DESCENDANT` ⇒ blocked (`:1481-1484`). **Architect ruling: LOCAL OVERRIDE** — `decide_ephemeral_eligibility()` calls the sibling with the worktree verdict, then overrides ONLY the registration blocker, ONLY when all six S1 conditions hold, and NEVER for a registered non-canonical worktree (the giter's `git worktree remove` owns that tree's lifetime). The receipt records the raw verdict, the override reason code and the clause. 🔴 This is the one place a sibling veto is relaxed; the sibling-owned alternative stays S1.

### 3.5 The owner's-lifecycle tap vs the pump
**TAP** = the owner's **terminal event** in `promote_outcome`'s vocabulary (`TERMINAL_EVENT_NAMES :36`, `is_terminal_event :101`, `resolve_outcome :147`); the unit's marker names the owning lane. **PUMP** = a bounded safety net that may reclaim only when (a) the tap fired, (b) the unit is over its share / the class over budget, (c) every §3.4 leg passes. **The pump may never:** reclaim on age or size alone; reclaim because an owner is QUIET (silence is not a terminal event); reclaim an untapped unit; touch a tracked file or any `.agents/` path; write to git; delete the `.ephemeral/` ROOT (leaves only); reclaim to satisfy a percentage; reclaim a registered non-canonical worktree's `.ephemeral/`. **Root set** = the canonical checkout's `.ephemeral/` + roots outside the registered-worktree set (plain clones, dev/demo) — worktree-rooted `.ephemeral/` dies with the worktree at Close Gate. 🟡 a lane that dies without a terminal event leaves residue (that IS the sibling's `run-residue` class).

### 3.6 `--apply` gating (mirrors `retire_stage_trees.sh` AS MERGED, F1)
Default **dry-run**; `--apply` explicit; `--json` machine output; **no ceremony flag** (the sibling's `--ceremony-closed` is a legacy no-op; the eligibility verdict IS the condition). `--apply` is necessary but NOT sufficient: a candidate acts only if verdict `RECLAIMABLE` AND tap seen AND age ≥ class threshold and ≥ floor AND class OVER budget. **`--apply` re-checks immediately before each removal** (census, marker PID, trackedness/ignore) ⇒ last-moment refusal (rc=4), pass continues. Dry-run contract per candidate: path, bytes, class, owner lane, age (+btime/mtime provenance), tap seen, verdict, `blockers[]`, `unknowns[]`, `notes[]`, raw registration verdict + override code; class header (key, `byte_budget`, measured, share, excess, ceiling); summary (selected bytes, remaining, `skipped[(path, reason)]`). Exit codes 0 ok / 2 usage / **3 census-incomplete** / 4 became-unsafe / 5 removal-failed (S6).
**Architect addition — structural interlock:** `--apply` **refuses (rc=2) while `byte_budget == 0`**: no ruled budget ⇒ no removal. The Emperor's class ruling is the activation switch; v1 ships **MEASURE-ONLY** (measure + report + `run-residue` event). Rationale: with 0 the sibling's semantics select EVERYTHING as over budget; one guard failure would then be a deletion. A deliberate "0 = reclaim all residue" ruling would need a different row shape and is out of v1.

### 3.7 Event emission + census obligation + the registration patch + merge order
- **Events:** exactly `DiskEvent.as_dict()`'s five keys (`kind`, `bytes_total`, `bytes_per_hour`, `observed_at`, `detail`) in a `{"events": [...]}` envelope; **ONE kind: `run-residue`** (a CONSUME kind), `bytes_total` POSITIVE = measured residue standing after the pass; no `bytes_per_hour`. No invented kind (`parse_event` EXCLUDES unknown kinds, `:577-578`); **not** `test-leak` (its 0.4 GiB/h default is pytest's figure); **no reclamation event** (the only reclaim kind `stage-tree-superseded` is stage-tree-named, −1.16 GiB default; freed bytes are visible in the sample band). Append-only (S4). 🔴 Named gap: a per-run-growing `.ephemeral/` is leak-shaped and no existing kind names it honestly — the sample band still catches the rate.
- **Census edits (ALL required for a new file under `scripts/maintenance/`):** (1) `scripts/upgrade/executor_family.sh` `executor_family_paths()` heredoc `:99-122` + one line — NOT in `executor_family_exec_paths()` (mode 100644; precedent `disk_inflight_detector.py`); (2) the daemon mirror `EXECUTOR_FAMILY_PATHS` (`daemon/tools/upgrade_journal.py:5276` @ origin/latest) — same path, same position (byte-parity leg); (3) `tests/unit/test_disk_executor_family_declaration.py` `NEW_MEMBERS` (`:34-41`) + `NON_EXEC_NEW` (`:43-47`) + docstring list; (4) re-pin via `bash scripts/bump-pipeline-floor.sh <sha>` at MERGE time (ONE sha ⇒ `PIPELINE_SCRIPTS_REV` `lib.sh:105` + `PIPELINE_SCRIPTS_FLOOR_COMMIT` `upgrade_tools.py:4932`; the bumper requires 40-hex, resolvable, ancestor-of-HEAD, stamp coverage EMPTY); (5) no `.sh` wrapper; (6) the census is STRICT (`executor_family.sh:141-143`); (7) our tests live under `tests/unit/` ⇒ no declaration.
- **Merge-order rule (binding):** (1) merge `origin/latest` (`772d1e8cb`) into `feature/ephemeral-split` — EXPECT a conflict in the `executor_family_paths()` heredoc; carry BOTH sets; (2) apply patches (a)/(b)/(c) below; (3) commit the family growth; (4) `bump-pipeline-floor.sh <that sha>`; (5) commit; (6) slot at push time (never v0.32.26). Re-pinning BEFORE the grown family exists is refused by the bumper's coverage gate. `disk_class_budget.py` does NOT exist on our base (`HEAD:scripts/maintenance/disk_class_budget.py` ⇒ absent) — the edit can only be applied after the merge. `[J][AV]`

**(a) `scripts/maintenance/disk_class_budget.py` — EDIT the reserved row (`:333-344` @ origin/latest; apply by content):**
```diff
     BudgetEntry(
         class_key="ephemeral-dir",
         measured_bytes=None,
         byte_budget=0,
         measured_label="UNMEASURED",
-        guard="reserved — class name held for the .ephemeral/ commission; no budget "
-        "and no janitor rule invented here",
-        needs="owned by the .ephemeral/ commission (5f863964)",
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
+        "precedent, disk_class_budget.py:355-361); owned by the .ephemeral/ "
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
`byte_budget` stays `0` — the number is the Emperor's, not ours; 0 keeps the revision guard's `"ephemeral-dir": 0` pin true.

**(b) policy doc `agents/ari/skills-template/resource-threshold-response.md` — Class 10 (`:202-206`) + table row (`:301`); budget cell stays the bare integer `0`, measured stays `UNMEASURED`** (this is a PROMPT ARTIFACT — DB-versioned, human-session-only approval lane; it is a **SEED**: the live `skill_bank` row re-seeds only when `agents/ari/skill-set.yaml`'s `version` changes, `skill/models.py:749-761`): `[J]`
```diff
 ### Class 10 — the `.ephemeral/` class name — UNMEASURED
-- Guard: reserved — the class name is held for the .ephemeral/ commission; no budget and no janitor rule are invented here.
-- Unblock ruling: owned by the .ephemeral/ commission (5f863964).
-- Budget: 0 — none; the name is reserved, no budget invented.
-- Growth rate: undefined — the reservation carries no rate until its owning commission rules.
+- Guard: the class is REGISTERED (the reservation is the registration); never reclaim a live lane's subtree — the ownership gate, the marker-PID liveness gate and the owner's terminal event all apply, and ANY UNKNOWN leg refuses. A tracked file under `.ephemeral/` is durable content misfiled and is never reclaimed. The D4 protect class stands.
+- Unblock ruling: owned by the .ephemeral/ commission (5f863964) — the class is registered and the janitor rule is written; the BYTE BUDGET is the .ephemeral/ commission (5f863964)'s to rule, not invented here.
+- Budget: 0 — no bytes are authorized until the .ephemeral/ commission (5f863964) rules one; under the sibling's semantics "any bytes are over budget", so the budget gates the SELECTION only, and every reclaim still passes the guards above.
+- Growth rate: undefined — the class is UNMEASURED; the per-subtree allocation and the age policy live in `scripts/maintenance/disk_class_ephemeral.py` and are derived from the class byte budget, never authored here.
-| `ephemeral-dir` | the `.ephemeral/` class name | UNMEASURED | 0 | none — name reserved, no budget invented | reserved — class name held for the .ephemeral/ commission; no budget and no janitor rule invented here | owned by the .ephemeral/ commission (5f863964) |
+| `ephemeral-dir` | the `.ephemeral/` class name | UNMEASURED | 0 | no bytes authorized until the .ephemeral/ commission (5f863964) rules the byte budget; the per-subtree allocation and the age policy live in `scripts/maintenance/disk_class_ephemeral.py` | never reclaim a live lane's subtree (ownership + marker-PID liveness + the owner's terminal event); any UNKNOWN leg refuses; a tracked file under `.ephemeral/` is never reclaimed; the D4 protect class stands | owned by the .ephemeral/ commission (5f863964) — registered; the byte budget is pending the commission's class ruling |
```
**Version ruling: NO bump now (stays 1.3.0)** — key unchanged ⇒ ten rows in order (`test_budget_table_has_ten_rows_and_the_pinned_budgets` holds); `byte_budget` 0 ⇒ the pin holds; UNMEASURED ⇒ measured parity holds. The doc must KEEP the substring `".ephemeral/ commission (5f863964)"` (guard `:149`) and must NOT contain `"Emperor class ruling"` (guard `:130-138`; write "the Emperor's class ruling"). **When the budget ruling lands, the bump to 1.4.0 is MANDATORY and touches FOUR files together:** doc frontmatter; `agents/ari/skill-set.yaml` `version` (this is what re-seeds the LIVE row); `EXPECTED_POLICY_VERSION` (`disk_class_budget.py:111`); the guard's pinned budgets dict. 🔴 **The trap:** bumping the doc without the constant makes the drift tripwire's skip predicate fire (`test_disk_class_budget.py:281-291`) — the guard silently stops guarding while the suite stays green (POK `plan-body-ledger-agreement`).

**(c) executor-family additions** (order must equal the shell list — the byte-parity leg compares them):
```diff
--- a/scripts/upgrade/executor_family.sh
+++ b/scripts/upgrade/executor_family.sh
@@ executor_family_paths()
 scripts/maintenance/promote_outcome.py
+scripts/maintenance/disk_class_ephemeral.py
 scripts/maintenance/run_disk_inflight_detector.sh
--- a/daemon/tools/upgrade_journal.py
+++ b/daemon/tools/upgrade_journal.py
@@ EXECUTOR_FAMILY_PATHS
     "scripts/maintenance/promote_outcome.py",
+    "scripts/maintenance/disk_class_ephemeral.py",
     "scripts/maintenance/run_disk_inflight_detector.sh",
--- a/tests/unit/test_disk_executor_family_declaration.py
+++ b/tests/unit/test_disk_executor_family_declaration.py
@@ NEW_MEMBERS
     "scripts/maintenance/retire_stage_trees.sh",
+    "scripts/maintenance/disk_class_ephemeral.py",
 )
@@ NON_EXEC_NEW
     "scripts/maintenance/promote_outcome.py",
+    "scripts/maintenance/disk_class_ephemeral.py",
 )
```

### 3.8 Architect adjudications of the janitor worker's open questions
1. **Registration override** → LOCAL, receipt-recorded, six conditions, never for a registered non-canonical worktree (S1 stays open for the sibling's preferred shape).
2. **Marker file** → router-owned sidecar (the router is the only component that knows `agent_id`, design.md §2.1), dot-prefixed and excluded from listings; **scoped to the removal-enabled revision (v1.1)**; v1 ships with "no marker ⇒ not reclaimable" (inert by construction under measure-only).
3. **Ship before the budget is ruled?** → **MEASURE-ONLY**, enforced by the `byte_budget == 0` interlock (§3.6). The S5 census-reader gap also blocks removal — it does not block measuring.

---

## 4. ITEM 4 — THE MANIFEST: TWO LAYERS + FAIL-SAFE `[M]`
**Ruling:** merge = **class-keyed overlay on `id` over ONE merged rule list**, then most-specific-wins (segments → literal-prefix length; exact tie → project over default; a differing-durability tie inside one layer ⇒ fail loud). A project entry with a known `id` REPLACES the default entry **field-wise** (omitted fields inherit); an unknown `id` ADDS a class; **omitting a default class leaves it in force — omission is never a disable.** **UNMATCHED → DURABLE** in both layers.
- **Opt-out is explicit:** `class: durable` re-declaration of the same `id` (keeps patterns + audit trail), or `class: disabled` + required `reason:`/`disabled_by:` **and the loader verifies no other effective pattern re-matches the disabled class's patterns with differing durability** (else the disable is a lie).
- **Asymmetry (fail-safe made mechanical):** a project may tighten (→ durable) freely; may loosen (→ ephemeral) ONLY with a `regenerability_test` block — fail loud without it.
- **Version:** every log/tool/gate line renders ONE token `manifest=default:<dv>+project:<pv>` (`project:none` when absent); `project_version` must be ≥ `default_version` on the MAJOR — lower ⇒ fail loud.
- **Broken project layer (architect ruling):** the default does **NOT** rescue routing — the router routes nothing (all durable), the gate REFUSES every anchored path it cannot classify, LOUDLY (daemon WARN once per root per process + a visible note on affected write results + the refusal names the manifest path and the parse error). Rationale: routing by a vocabulary the project did not choose is the "agent's files vanished" failure design.md §9.4 names. 🟡 blast radius: in this repo, effectively every commit until the one-file fix.
- **Q-C/Q-D answered:** no `.agents` anchor ⇒ no manifest ⇒ redirect no-op AND the gate has nothing to classify ⇒ **no refusal** (it refuses only anchored paths).

**How the default ships — (A) inside the daemon:** `daemon/services/ephemeral_default_manifest.py` exposing `DEFAULT_MANIFEST_YAML: str` (a YAML **string**, so both layers share ONE parser/validator) + `DEFAULT_MANIFEST_VERSION`. Zero `stage.sh` change (REQUIRED trio `:312` untouched; no new manifest sha / integrity leg), zero executor-family impact (the router is not a family member), version-locked to the interpreter that reads it. Rejected: (B) packaged data file (`ensemble.spec` `datas` `:9` + copy step + sha + integrity leg — real machinery for version-locked content); (C) under `agents/` (prompt artifacts are DB-versioned and runtime-write-refused; the tree is the seeding loader's).
**Drift tripwire (sibling pattern):** `tests/unit/test_ephemeral_default_manifest_doc_parity.py` — parse `DEFAULT_MANIFEST_YAML` with the SAME loader; extract the fenced ```yaml block from the shipped guideline `docs/guidelines/guideline-ephemeral-split.md` anchored by `# ephemeral-default-classes-v1`; assert id SETS equal, (id → durability) MAPS equal, doc version == `DEFAULT_MANIFEST_VERSION`, every id has a one-line description. Patterns are NOT restated in the doc (they are pinned BEHAVIOURALLY by the router's classification tests). Mutation-proof: the pack must go RED on a seeded doc row the manifest lacks.
**Content:** the leader's folded **Manifest class list v1** (`inventory.md:288-345`, F3) — `[PENDING-CLASSIFICATION]` rows ship as `durable` with a `pending: true` marker so the amendment is a visible diff. 🟡 `**/*.log` is already ignored by `.gitignore:58` — routing it yields no diff-shrink benefit while duplicating the file; keep it in the manifest for completeness but do not count it toward the estimate.

---

## 5. ITEM 5 — KILL-SWITCH `ENSEMBLE_EPHEMERAL_REDIRECT` — the leader's flag is CORRECT: D-7 is a defect `[C]`
**No value of the switch may yield report-only.** The planner's §9.2 (flag `0` ⇒ gate report-only) contradicts its own §9.3 ("always on") and the test strategy (`test-strategy.md:144/:275` pin §9.3, M-GUARD-3) — body wins; strike §9.2's report-only clause. Implementing the prose would let an env var silently disarm the security layer.

| Value | Router | Tripwire | Reconciler | Gate | Loudness |
|---|---|---|---|---|---|
| absent / `"1"` | ON | ON | ON | **ENFORCING**; fix line = "the router maps it" | one INFO status line at startup |
| `"0"` | OFF | ON (trigger only) | OFF | **STILL ENFORCING** (same refusal set); fix line = manual `mkdir -p .ephemeral/<rest> && mv …` | **ERROR at startup** (`redirect=off, operator acknowledgement, gate=enforcing`); health field `ephemeral_redirect:"off"` on the status surface (`daemon/api.py:7175`); per violation = refusal + journal row + WARNING |
| garbage (`yes`, `off`, `false`, ` 0`, `00`) | treated as **ON** | ON | ON | ENFORCING | ERROR at startup naming the literal; never silently parsed |

- **Fail-safe default = ON** (absent ⇒ ON). Read **once at daemon start from the daemon PROCESS environment**; the bash tool-call `env` overlay is NOT a channel (the `ENSEMBLE_FENCED_TEST_CONTEXT` ambient-only precedent, `bash.py:1379-1387`) — an agent cannot flip it. `[AV]` for the precedent.
- **Stricter when off?** Not wider in refusal set — the same paths are refused — but **louder** (ERROR vs INFO) with the fix line switching to manual. "The tree becomes uncommittable" (design.md §9.2) holds only if the refusal is unactionable; it names the mirror, so the agent relocates and commits.
- **Break-glass**, if the leader insists on one: a DB-backed operator-settings surface with an operator role — never an env var. The true escape hatch is disk-first: fix the manifest in the worktree, commit the fix.
- Guideline trigger: "kill-switch whose absence means ON" (`docs/guidelines/README.md:41-43`) — the guideline must state these three rows verbatim.

---

## 6. ITEM 6 — CREDENTIAL-GATE INTEGRATION `[AV][C]`
- **Verified:** the sweep is a **pytest tree-walk gate, test-time only** (`tests/unit/test_credential_literal_scan.py`, 1,379 lines; `tracked_files()` `:545` via `git ls-files -z`; `scan_tree()` `:557`; `_TREE_SCAN` `:591`; `password_candidates()` `:894`; `PINNED_NET_SHAPES` `:164` = nine shapes; census `>1000` at `:1000`/`:1367`). **No CI / pre-commit / hook runner exists in tree** (`.github/`, `.githooks/`, `.pre-commit-config.yaml`, `core.hooksPath` all absent `[AV]`). **The ONLY runner is the pack** `test/packs/credential_literal_scan_test.sh` (~54 s), registered at `.agents/tester/PACKS.md:6320-6328`. **Nothing in the release lane runs it** — `stage.sh` runs only PyInstaller (`:272`); the payload excludes `.agents/` (`:487`).
- **Ruling — WHERE the extension must live:** the classifier and the `.ephemeral/` enumeration move to a **daemon module** (`daemon/services/credential_literal_scan.py`); the test imports it — ONE truth. An extension that stays inside the pytest module is test-only theatre. `.ephemeral/` = a merged SECOND enumeration (`REPO_ROOT/.ephemeral` rglob) with source-tagged entries and SEPARATE census counters (`ephemeral_files`/`ephemeral_text_files`); the `>1000` non-vacuity assertion stays on the tracked set; the ephemeral assertion's predicate is "the enumeration RAN" until the router is live; the ephemeral set is scanned FRESH each call (it mutates while a lane runs); plus the nine-shape ephemeral control AND the negative control (untracked non-ephemeral paths stay uncounted).
- **What runs it in the release lane — plainly:** nothing today. Minimal honest steps, in order: (a) **giter pre-merge leg** — run the pack in the lane tree before `merge --no-ff` (the quiescence slot, `workflow.md:96`), riding the C2 ceremony amendment already required for `:102`; (b) **stage-time tracked sweep** in `stage.sh` (~54 s; the stage tree has no `.ephemeral/`, so the ephemeral enumeration is vacuous there by construction); (c) **accepted residual** — `.ephemeral/` in long-lived roots is scanned only when someone runs the pack there.
- **Write-time refusal (never-write-the-value) — DEFERRED; precondition:** the classifier must be importable daemon code (the module move above is A3's stated precondition, design.md §6.3). A runtime consumer in the write path (or in the bash tripwire) then calls the same classifier on the bytes about to be written. 🟡 until then, `.ephemeral/` secrets in long-lived roots are caught only by (a)/(c).

---

## 7. ITEM 7 — THE READ SIDE + THE WALK ALLOWLIST `[M][AV]`
- **`read_file` — shadow by NEWER, not by presence (supersedes design.md §2.6.1 / D-6).** Let C = committed path, M = mirror (computed from the path's `.agents` anchor; manifest-INDEPENDENT). M absent ⇒ read C (byte-identical to today). M present, C absent ⇒ read M. Both present ⇒ compare `st_mtime_ns`: M newer ⇒ read M (shadow); C newer ⇒ read C (a `git pull`/checkout rewrites the committed file and bumps its mtime — the stale-copy hazard resolved); tie ⇒ read C. Why not a content hash: it answers "same?", not "newer?", and needs a new persistence surface; `st_mtime_ns` is the house's own invalidation trigger (`filesystem.py:348-352`, `:451-452`). Header line (preserving `:1467`): `File: <mirror> (<n> lines total) [ephemeral shadow of <committed>]` / `[committed copy is newer than <mirror>; mirror ignored]` / `[mirror and committed copy share an mtime; committed copy used]`; no mirror ⇒ unchanged. 🟡 `cp -p`-style writes can preserve an old mtime (residual, disclosed).
- **`list_directory` — union, same rule:** `+` means "the mirror shadows this entry" (M newer); appended LAST after `/`, `@`, `*` (`:1382-1387`); `_full_doc_` (`:1412`) states it.
- **`glob_files`/`grep_files` — v1 = allowlist only, NO walk-root union** (Q-D ruled: the union changes `_bounded_walk` `:1110`, the capped traversal born of the 2026-09-23 16 GB walk incident).
- **Copy-on-write for `edit_file` — CONFIRMED with three amendments:** the redirect sits between resolve (`:2458`) and `check_write` (`:2466`), so the record capture, the lock (`:1758`), the CAS (`_atomic_write_bytes(lock_target, …, cas_expected=record.raw)` `:2851`) and the rollback (`:2870`/`:2887`) all operate on the mirrored path. (1) **Seed** the mirror from the committed bytes via `_atomic_write_bytes` (`:1819`) AT THE REDIRECT HOOK — before `check_write` AND before record capture (else every edit raises `STALE_CONTENT`); preserves every CAS precondition. (2) Rollback restores the MIRROR's pre-edit bytes; the committed original is never a rollback target. (3) A durable write over an existing mirror bumps the committed mtime ⇒ the read rule prefers the committed copy; the orphaned mirror is reclaimed by the janitor (disk cost only).
- **`WALK_ALLOWED_HIDDEN_DIRS` (`filesystem.py:142-144`; pin test `tests/unit/test_filesystem_walk_guardrails.py:160-197`):** add `.ephemeral` **CONTEXTUALLY, not flat** — a candidate named `.ephemeral` is traversable only when it is the **sibling of a `.agents` directory** (`(current / ".agents").is_dir()`), so `<checkout>/.ephemeral` is walkable and `<checkout>/src/.ephemeral` is not; exact-name matching preserved (near-misses `.ephemeral-x`/`.ephemerals` stay pruned — add them to the pin test). **Bounded by:** `WALK_MAX_DEPTH=10` (`:145`), `WALK_MAX_FILE_COUNT=10_000` (`:146`), `WALK_MAX_FILE_SIZE_BYTES=1_500_000` (`:147`), `WALK_TIMEOUT_SECONDS=20.0` (`:148`), `WALK_MAX_MATCHES_PER_CALL=10_000` (`:149`). **Plus a REQUIRED mirror sub-budget** (files + bytes) with its own `stopped_reason` (`ephemeral_budget`): the walk sorts `dirs[:]` (`:1192-1198`) so `.agents` precedes `.ephemeral` today — an ordering accident, not an invariant; a repo-root `**/*` glob ALREADY exceeds the 10,000 cap (18,110 tracked), so without the sub-budget the mirror moves the truncation point INTO the committed tree's share. The binding constraint on the mirror is the 20 s wall clock and the 1.5 MB per-file grep cap, not depth (mirror depth ≈ 4). **No opt-in** — the mirror must be findable by a plain grep or the agent cannot find what it just wrote. `[M][AV]`
- **Stale-anchor interaction** (POK `skill-scope-01-anchor-is-stale-tree`): project-scoped grep/glob anchor to the stale main checkout, so a mirror written in a worktree is invisible to them (pre-existing); `read_file`/`list_directory` are unaffected (they resolve against the agent-supplied `workdir`). The mirror root MUST stay anchor-derived (design.md §2.2), never `project.main_directory`-derived. Out of scope; recorded.
- **Inventory-surfaced must-not-break for this item:** the LCA census classifier, the prompt-section regex, and the deny-list symmetry (F6).

---

## 8. ITEM 8 — THE STAGE-ONLY RELEASE LEG + WHAT THE SPLIT BUYS `[M][AV]`
**Exact sequence** (nothing may claim the split is live before a promote):
1. **Merge `origin/latest` into `feature/ephemeral-split` FIRST** (41 commits ahead). L1 tip-identity requires HEAD == the integration tip (`non-tip-tree` ⇒ exit 78).
2. **Resolve the executor-family conflict ONCE in the merge** — carry BOTH sets in the `executor_family_paths()` heredoc (incl. `disk_class_ephemeral.py`); the merge commit must CONTAIN the complete heredoc (coverage verifies each declared path exists at the stamp).
3. `bash scripts/bump-pipeline-floor.sh <MERGE_SHA>` — the single writer for `PIPELINE_SCRIPTS_REV` (`lib.sh:105`) + `PIPELINE_SCRIPTS_FLOOR_COMMIT` (`upgrade_tools.py:4932`); never hand-edit either.
4. `scripts/bump_version.py` → a BUMP commit on top (it runs `uv sync` AFTER the edits — run it as its own commit; verify a clean tree before tagging).
5. **Resolve the slot AT PUSH TIME.** `v0.32.26` is TAKEN (`refs/tags/v0.32.26` → `49411714d` `[AV]`). Re-check with `git ls-remote --tags origin` immediately before tagging; never `git fetch --tags`; never push `--tags`.
6. **Annotated tag AT THE BUMP commit:** `git tag -a <slot> <BUMP_SHA>`.
7. **Push by explicit refspecs only:** `git push origin <branch>:refs/heads/latest` and `git push origin refs/tags/<slot>:refs/tags/<slot>`. Never force-push.
8. `VERSION=<slot> bash scripts/upgrade/stage.sh <target>` — VERSION explicit; `git describe --tags --exact-match HEAD` must equal VERSION (`:203-207`); staging never flips `current` (`:78`); rollback = discard the staged dir.
9. `stage_scripts_pin_advance` (`executor_family.sh:653`; `stage.sh:1081-1121`) — a foreign-clone pin refuses ⇒ the stage refuses (exit 78).
10. **NO PROMOTE.** The nonce ceremony is a separate act.

**MAY claim:** "built, tagged and staged at `<slot>`; the payload carries the router, the two-layer loader and the default manifest"; the stage receipts. **MAY NOT claim:** "the split is live"; "agents' writes are redirected" (the live daemon is still the previous release); "the diff is smaller" (the tracked tree is unchanged by construction).

**Post-split commit cadence (the Emperor's second goal):** BEFORE — a results-only commit lists `.agents/tester/RESULTS/<run-dir>/…` bulk in `git show --stat` (e.g. `001aa21e3` 2,040 files). AFTER — none of those paths (`git show --stat <sha> | grep -c '\.agents/.*RESULTS/'` == 0 for a bulk-only commit); the reviewer sees the durable dated verdict `.md` (T1, by instrument), LESSONS, PACKS.md, planning `*.md`, and the code. **Honest caveat:** the ≈7,274 already-committed `.agents/` files stay (R7, no rewrite); the first release carries the entire accumulated history; the diff shrinks only for NEW writes and only after a promote. "The diff is smaller" is a claim about future flow.

---

## 9. Direct answers to the leader's (a)–(e)
- **(a) Is the bash-seam commit-intent guard sound, and what are its holes?** Sound as the PRIMARY preventive point for agent-issued commits — and the only daemon-side one — but NOT as written: it needs the **settled-index rule** (holes 1/2/6/7), the **merge-family range check** (hole 9 — the giter's landing path), the **`.ephemeral` hard rule** (hole 25), wiring at **four** seams (`bash` string + argv, `proc_run` fail-closed, `service_start`, and `doc_commit_service`'s denylist), `cwd`/env/overlay resolution (11–13), and the inert-subcommand allowlist (19). Twenty-six holes enumerated in §1.2; accepted residuals: run-time payloads (18), stash/bundle/`push <url>` egress (8/20), out-of-daemon commits (B deferred).
- **(b) What covers the 13 bash-only writers on the WRITE side?** Six layers: the `/.ephemeral/` ignore rule; the gate (refuses the commit, names the mirror, says "mv, never rm"); the reduced reconciler (NEW untracked ⇒ relocated + reported; MODIFIED tracked ⇒ report-only); the giter G2 prompt amendment; the deny-list symmetry + four code writers (F4/F6); the credential sweep extension. Honest residual: background writers' post-return re-opens and run-time payloads are caught only at the next gate/stage.
- **(c) Does the kill-switch need the semantics correction?** **Yes.** D-7 as written is a defect; exact table in §5 — `0` keeps the gate ENFORCING and makes it LOUDER; garbage ⇒ ON; no value yields report-only.
- **(d) The exact sibling-facing registration patch + merge-order rule:** §3.7 (a)/(b)/(c) + the six-step order. The sibling merged FIRST; we edit the RESERVED `ephemeral-dir` row after merging `origin/latest`; `byte_budget` stays 0 until the Emperor rules; no policy version bump until that ruling (then four files together).
- **(e) The [PENDING-SIBLING-CONFIRM] questions:** S1–S7 in §2.3, each with the unconfirmed assumption our module works under.

---

## 10. Risks — accepted / rejected
| Severity | Risk | Disposition |
|---|---|---|
| 🔴 | Classifier inversion passes force-added `.ephemeral/**` | **REJECT** — hard rule #25 is mandatory |
| 🔴 | Merge-family blind spot lets a lane leak reach `origin` with no `commit` token | **REJECT** — range check #9 is mandatory |
| 🔴 | Kill-switch §9.2 prose disarms the gate via env | **REJECT** — §5 semantics; strike §9.2 |
| 🔴 | Second class key `ephemeral-agent-artifacts` (second spec) | **REJECT** — edit `ephemeral-dir` |
| 🔴 | `byte_budget == 0` + removal path ⇒ one guard failure = deletion | **REJECT** — measure-only interlock |
| 🔴 | A bad/broken manifest fail-closes EVERY agent commit | **ACCEPT** (recoverable by a one-file fix; loud) — D-5 coupling stands |
| 🟡 | `proc_run`/`service_start` unwired until implemented; N9 fail-open must not propagate | ACCEPT for v1 wiring order; fail-closed required |
| 🟡 | Reconciler vs background writers; relocating files the agent believes are in place | ACCEPT (reported, self-correcting; gate backstop) |
| 🟡 | Registration override relaxes a sibling veto | ACCEPT (local, six conditions, receipt-recorded; S1) |
| 🟡 | No census reader for a maintenance module ⇒ ownership leg unevaluable | ACCEPT (blocks removal, not measuring; S5) |
| 🟡 | `.ephemeral/` secrets in long-lived roots until the write-time detector | ACCEPT (named residual; §6) |
| 🟡 | Walk mirror can starve the committed tree of the 10,000-candidate cap | **REJECT** — sub-budget required |
| 🟡 | Baseline numbers in the plan are stale (bf4bfde6e, not 5a4fc688b) | ACCEPT as errata (§13) — present both with timestamps |
| 🟢 | stash/bundle/`push <url>` egress; nested repos; plumbing verbs (refused outright); alias bypass until the allowlist lands; B deferred | ACCEPT |

## 11. Decisions pending (leader)
1. **B — repo-local git hook (`core.hooksPath` + `.githooks/`)**: adopt in v2 (recommended) or v1. It is the only surface covering operator/terminal/out-of-daemon commits; one `core.hooksPath` line in the shared `.git/config` covers all 64 worktrees, but it is a new infra class (Q-G).
2. **Break-glass for the gate**: none (recommended — disk-first manifest fix), or a DB-backed operator-settings surface (never env).
3. **The Emperor's byte-budget ruling for `ephemeral-dir`** — the activation switch for removal; also the four-file policy bump.
4. **`[PENDING-CLASSIFICATION]` rows** (S2/S5/S6/S11/R4/T1-size) — durable by default until ruled.
5. **Janitor v1.1 marker sidecar** written by the router — approve the write-side addition.

## 12. Open questions (architect)
- Does the leader want the `add`-under-`.agents/` trigger extension (hole 2) in v1, or the settled-index rule alone?
- Should the giter pre-merge credential leg (§6 step a) be a C2 prompt amendment or a `wt-refuse` script leg? (OQ-9 says the prompt amendment is a separate prompt-version.)

## 13. Errata for the plan set (for the planner to reconcile — not edited here)
- design.md §1.5 `tester-results = .agents/tester/RESULTS/**` → ephemeral **misclassifies 1,071 durable verdicts**; the content is the leader's fold (`inventory.md:288-345`).
- design.md §2.6.1 shadow-by-PRESENCE → **shadow by NEWER** (§7).
- design.md §2.6.3 flat `.ephemeral` allowlist → **contextual sibling-of-`.agents` + mirror sub-budget** (§7).
- design.md §3.4/§2.9 "leak gate is the backstop" → for prevention it is the ONLY daemon-side mechanism; add the settled-index rule, the merge-family range check, the `.ephemeral` hard rule, the four seams.
- design.md §5 / decisions.md §2A.5–2A.6 anchors → `origin/latest 772d1e8cb`; the registration is an EDIT of the reserved row; ownership vocabulary VALUES corrected.
- design.md §9.2 → struck (§5).
- design.md §5.5 "(6) Merge order: whichever lane merges second" → **decided: the sibling merged first; we are second**.
- plan-overview.md §1 baseline → reproduces at `bf4bfde6e`; tip numbers in F3.
- plan-overview.md T7.1–T7.3 → add "merge origin/latest FIRST" before the bump (§8).
- The mandate's "16 bash-only writers" → 13 + 3 (F2); "ceremony-closed condition" → legacy no-op on latest (F1).
- Phase 3 one-line notes naming `.ephemeral/` paths must pass `test_prompt_section_reference_integrity.py:255-273` (F6).

---
*Appendix — verified-anchor index:* `[AV]` giter `workflow.md:96/:102/:191-192`; `bash.py:1315/:1379-1390/:1506/:1516`; `proc_tools.py:1721/:1731/:2633-2651`; `doc_commit_service.py:98-104/:422/:444/:472-474`; `_systemctl_guard.py:180/:839/:950`; `filesystem.py:142-149/:909/:979/:1110/:1758/:1819/:1875`; `test_filesystem_walk_guardrails.py:160-197`; `test_credential_literal_scan.py:164/:545/:557/:591/:894/:1000/:1367`; `executor_family.sh:99-122/:141-143/:167-173`; `lib.sh:105`; `stage.sh:78/:203-207/:272/:312/:487/:650-660/:699-700`; `.gitignore:58/:68/:94-96/:98-108`; `git ls-files -- test-results` = 40; sibling @ origin/latest as cited in §2–§3. Workers' and councilors' own citations carry their marks.
