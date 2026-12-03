# ENSEMBLE-49 — Close-After-Merge: lifecycle spec

Worktree: `/home/nea/ensemble-src-wt-worktree-close-after-merge` · branch `feature/worktree-close-after-merge` · base `0f63e145d` (= `origin/latest` = v0.32.15). **STAGE ONLY — no promote.**

---

## 1. Canonical Close Gate paragraph (verbatim)

Inserted byte-identical in `agents/giter/workflow.md` (lines 98-107) and `agents/sonic-developer/workflow.md` (lines 76-85). sha256 of both copies AND of the canonical text: `02386b9f21123f366d206565a3c420728299306f096f477b41b3a69b804c7928` (2321 bytes). **AMENDED by this lane** (Leader rulings + amendments A and B, see §10): the G2 line and the VERBS line were replaced; pre-amendment sha `33c4fc28673677c149f000d1f2d7b47544d5457daf567a7a7713d87719421ce5` (1973 bytes); the other 8 lines byte-identical throughout.

```
Close-after-merge (worktree lifecycle — a task worktree is a scoped resource with a stated end: the lane that created it closes it in the same commission, right after the merge is VERIFIED. Any scope, Tiny included.)
CLOSE GATE — refuse by default; evaluate per tree, before each removal; ALL four must hold:
  G1 MERGED — `git fetch origin latest` (explicit refspec), then `git merge-base --is-ancestor <branch-tip> origin/latest` returns 0.
  G2 CLEAN — `git -C <path> status --porcelain` prints nothing. Resolve your OWN untracked files first (quiescence): commit evidence that belongs in the repo (e.g. `.agents/tester/RESULTS/*`), discard your own scratch by explicit path; never `git clean`, never `--force`. Ignored files such as .venv do not count.
  G3 OURS + UNPROTECTED — this lane created the tree (it is in my creation receipt) AND the path is none of: the canonical checkout; a `-base` tree; `ensemble-src-wt-scripts-pin`; any tree holding `latest` (see `git worktree list --porcelain`); a release-stage tree (`ensemble-src-wt-stage-*`); any protocol boundary.
  G4 UNOCCUPIED — no `/proc/*/cwd` or `/proc/*/exe` resolves under the path.
Any failure -> `wt-refuse: path=<path> guard=<G#> reason=<short>` in my report, tree left untouched, never forced.
VERBS (only when G1-G4 all pass, in this order): `git worktree remove <path>` WITHOUT `--force` (if git itself refuses, that is a refusal — report it) -> `git branch -d <branch>` (never `-D`) with merged-ness judged against `origin/latest`, not against whatever HEAD is around: `git branch --set-upstream-to=origin/latest <branch>` then `git branch -d <branch>` (with no upstream, `-d` checks the CURRENT HEAD, so a detached or stale checkout refuses or lies — never fast-forward or mutate a tree that holds `latest`) -> delete this lane's `wt.claim.<slug>` and `wt.active.<branch>.<task-id>` rows (one key per call, read-back `{}`) -> re-read `git worktree list --porcelain`.
RECEIPT (mandatory, one line per tree, closes AND refusals): `wt-close: path=<path> branch=<branch> tip=<sha8> guards=G1,G2,G3,G4 rc=<rc>` or the `wt-refuse:` line above, plus `registry: before=<N> after=<M>`.
DONE means every worktree this lane created appears in the final report as a `wt-close:` or `wt-refuse:` line. No silent deletes, no silent leftovers.
```

---

## 2. Per-file insertion table

Derived from `git diff origin/latest -- agents/` (evidence, not transcription). Line numbers are POST-edit.

| File | Anchor | What changed | Final sentence(s) verbatim |
|---|---|---|---|
| `agents/giter/workflow.md` | L98, under "Chained cleanup AFTER merge — ONE atomic sequence" | canonical Close Gate paragraph INSERTED (10 lines), then AMENDED (G2 + VERBS lines replaced) | see §1 (amended sha `02386b9f…`) |
| `agents/sonic-developer/workflow.md` | L76, after "up — no re-dispatch loop of your own." | canonical Close Gate paragraph INSERTED (10 lines), then AMENDED (G2 + VERBS lines replaced) | see §1 (byte-identical to giter, amended sha `02386b9f…`) |
| `agents/giter/rule.md` | L8 | confirm-first gets the verified-merge carve-out | "- **Confirm destructive operations** — force push, branch deletion, reset --hard require an explicit approval gate: if no approval exists in my dispatch, stop and report the blocked action as an open question — never ask the user directly (See Open questions for the orchestrator) — except `git branch -d` of this lane's OWN branch inside the Close Gate after a verified merge — the verified merge is the approval" |
| `agents/giter/rule.md` | L25 | NEW duty (the rule.md duty Phase 1 found missing) | "- **Clean up merged branches** — after a VERIFIED merge, run the Close Gate and delete the lane's own feature branch (`-d`, never `-D`); report one receipt line per tree" |
| `agents/giter/rule.md` | L48 | confirm-first carve-out | "- **Delete branches without confirmation** — even with `-d`, confirm first — except this lane's own branch inside the Close Gate after a verified merge" |
| `agents/giter/rule.md` | L115 | tool-table row re-scoped | `\| git branch -d \| Medium \| Confirm branch name; Close Gate only — never -D \|` |
| `agents/giter/tools_note.md` | L87 | worktree verb row re-scoped | "list --porcelain: pre-check + reconcile. add -b: new branch only. add: reuse. remove: Close Gate only (G1-G4), never --force (prune NO-OP). prune: foreign-only. stash push -- <files> (bare stash strands workers)." |
| `agents/giter/tools_note.md` | L90-91 | NEW: branch-delete + receipt lines; branch-delete line AMENDED (set-upstream form) | "Branch delete after merge: `git branch --set-upstream-to=origin/latest <branch>` then `git branch -d <branch>` — `-d` judges merged-ness against the UPSTREAM (origin/latest); with no upstream it checks the CURRENT HEAD, so a detached or stale checkout refuses or reports the wrong verdict. Never `-D`; never fast-forward or mutate a tree that holds `latest` to make `-d` pass." / "Receipt per tree: wt-close:/wt-refuse: + registry before/after (see Worktree Mode Close Gate)." |
| `agents/giter/workflow.md` | L108 (was L98) | stale hard-coded exclusions -> G3 protected classes | "Reconcile = CRASH BACKSTOP only, never a routine sweep: list --porcelain; remove ONLY strays that are merged AND clean; anything dirty or unmerged -> adopt-or-flag, NEVER auto-remove; dirty-remove refusal -> STOP+report; phantom -> delete_keys. The merged+clean-only rule inherently protects live in-flight commissions (protected classes per the Close Gate G3; live in-flight commissions are excluded from ANY cleanup)." |
| `agents/giter/workflow.md` | L184-185 (was L174) | NEW Step 8 in the merge chain | "Step 8: Close Gate on the lane worktree -> git worktree remove (no --force) -> git branch -d from a checkout on latest -> delete KV rows -> receipt" / "Step 9: Inform user merge complete" |
| `agents/leader/rule.md` | L14 | stale owner corrected | "- **Manage git flow** — Via a dedicated giter instance (branch, commit, push — see workflow)" |
| `agents/leader/rule.md` | L108 | NEW duty | "- **Close every worktree before DONE** — after merge+push, giter runs the Close Gate (merged + clean + ours/unprotected + unoccupied -> git worktree remove without --force -> git branch -d -> delete KV census/claim rows); I do not report DONE without one receipt line per worktree created — any scope, Tiny included" |
| `agents/leader/workflow.md` | L64 | DONE gated on a receipt | "   - Wait for result — the task is NOT DONE until giter's receipt carries one wt-close: or wt-refuse: line per worktree this lane created (registry count before/after); a refusal is relayed as-is, never forced" |
| `agents/leader/workflow.md` | L94 | worktree-mode default + close duty | "Worktree mode is the DEFAULT for committing tasks, any scope that commits (the table below governs branch/merge ceremony only): pre-write wt.active.\<branch\>.\<task-id\> census rows -> spawn giter FIRST -> on its report spawn each editor with non-empty context={\"wt_path\":...}. \"Continue working\" after a merge = a NEW worktree (giter crafts it); never resurrect the old one. Any worktree created under this commission is closed before I report DONE — any scope, Tiny included." |
| `agents/leader/workflow.md` | L667-671 | NEW section "7. GIT FLOW — Close (lifecycle)" | "7. GIT FLOW — Close (lifecycle):" / "   - giter: \"Run the Close Gate (G1-G4) on the lane worktree; on pass: git worktree remove (no --force) -> git branch -d \<branch\> from a checkout on latest -> delete KV census/claim rows -> registry re-read. Return the receipt.\"" / "   - Wait for receipt; relay wt-close:/wt-refuse: lines in the final report." |
| `agents/developer/tools_note.md` | L42 | owner chain corrected | `\| Branch / PR lifecycle (merge, Close Gate) \| leader -> giter — never coder/worker \|` |
| `agents/sonic-coder/tools_note.md` | L13 | coder NEVER closes | "  at phase boundaries. Keep rows compact. I never remove my module worktree and never delete my module branch — sonic-developer, which merges my branch, closes it through the Close Gate afterwards." |
| `agents/sonic-developer/rule.md` | L62 | end-of-task cycle gains the CLOSE verb as an ADJACENT sentence (the frozen push-doctrine anchor is restored byte-for-byte; the DoD string is unchanged from base), then AMENDED with the Leader's done-clause as a DASH CLAUSE of the CLOSE sentence | "The end-of-task cycle is MINE, in full: merge the module branches (`merge --no-ff`), land the integration tip on the latest base, push `origin latest`, push the release tag, and stage the release. A sonic commission's definition of done is MERGED + PUSHED + STAGED — not ESCALATED at the push. CLOSE is also MINE: remove every worktree I created through the Close Gate (Worktree Mode), `git branch -d` every branch I created, delete their `wt.claim.*` / `wt.active.*` rows — a run is not done while any worktree I created is still registered." |
| `agents/sonic-developer/rule.md` | L68 | FINALIZE gains the receipt clause | "FINALIZE: `git fetch origin latest` before the push; if `origin/latest` MOVED since the lane base, merge it into the integration branch and re-run the gates — NEVER force-push, NEVER `git push --force` or `--force-with-lease`. The release tag must exist at the integration tip BEFORE the stage, and the stage runs from an isolated clean worktree. CLOSE follows the stage: for each worktree I created, run the Close Gate and emit the receipt line — `wt-close:` on pass, `wt-refuse:` with the tripped guard on failure (dirty / unmerged / protected / occupied); never `--force`, never `-D`." |
| `agents/sonic-developer/tools_note.md` | L9 | bash row re-scoped | `\| \`bash\` \| Worktree/merge machinery: ... \`git worktree remove\` (Close Gate only, never \`--force\`), \`git branch -d\` (never \`-D\`), module-branch merges (\`merge --no-ff\`) ... \|` |
| `agents/sonic-developer/tools_note.md` | L13 | census rows deleted at close | `\| \`shared_meta_kv\` \| \`wt.active.*\` / \`wt.claim.*\` census rows for the module worktrees I assign, registered before dispatch and DELETED at close (one key per call, read-back \`{}\`) \| Coordination state only; compact rows \|` |
| `agents/sonic-leader/rule.md` | L19 | rule 7 gains the CLOSE clause as its own sentence AFTER the anchor's terminal period (the frozen push-doctrine anchor is restored byte-for-byte) | "... push the release tag, and stage the release. The release cycle also CLOSES: every worktree sonic-developer created is closed through the Close Gate before I accept the run. The definition of done for a sonic commission is MERGED + PUSHED + STAGED; ..." |
| `agents/sonic-leader/rule.md` | L23 | rule 9 census rows | "9. **Lightweight writes.** I write ONLY: dispatch messages, optional `wt.active.*` shared-meta census rows (deleted by sonic-developer at close; I verify the read-back is `{}` before accepting the run), and my final report. ..." |
| `agents/sonic-leader/workflow.md` | L65 | CLOSED verified read-only | "The RELEASE lane is INSIDE the sonic loop too: ... The definition of done for a sonic commission is MERGED + PUSHED + STAGED + CLOSED: sonic-developer has removed every worktree it created through the Close Gate (plain `git worktree remove`, no `--force`; `git branch -d`, never `-D`; KV census/claim rows deleted) and returned one receipt line per tree (`wt-close:` or `wt-refuse:`). I verify CLOSED read-only: `git worktree list` shows none of the lane's worktree paths and my census row reads back `{}`; a `wt-refuse:` line is relayed as-is and never forced. ..." |

Diffstat (12 files): `48 insertions(+), 21 deletions(-)`.

---

## 3. Ownership per team

**Expert team**
- **giter** — creator AND closer. Owns the Close Gate (G1-G4), the VERBS order, the `wt-close:` / `wt-refuse:` receipt, and the `wt.claim.<slug>` / `wt.active.<branch>.<task-id>` row deletion.
- **leader** — verifier / relayer. Never closes. Reports DONE only on a receipt (one `wt-close:` or `wt-refuse:` line per worktree created); a refusal is relayed AS-IS, never forced.

**Sonic team**
- **sonic-developer** — creator AND closer (module worktrees + census rows).
- **sonic-coder** — NEVER closes: "I never remove my module worktree and never delete my module branch — sonic-developer, which merges my branch, closes it through the Close Gate afterwards."
- **sonic-leader** — read-only CLOSED verification: `git worktree list` shows none of the lane's worktree paths, census row reads back `{}`; relays a `wt-refuse:` as-is.

---

## 4. Contradictions RESOLVED

| Was | Now |
|---|---|
| `agents/giter/rule.md:8` — confirm-first for branch deletion (no carve-out) | carve-out added: "except `git branch -d` of this lane's OWN branch inside the Close Gate after a verified merge — the verified merge is the approval" |
| `agents/giter/rule.md:25` — "offer to delete" (no duty, no receipt) | NEW duty: "- **Clean up merged branches** — after a VERIFIED merge, run the Close Gate and delete the lane's own feature branch (`-d`, never `-D`); report one receipt line per tree" |
| `agents/giter/rule.md:48` — "even with `-d`, confirm first" | same carve-out as :8 |
| `agents/giter/rule.md:115` — tool table implied plain confirm | "\| git branch -d \| Medium \| Confirm branch name; Close Gate only — never -D \|" |
| `agents/giter/workflow.md:98` (now :108) — stale hard-coded exclusions (`ensemble-src-wt-durability`, `ensemble-src-wt-stage-guard`) | "protected classes per the Close Gate G3; live in-flight commissions are excluded from ANY cleanup" |
| `agents/leader/rule.md:14` — "Via a dedicated developer instance" | "Via a dedicated **giter** instance (branch, commit, push — see workflow)" |
| `agents/developer/tools_note.md:42` — contradicted `developer/workflow.md:47` + `coder/workflow.md:22` | "\| Branch / PR lifecycle (merge, Close Gate) \| leader -> giter — never coder/worker \|" |
| AMENDMENT A — the `-d` merged-ness trap ("delete from a checkout ON latest") | judge merged-ness against the UPSTREAM: `git branch --set-upstream-to=origin/latest <branch>` then `git branch -d <branch>`. MEASURED reason: local `refs/heads/latest` = `fd4acbaf` is 112 commits BEHIND `origin/latest` = `0f63e145d`, and it is checked out in two other lanes' trees (`ensemble-src-wt-disk-safety-merge`, `ensemble-src-wt-tool-usage-digest`) — so "-d from a checkout on latest" would refuse every branch merged only into `origin/latest`. |
| AMENDMENT B — G2 silently refused untracked evidence ("a third of the trash standing") | G2 gains the untracked-evidence quiescence clause: resolve your OWN untracked files first (commit evidence that belongs in the repo, e.g. `.agents/tester/RESULTS/*`; discard own scratch by explicit path; never `git clean`, never `--force`). MEASURED reason: 23 of the 70 post-merge leftover trees are "dirty" ONLY because of untracked evidence files such as `?? .agents/tester/RESULTS/*` — a gate that silently refuses them leaves a third of the trash standing. |

---

## 5. Seal ceremony — steps PERFORMED (real outputs)

Generator (house single-source; the artifact set comes from `daemon/tools/prompt_artifacts.py`, never hand-edited):
`scripts/protection/generate_prompt_artifact_baseline.py`

| # | Command | Output |
|---|---|---|
| 1 | `wc -l agents/.prompt-artifacts.sha256` (BEFORE) | `217 agents/.prompt-artifacts.sha256` |
| 2 | `python3 scripts/protection/generate_prompt_artifact_baseline.py` | `PROMPT-BASELINE: GENERATED — .../agents/.prompt-artifacts.sha256 (217 artifact(s))` (rc=0) |
| 3 | `wc -l agents/.prompt-artifacts.sha256` (AFTER) | `217 agents/.prompt-artifacts.sha256` |
| 4 | `sha256sum -c agents/.prompt-artifacts.sha256` | rc=0 · 217 lines · **217 OK** · 0 FAILED. Tail: `agents/worker/workflow.md: OK` |
| 5 | `python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .` | `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` · **rc=0** |
| 6 | `git diff --stat -- agents/.prompt-artifacts.sha256` | `1 file changed, 12 insertions(+), 12 deletions(-)` |
| 7 | path-order / path-set check vs `HEAD` | path ORDER identical (sequence `True`) · path SET identical (`True`) · rows 217 = 217 · **exactly 12 rows moved**, set == the 12 declared files · 0 added / 0 removed paths |
| 8 | FIX-LANE re-pin (gate-3 defect fix, §8) | `python3 scripts/protection/generate_prompt_artifact_baseline.py` → `PROMPT-BASELINE: GENERATED — .../agents/.prompt-artifacts.sha256 (217 artifact(s))` (rc=0) · `sha256sum -c` → **217 OK** / 0 FAILED (rc=0) · `--check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0) · `wc -l` → 217 · **exactly 2 rows moved in this step** (net vs the pre-fix-lane seal: the 2 `rule.md` files and nothing else) (`agents/sonic-developer/rule.md` ffd8b419…→b42d5864…, `agents/sonic-leader/rule.md` a3c6686e…→6f91b512…) on top of the 12 from row 7 · path ORDER unchanged · diff vs `HEAD` still 24 rows (the same 12 files) |
| 9 | AMENDMENT re-seal (5 prompt files edited — see §10) | `python3 scripts/protection/generate_prompt_artifact_baseline.py` → `PROMPT-BASELINE: GENERATED — .../agents/.prompt-artifacts.sha256 (217 artifact(s))` (rc=0) · `sha256sum -c` → **217 OK** / 0 FAILED (rc=0) · `--check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0) · `wc -l` → 217 · **exactly 5 rows moved** (`agents/giter/workflow.md`, `agents/sonic-developer/workflow.md`, `agents/giter/tools_note.md`, `agents/sonic-developer/rule.md`, `agents/sonic-leader/workflow.md` — the 5 amended files, nothing else) · path ORDER unchanged (path sequence identical vs `HEAD`) |

---

## 6. Gates RUN — verdicts

Criterion: **NO NEW RED LEG** (base verdicts: A8 PASS, A3 FAIL pre-existing, A9 FAIL pre-existing).

| # | Gate | Verdict | Evidence |
|---|---|---|---|
| 1 | `python3 test/packs/sonic_agent_defs_checks.py --static --self-test` | **PASS (no new red)** | `PASS A8 (Ari plane==1 + seal + baseline 217/20)` · `SELF-TEST: PASS` · `FAIL A3 allow/deny drift: sonic-leader allow actual=[... 'guidelines', 'room'] expected=[... 'guidelines']` (base-red, message unchanged) · `FAIL A9 unexpected agents/ edit: [...]` (base-red). A8 was RED pre-seal (`baseline row stale for agents/sonic-leader/rule.md`) and is GREEN post-seal — the re-pin closed it. |
| 2 | `bash test/packs/sonic_agent_defs_unit_test.sh` | **PARTIAL — Layer B recovered** | Pack exits `RESULT: FAIL (static)` at line 23 (base-red A3/A9 short-circuit the pack), so Layer B never runs. Layer B legs run directly: real-resolver → `PASS A2-real` + `PASS A3-real`, `CHECKS: PASS` (rc=0); ari terminology pins → `23 passed` (rc=0). |
| 3 | `tests/unit/test_sonic_push_doctrine_pins.py` | **GREEN (post-fix)** | `41 passed` (was `5 failed, 36 passed`). The 3 frozen push-doctrine presence anchors are restored byte-for-byte in `agents/sonic-leader/rule.md` and `agents/sonic-developer/rule.md`; the module's own pure checker `_doctrine_violations()` returns **[]** on the clean tree. See §8. |
| 4 | `tests/unit/tools/test_prompt_section_reference_integrity.py` | **RED — pre-existing** | `17 failed, 1918 passed`. Base re-measured with the module's own checkers against base blobs: **BASE 15 bare-md + 2 odd-fence failures = the SAME 17**; NEW failures introduced = **0**. |
| 5 | `tests/unit/test_anomaly_report_duty_prompts.py` | **RED — pre-existing** | `1 failed, 18 passed` (`TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`). Stale seal rows: BASE = 4 (`daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`) = NOW = the SAME 4. NEWLY stale = **0**. |
| 6 | `tests/unit/agents/test_aegis_security_family.py` | **GREEN** | `556 passed` |
| 7 | `tests/unit/test_frontend_lane_agents_fence.py` | **RED — pre-existing** | `1 failed, 11 passed` (`TestLeg2LanePinNoAgentsPath::test_lane_diff_touches_no_agents_path`). The pin measures `git diff LANE_BASE..HEAD` (committed range `4bf02c12..HEAD` = 12 `agents/` paths) — worktree-independent; this lane's uncommitted edits are NOT in the measured range. |
| 8 | `tests/unit/tools/test_attestation_prompt_contract.py` | **GREEN** | `52 passed` |
| 9 | AMENDMENT re-run — gate 3 `tests/unit/test_sonic_push_doctrine_pins.py` | **GREEN** | `41 passed` — the frozen anchors survive the amendment byte-for-byte (`_ANCHOR_DEV_RULE_DOD` untouched by the dash clause; no anchor terminates at `sonic-leader/workflow.md:65` after the stray period was removed). |
| 10 | AMENDMENT re-run — gate 1 pack + the scoped pin surface | **NO NEW RED** | `sonic_agent_defs_checks.py --static --self-test`: **A8 PASS** (seal + baseline 217/20 post-re-seal) · `SELF-TEST: PASS` · A3/A9 FAIL = the SAME base-red legs (A3: sonic-leader allow carries `room`; A9: fence judged vs older base `3f45cd6dd`), messages unchanged. Scoped surface re-measured with `.venv` + per-variable POSTGRES scrub: `test_prompt_section_reference_integrity.py` `17 failed, 1918 passed` (= prior, NEW=0) · `test_anomaly_report_duty_prompts.py` `1 failed, 18 passed` (= prior; same `TestTheSealRePin` node, same 4 base stale rows) · `test_aegis_security_family.py` `556 passed` · `test_frontend_lane_agents_fence.py` `1 failed, 11 passed` (= prior) · `test_attestation_prompt_contract.py` `52 passed`. |

**A9 adjudication.** Base residual (committed delta `3f45cd6dd..HEAD` = 63 `agents/` paths, minus `agents/sonic-*` and the baseline file) = **46 paths**; AFTER = **51 paths**; ADDED = exactly 5 (`agents/developer/tools_note.md`, `agents/giter/rule.md`, `agents/giter/tools_note.md`, `agents/giter/workflow.md`, `agents/leader/workflow.md`) — all declared-12 files, **no foreign path class**. `agents/leader/rule.md` was already in the base residual; the other 6 declared files are `agents/sonic-*` and are excluded from the residual predicate by construction. A9 stays RED (base-red) — not a new red leg.

---

## 7. Acceptance criteria

| AC | Verdict | Evidence |
|---|---|---|
| AC1 | **PASS** | `git diff --stat origin/latest` = the 12 prompt files + `agents/.prompt-artifacts.sha256` + the 2 new spec docs = 15 paths, nothing else. |
| AC2 | **PASS** | `sha256sum -c` → 217 OK / 0 FAILED; rows BEFORE 217 == AFTER 217; generator `--check` rc=0; exactly 12 rows moved vs `HEAD`, order unchanged — PLUS the fix-lane re-pin moved exactly 2 MORE rows (the 2 `rule.md` files) — PLUS the AMENDMENT re-seal (§5 row 9) moved exactly 5 MORE rows (the 5 amended files), path order still unchanged; 217 OK re-verified after the amendment. |
| AC3 | **PASS** | Gate 3 `test_sonic_push_doctrine_pins.py` is now **41 passed / 41 GREEN** (was `5 failed, 36 passed`) — the 3 frozen presence anchors are restored byte-for-byte and the push doctrine itself is unchanged. The prompt-baseline pack legs pass (A8 green post-seal, A3/A9 base-red only). Gates 4, 5, 7 remain RED but PRE-EXISTING (NEW=0, counts unchanged from the prior lane). Gates 6, 8 GREEN. Amendment re-run (§6 rows 9-10): gate 3 stays **41/41**, A8 stays PASS, every scoped count identical to prior (NEW=0). |
| AC4 | **PASS** | `git diff origin/latest -- agents/ \| grep -n -- '--force\|-D'` → **16 hits post-amendment** (lines 87, 95, 113, 126, 130, 147, 151, 163, 185, 217, 252, 253, 266, 286, 290, 323) — the +2 vs the pre-amendment 14 are the amended G2 lines (one per paragraph copy; each carries "never `git clean`, never `--force`"). **Every hit is a prohibition**: `--force`/`-D` appear only inside "never / WITHOUT / no `--force`", "never `-D`", "NEVER force-push", "never fast-forward" clauses; L87 is the pre-existing "Warn before force operations" guard (unchanged CONTEXT line); L252 is the REMOVED base FINALIZE line (also all-prohibition). No non-prohibition use. |
| AC5 | **PASS** | `diff giter/workflow.md:98-107` vs `sonic-developer/workflow.md:76-85` → EMPTY. Re-proven post-amendment: 3-way vs the expected amended paragraph (`/tmp/close_gate_para_v2.txt`) → BOTH diffs EMPTY; all three sha256 `02386b9f21123f366d206565a3c420728299306f096f477b41b3a69b804c7928`, 2321 bytes (pre-amendment: `33c4fc28…`, 1973 bytes). |
| AC6 | **PENDING — commit lane** | This lane does NOT commit. Pre-commit state: the 15 paths above. `git status --porcelain` lists them; the commit lane lands them pathspec-limited, then `git status --porcelain` must be empty and `git log --oneline origin/latest..HEAD` must list the commits. |

---

## 8. DEFECT — FOUND, FIXED, RE-VERIFIED (gate 3)

`tests/unit/test_sonic_push_doctrine_pins.py` was RED at 5 legs that were **GREEN at base** (base = 0 violations; then = 3). Measured by running the module's own pure checker `_doctrine_violations()` against base blobs vs the working tree.

**Root cause: anchor-TERMINATOR placement — NOT a doctrine change.** The push doctrine was never in dispute. The three frozen presence anchors are substrings of the prompt files whose text ENDS on a specific terminator ("...and stage the release." / "MERGED + PUSHED + STAGED — not ESCALATED at the push."). The Close-After-Merge edits rewrote exactly those terminators — the CLOSE clause was placed *inside* the anchor span and the DoD was re-worded to "MERGED + PUSHED + STAGED **+ CLOSED**" — so the anchors no longer matched. The fix restores the anchor-bearing sentences byte-for-byte and expresses the CLOSE duty in an **ADJACENT sentence**; the doctrine text itself is untouched.

Airtight node-level proof — the 5 failing nodes were executed against BASE content and CURRENT content (same test module, only `_PROMPT_FILES` swapped):

| node | BASE content | CURRENT content (AT DETECTION) |
|---|---|---|
| `TestPushDoctrinePresenceAnchors::test_leader_rule_release_lane_inside_loop` | PASS | FAIL |
| `TestPushDoctrinePresenceAnchors::test_developer_rule_end_of_task_cycle` | PASS | FAIL |
| `TestPushDoctrinePresenceAnchors::test_developer_rule_definition_of_done_not_escalated` | PASS | FAIL |
| `TestOldDoctrineStaysDead::test_checker_is_green_on_the_clean_tree` | PASS | FAIL |
| `TestMutationLegs::test_M14_clean_tree_stays_green` | PASS | FAIL |

5/5 PASS at base, 5/5 FAIL at detection — the defect was introduced by the landed prompt edits, not pre-existing. **After the fix: the same 5 nodes PASS again and the whole module is 41/41 GREEN (§6 gate 3).**

| Pinned file:line | Anchor that no longer matches | Cause |
|---|---|---|
| `agents/sonic-leader/rule.md:19` | `_ANCHOR_LEADER_RULE_RELEASE_LANE` — "The release lane is INSIDE the sonic loop: sonic-developer owns the full end-of-task cycle — merge the module branches, push the integration tip to `origin/latest`, push the release tag, and stage the release." | the CLOSE clause was inserted BEFORE the anchor's terminal "stage the release." |
| `agents/sonic-developer/rule.md:62` | `_ANCHOR_DEV_RULE_END_OF_TASK` — "...push the release tag, and stage the release." | "and stage the release" -> "stage the release, and CLOSE: ..." |
| `agents/sonic-developer/rule.md:62` | `_ANCHOR_DEV_RULE_DOD` — "A sonic commission's definition of done is MERGED + PUSHED + STAGED — not ESCALATED at the push." | DoD re-worded to "MERGED + PUSHED + STAGED **+ CLOSED** — not ESCALATED at the push." |

Failing node ids: `TestPushDoctrinePresenceAnchors::test_leader_rule_release_lane_inside_loop`, `::test_developer_rule_end_of_task_cycle`, `::test_developer_rule_definition_of_done_not_escalated`, `TestOldDoctrineStaysDead::test_checker_is_green_on_the_clean_tree`, `TestMutationLegs::test_M14_clean_tree_stays_green`.

**Fix applied (this lane) and re-verified.** `agents/sonic-developer/rule.md:62` — the anchor-bearing span is restored to the exact base wording and the CLOSE duty moves to the sentence that follows it: "…push the release tag, and stage the release. A sonic commission's definition of done is MERGED + PUSHED + STAGED — not ESCALATED at the push. CLOSE is also MINE: remove every worktree I created through the Close Gate (Worktree Mode), `git branch -d` every branch I created, delete their `wt.claim.*` / `wt.active.*` rows." `agents/sonic-leader/rule.md:19` — the anchor span is restored verbatim including its trailing period, and the CLOSE clause follows as its own sentence: "The release cycle also CLOSES: every worktree sonic-developer created is closed through the Close Gate before I accept the run." The `FINALIZE` line (`:68`) and its appended "CLOSE follows the stage: …" sentence are unchanged by this fix. The three anchors were read from the test file's own constants and re-verified with the module's `_contains`/`_norm`; the seal was re-pinned (2 rows moved, §5 row 8) and gate 3 is **41 passed** (§6).

Cosmetic defect FIXED by this lane's amendment: `agents/sonic-leader/workflow.md:65` used to read "MERGED + PUSHED + STAGED. + CLOSED:" (the clause was appended after the sentence period); the amendment removed the stray period — now "MERGED + PUSHED + STAGED + CLOSED:" — and the pin test re-verified that no frozen anchor terminates there (gate 3 stays 41/41, §10).

---

## 9. Open items (NOT addressed here)

- **Release-staging worktree collection is a SEPARATE ruling.** Not addressed in this commission — `ensemble-src-wt-stage-*` trees are out of scope and are a G3 protected class.
- **Tester throwaway `--detach` base trees are an ADJACENT class.** Not addressed here — they are not lane-created task worktrees and are not close candidates under this spec.
- **The `SEALED_SHA_BASELINES` seal in `tests/test_chart_image_delivery_e2e.py` (35 rows) is stale on 4 rows at BASE** (`daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`, `daemon/constants.py`, `agents/leader/rule.md`). Pre-existing; this commission's re-pin covers `agents/.prompt-artifacts.sha256` (217 rows), not that 35-row seal.
- **DoD-token ruling (Leader, this amendment): the `MERGED + PUSHED + STAGED + CLOSED` token is NOT in this lane.** The frozen push-doctrine anchor (`_ANCHOR_DEV_RULE_DOD`) stands byte-for-byte; the CLOSE duty is carried by the adjacent CLOSE sentence in `agents/sonic-developer/rule.md:62` (now with the Leader's done-clause) plus sonic-leader's read-only CLOSED verification in `agents/sonic-leader/workflow.md:65` (period fix only). The token change + `_ANCHOR_DEV_RULE_DOD` re-pin is carried to the Emperor as a follow-up ruling.

---

## 10. AMENDMENT — Leader rulings + amendments A and B (this lane, uncommitted on top of `03111ecfa`)

**Edits (5 files + re-seal; single writer of both canonical paragraph copies → AC5 byte-identity by construction):**

1. `agents/giter/workflow.md` L98-107 — canonical paragraph: G2 line and VERBS line replaced (amendment A + B text).
2. `agents/sonic-developer/workflow.md` L76-85 — the SAME two replacements (byte-identical copy).
3. `agents/giter/tools_note.md` L90 — branch-delete line → set-upstream form (amendment A).
4. `agents/sonic-developer/rule.md` L62 — Leader's done-clause appended as a DASH CLAUSE of the CLOSE sentence: "— a run is not done while any worktree I created is still registered." (frozen anchor untouched).
5. `agents/sonic-leader/workflow.md` L65 — stray period removed: "MERGED + PUSHED + STAGED. + CLOSED:" → "MERGED + PUSHED + STAGED + CLOSED:" (token is NOT claimed — see §9; re-verified no frozen anchor terminates there).

**Amendment A (the `-d` trap)** — VERBS/tools_note now judge merged-ness against the UPSTREAM: `git branch --set-upstream-to=origin/latest <branch>` then `git branch -d <branch>`. MEASURED: local `refs/heads/latest` = `fd4acbaf` is 112 commits BEHIND `origin/latest` = `0f63e145d` and is checked out in two other lanes' trees (`ensemble-src-wt-disk-safety-merge`, `ensemble-src-wt-tool-usage-digest`) — "-d from a checkout on latest" would refuse every branch merged only into `origin/latest`.

**Amendment B (G2 quiescence)** — G2 now resolves OWN untracked evidence first (commit repo-bound evidence such as `.agents/tester/RESULTS/*`; discard own scratch by explicit path; never `git clean`, never `--force`). MEASURED: 23 of the 70 post-merge leftover trees are "dirty" ONLY via untracked evidence files — the old gate silently refused them, leaving a third of the trash standing.

**Proofs:** §1 amended sha `02386b9f…` (2321 bytes, 3-way EMPTY diff) · §5 row 9 seal (217 OK, 5 rows moved, order unchanged) · §6 rows 9-10 gates (41/41, A8 PASS, no new red) · §7 AC table (AC1 15 paths unchanged — the amendment edits only files already in the set; AC6 PENDING: the commit lane lands this on top of `03111ecfa`, nothing staged here).
