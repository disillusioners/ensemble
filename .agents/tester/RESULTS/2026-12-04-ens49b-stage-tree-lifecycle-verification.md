# ENSEMBLE-49-B — Stage-Tree Lifecycle (Option B) — staged verification

Date: 2026-12-04 (UTC) · Tester: tester · **Lane under test: ENSEMBLE-49-B (Option B) — stage-tree lifecycle** ·
branch `feature/stage-tree-lifecycle` · tip **`cf2ecea27`** · lane base **`01d271f81`** · worktree
`/home/nea/ensemble-src-wt-worktree-close-after-merge` · 3 commits: `b18a92aa6` (prompts + runbook + seal + attestation +
spec), `d7e249cfc` (S2 attribution ladder + per-tree attribution), `cf2ecea27` (the one S2b(iii) line).

> Read-only verification of a lane whose gate **removes** things: **no close verb was executed** (no `git worktree remove`,
> no `rm -rf`, no `--force`, no `git clean`), no daemon was started, no branch/ref/tag was mutated, no tree was removed.
> All 12 stage trees were inspected read-only (file reads, `sha256sum`, `git -C …` read forms, `/proc` scan).

## Verdict summary

| Step | Verdict | Headline evidence |
|---|---|---|
| 1 SEAL | **PASS** | `sha256sum -c agents/.prompt-artifacts.sha256` → 217 rows, **217 OK / 0 FAILED**; generator `--check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0). **The lane DID re-pin the seal** (6 rows moved, 1:1 with its 6 edited prompt files; row count 217 unchanged; path set and order unchanged) — it had to, and the re-pin is correct: all 217 rows verify against their committed blobs at the lane base **and** at the tip (0 stale rows at both). |
| 2 GATES | **PASS — no new red** | 9 surfaces at the tip: 5 green, 4 red-but-PRE-EXISTING, **NEW=0 in every red** (psri NEW=0/GONE=0 with byte-identical failure sets; anomaly 1/18 same node + same 4-row stale set; chart seal 1/27 same rows; fence leg 2 same 24-offender set; A8 A3/A9 base-red). |
| 3 ACs | **PASS** | AC1 10 paths exactly (6 prompt files + seal + runbook + attestation doc + lifecycle-spec.md) · AC4 7 hits in `agents/` (17 lane-wide) — every one a prohibition or neutral context, **0 permissive** · AC5 the two Close Gate copies **and** the lifecycle-spec §1 block are byte-identical: 11 lines / **5096 B** / `2f37df276a99c5c6048659d230b835c658d19dd5ebd543616834254e6a0faef9` · AC7 "plane" = 0 · AC8 all runbook figures present · S2b(iii) sentence present in the committed blob and names S5 as the cleanliness authority. |
| 4 DRY-RUN (12 stage trees) | **PASS** | 12 standing `ensemble-src-wt-stage-*` trees, all registered, all detached, none `locked`: **1 CLOSE-ELIGIBLE** (v0.32.15 — the live release) and **11 refused on S1**; S2 = 1 manifest-match + 11 tag+sidecar-self-consistent, **0 unverifiable**; S3 pass 12/12; S4 = 0 for all 12; S5 clean 10, dirty 2. |
| 5 THE TWO DIRTY TREES | **PASS (protected)** | stage-v03137's untracked results file is in **no commit** (`ls-tree` empty, `cat-file` rc=128, `log --all` empty); stage-v0342-rider's `## 6.` block is **absent from `origin/latest`** — the runbook requires LAND or ARCHIVE before removal, and `--force` would destroy both irreversibly. |
| 6 S2b(iii) NOTE | **PASS** | committed blob line 96: "(iii) is BUILD-TIME state — present-tense cleanliness is S5's job, never S2's." |
| 7 EVIDENCE | **DONE** | this file (one new file; the two lane-A evidence files untouched). |
| 8 VERDICT | **PASS — fit to merge to `latest`** | S-gate SAFE and IMPLEMENTABLE at the tip; the merge is clean (disjoint paths). |

## 1 — Seal and re-pin accounting

```
PYTHONDONTWRITEBYTECODE=1 sha256sum -c agents/.prompt-artifacts.sha256  → rc=0, 217 rows, 217 ": OK", 0 non-OK
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
    → PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256  (rc=0)
```
Seal accounting for the lane (`git diff 01d271f81 cf2ecea27 -- agents/.prompt-artifacts.sha256`): **6 rows added / 6 rows removed**,
1:1 with the six edited prompt files (`ari/tools_note.md`, `giter/workflow.md`, `sonic-developer/{rule,workflow}.md`,
`sonic-leader/{rule,workflow}.md`), each new hash re-derived from the committed blob and matching; row count 217 → 217; path set and
order unchanged; seal blob sha `ba0a95d6…` → `e6797d61…`. A stronger leg: hashing all 217 rows against their committed blobs gives
**0 stale rows at the lane base AND 0 at the tip** — the seal was green before the lane and is green after it. The commission's premise
"the lane never re-pinned" is therefore **incorrect as stated**: re-pinning was required (6 prompt files changed bytes) and was done
correctly. Separately, the "4 known base-stale rows" premise is **not reproducible against this lane's base** — it belongs to an older
base (`3f45cd6dd`); against `01d271f81` there are zero.

## 2 — Pin surface at `cf2ecea27`

| Surface | Tip | Base / proof | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` | **41 passed** — tip copy, lane base, and `origin/latest` copy | the anchor-adjacent edits (`sonic-developer/rule.md:62`, `sonic-leader/rule.md:19`, `sonic-leader/workflow.md:65`, `sonic-developer/workflow.md:92/:94`) broke no anchor | **PASS** |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | **PASS A8**; `FAIL A3`; `FAIL A9`; `SELF-TEST: PASS` (64/64 non-vacuous); Layer B `A2-real`/`A3-real`/`CHECKS: PASS`, `23 passed` | A3's input (`sonic-leader/meta.json`, `room` in the allow list) byte-identical at base and tip; A9 residual **51 at base and 51 at tip**, `comm` empty both ways | pre-existing, **NEW reds 0** |
| `tests/unit/tools/test_prompt_section_reference_integrity.py` | `17 failed, 1918 passed` | tip vs base: failed-id list, AssertionError list **and** paired id+message lines all byte-identical (diff rc=0); gate module byte-identical across base/HEAD/latest | **NEW=0, GONE=0** |
| `tests/unit/test_anomaly_report_duty_prompts.py` | `1 failed, 18 passed` (only `TestTheSealRePin`; `TestThePromptArtifactBaseline` **passes**) | identical node + identical 4-row stale set at base | pre-existing, **NEW=0** |
| `tests/unit/agents/test_aegis_security_family.py` | **556 passed** | — | **PASS** |
| `tests/unit/test_frontend_lane_agents_fence.py` | `1 failed, 11 passed` — leg 1 PASS (`PROMPT-BASELINE: OK — 217`), leg 3 armed, leg 4 green | leg 2 red **without** the lane: 24 offenders at `4bf02c12..origin/latest` and the same 24 at `..cf2ecea27` (byte-identical sets); the lane's 7 `agents/` paths are a strict subset | pre-existing, **NEW=0** |
| `tests/unit/tools/test_attestation_prompt_contract.py` | **52 passed** | — | **PASS** |
| prompt-artifact baseline surface | **19 / 20 / 36 passed** (leg 2 pre-flight SAFE — `stage.sh` parsed, never executed) | seal 217/217 after | **PASS** |
| `tests/test_chart_image_delivery_e2e.py` seal node | `1 failed, 27 deselected` | same 4-row stale set at base | pre-existing, **NEW=0** |

**Two seals — do not conflate.** The reds above come from **Seal B** (`SEALED_SHA_BASELINES`, hardcoded in
`tests/test_chart_image_delivery_e2e.py`; 4 rows: `daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`,
`daemon/constants.py`, `agents/leader/rule.md`) — pre-existing at the lane base with byte-identical baseline/current hashes.
**Seal A** (`agents/.prompt-artifacts.sha256`, 217 rows, all under `agents/`) is **217/217 clean** at tip and base; a Seal-B red is
not evidence of Seal-A staleness.

## 3 — Acceptance criteria

| AC | Verdict | Evidence |
|---|---|---|
| AC1 | **PASS** | `git diff --name-only 01d271f81 cf2ecea27` = **10 paths**, exactly the declared set (6 prompt files + `agents/.prompt-artifacts.sha256` + `docs/runbooks/stage-tree-lifecycle.md` + `.agents/shared/planning/worktree-close-after-merge/stage-tree-attestations-2026-12-04.md` + `…/lifecycle-spec.md`); `comm -3/-23/-13` all empty; +562/−14 |
| AC4 | **PASS** | `--force`/`-D`: 7 hits in `agents/` (17 lane-wide) — every one a PROHIBITION ("never `--force`, never `rm -rf` the tree", "WITHOUT `--force`", "never `-D`") or NEUTRAL-CONTEXT (the pre-existing "Warn before force operations" line; a false-positive "-D" inside "RE-**D**ERIVED"); `git clean`: 2 hits, both the G2 CLEAN prohibition; a permissive sweep over the whole lane diff → **0 hits** |
| AC5 | **PASS** | giter 99–109, sonic-developer 103–113, spec §1 block 12–22 → **11 lines / 5096 B / `2f37df27…`** for all three; `cmp` rc=0 pairwise (also from the committed blobs); zero trailing whitespace/tabs; stripped == raw |
| AC7 | **PASS** | "plane" = 0 in the whole diff, 0 in added lines, 0 in the runbook |
| AC8 | **PASS** | runbook §2 carries every figure: `~1.5 GiB` per release, `18.00 GiB` across `12 stage trees`, `15.04 GiB` (10 clean + tip-reachable), `5 born that day`, `~1 of the 12` removable — with honest non-reclamation prose ("B stops growth, it does not reclaim"; "Landing this rule does NOT empty the disk"). See finding F4 on the figures' internal reconciliation. |
| S2b(iii) | **PASS** | committed blob line 96 names S5 as the cleanliness authority; committed blob == working tree (diff rc=0) |

## 4 — Stage-Tree Close Gate dry-run (12 trees, read-only)

| tree | S1 | S2 | S3 | S4 | S5 | verdict |
|---|---|---|---|---|---|---|
| stage-v0.32.15 | **PASS** | **manifest-match** (manifest present) | pass | 0 | clean | **CLOSE-ELIGIBLE** |
| stage-ari-empyrea-v0328 · stage-v0.32.0 · stage-v0.32.11 · stage-v0.32.12 · stage-v0.32.13 · stage-v0325 · stage-v0326 · stage-v0327 · stage-v3214 | FAIL (not the live release) | tag+sidecar-self-consistent (manifest evicted) | pass | 0 | clean | refuse **S1** |
| stage-v03137 | FAIL | tag+sidecar-self-consistent | pass | 0 | **DIRTY** (`?? …results.md`) | refuse **S1 + S5** |
| stage-v0342-rider | FAIL | tag+sidecar-self-consistent | pass | 0 | **DIRTY** (` M decisions.md`) | refuse **S1 + S5** |

S1 evidence (files only): `state.json` `"current":"v0.32.15"`; `releases/current` → `v0.32.15`; `releases/` holds only v0.31.44,
v0.31.67, v0.32.10, v0.32.15. S2: for all 12 — `HEAD == <tag>^{commit}`, sidecar `git_head` == that commit, sidecar `git_dirty == false`,
`sha256(<tree>/dist/ensemble-prod)` == sidecar `artifact_sha256`; the FE sidecar sha was recorded informationally only (3 distinct values
across the 12 trees) and never used as a discriminator. S4 = 0 for all 12 (the v6 occupancy command, run from outside each tree).

**Comparison to the developer's 12-row table — one disagreement, in the developer's favour.** The lane's §3b construction-proof table
matches my independently computed S2 attribution row-for-row (**1 manifest-match + 11 tag+sidecar, 0 unverifiable**). But the SAME
attestation doc's earlier attribution table labels those 11 rows "UNVERIFIABLE — the release manifest no longer exists (CANNOT VERIFY;
not a proven mismatch)" — i.e. it applies an S2a-only standard where the runbook's ladder provides S2b for exactly that case. No row is a
proven mismatch (0 of 12); the inconsistency is internal to the attestation doc.

**Safety.** The S-gate refuses exactly what must be protected: only the live release's stage tree is close-eligible (and it passes all
five guards); the other 11 are refused, the two dirty ones twice over; attribution is by SHA/tag/sidecar, never by path; an unverifiable
tree would be refused (S2c) — and under the full ladder **none** of the 12 is unverifiable, i.e. the gate does not silently pass anything.
S1 is the load-bearing guard: 11 of 12 refuse because their release is no longer the live one, which is the intended "stop growth, do not
reclaim" posture.

## 5 — The two dirty trees

**stage-v03137** — `.agents/tester/RESULTS/sonic-two-defect-lanes-20261122-results.md`: `git ls-tree origin/latest -- <path>` **empty**;
`git cat-file -e origin/latest:<path>` → rc **128** (absent); `git log --all --oneline -- <path>` → **empty** — it exists in **no commit**.
On disk only: 5658 B, sha256 `9c85a278a0011df41f1fdc8a3d76fd5cb5f9d7d3744f4fafc8ac8d19c1df0193`, mtime 2026-11-23; porcelain shows `??`.

**stage-v0342-rider** — `.agents/shared/planning/agentic-bridge-repin/decisions.md`: `git show origin/latest:<path> | grep -c '^## 6\.'` → **0**;
the tree's copy → **1** (`## 6. Post-incident resolution (2026-11-23)`), whole-file sha tree `e8c11d10…` vs HEAD `fcfd7548…`; porcelain ` M`.
The block carries the ruling "**v0.31.40 (agentic-bridge) stays staged-unpromoted and MUST NOT be promoted**; the canonical-alias restore
shipped as the **v0.31.42 revert rider**, now `current`".

**The gate protects both.** Runbook S5: "it is a REFUSAL: land or archive it first — never `--force`, never `rm -rf` the tree, never
`git clean`"; runbook prohibitions (lines 4, 177–178): "`--force` on any git verb, `rm -rf` of the tree, `git clean`". A forced removal
would destroy the untracked results file and the uncommitted `## 6.` block permanently (neither exists in any commit); `git worktree remove -h`
— "`-f, --[no-]force  force removal even if worktree is dirty or locked`"; manpage — "Only clean worktrees (no untracked files and no
modification in tracked files) can be removed."

## 6 — Findings (reported, not fixed)

1. **F1 — MAJOR (documentation contradiction in a shipped file).** `.agents/shared/planning/worktree-close-after-merge/lifecycle-spec.md:184-189`
   — the §7 acceptance table still carries the prior round's figures while §1 was updated to v8: AC1 "17 paths" (this lane's base gives 10);
   AC4 "12 hits" (this lane's `agents/` diff yields 7); AC5 the v6 sha `83ce687f…`/4874 B/98-108 (the shipped paragraph is v8 `2f37df27…`/5096 B/103-113);
   AC6 still "PENDING". *Fix:* re-base and re-version the §7 AC rows for this round.
2. **F2 — MINOR (dangling enumerator).** `docs/runbooks/stage-tree-lifecycle.md:96` — "(iii) is BUILD-TIME state …" sits inside an
   **unnumbered** four-condition S2b prose run-on, so "(iii)" has no local antecedent (the only (i)–(iv) list lives in the attestation doc).
   *Fix:* label the S2b conditions (i)–(iv) inline, or rewrite the sentence with its subject. (The gate is not defeated: §S5 CLEAN owns
   present-tense cleanliness independently.)
3. **F3 — MINOR (stale present-tense claim).** `stage-tree-attestations-2026-12-04.md:13` — "HEAD `01d271f81…` == `origin/latest`" was true at
   capture (2026-12-04T08:44Z) and is false now.
4. **F4 — MINOR (figures not re-derivable from the lane's own table).** Runbook §2 states 12 trees = 18.00 GiB with the 10-clean subset =
   15.04 GiB, but the attestation table renders 10 trees as "1.6G" (10 × ≥1.55 GiB ⇒ ≥15.5 GiB). *Fix:* carry byte-exact per-tree `du` values or
   the two totals in the attestation doc. The prose claim ("B stops growth, it does not reclaim") is accurate and should not change.
5. **F5 — MINOR (unevidenced leg).** Runbook §2 cites "(48h-cold / census-row / dirty-archive-first)" for "~1 of the 12 removable"; the lane
   evidences the first (5 of 12 born 2026-12-03) and the third (2 dirty), but no per-tree census-row evidence. *Fix:* record census-row
   presence per tree, or footnote the census read.
6. **F6 — MINOR (attestation-doc internal inconsistency).** The doc's first attribution table labels 11 rows UNVERIFIABLE while its §3b table
   (and the runbook's S2a-or-S2b ladder) attributes all 11 by construction proof. *Fix:* reconcile the two tables (see §4).
7. **F7 — MINOR (runbook S3 class gap).** sonic-leader's CLOSED verification expects stage trees to carry `wt-refuse: guard=G3`, but the
   runbook's S3 protected-class list does not enumerate "stage tree" as a class (the prompt-side G3 does). *Fix:* add the class to S3 or state
   that stage trees are excluded by ownership, not by class.
8. **F8 — MINOR (commission premise corrections, recorded for the record).** (a) The lane **did** re-pin the seal (6 rows, 1:1) — required and
   correct; (b) the "4 known base-stale rows" figure is not reproducible against this lane's base (0 stale rows at `01d271f81`); (c) the
   `agents/leader/rule.md` base sha `9ee75e1f…` quoted in an earlier dispatch is the **stale main-checkout** blob — the lane base and
   `origin/latest` both give `78eb31a6…`; (d) the fence base range is **24** in the `agents/` scope (the "12" belongs to a different range) and the
   lane's own contribution is **7** paths (6 prompt files + the seal).
9. **F9 — MINOR (pre-existing, out of scope).** The frontend fence's fixed-base pin (`LANE_BASE`) is red by construction after upstream drift
   and its re-scoping remedy cannot clear a lane that legitimately re-pins the baseline (anomaly `e4c2e811`); A3's `room` allow entry and A9's
   `AGENTS_FENCE_BASE` remain base-red; the 35-row Seal B keeps 4 stale rows; `tests/upgrade_test_lib.sh:42-55` prints label-less `ok` lines.

## 7 — Merge fit (read-only)

merge-base(`cf2ecea27`, `origin/latest`) = `01d271f81` (the lane base). Lane **3 ahead**, upstream **22 ahead** — **no fast-forward is possible
in either direction**, so landing is a real three-way merge. The two sides touch **disjoint paths**: the lane's 10 paths (all under
`agents/`, `docs/runbooks/`, `.agents/shared/planning/`) versus the upstream 12 (all under `daemon/`, `tests/`, `test/packs/`, `.agents/…`);
`comm -12` = **EMPTY**; the old non-writing `git merge-tree <base> <ours> <theirs>` returns rc=0 with **0** "changed in both" entries and **0**
conflict markers. The upstream POK-gate work is **not missing from the lane**: those three files are present at every revision and the lane's
blobs are byte-identical to the merge-base's — the alarming "1942 deletions / 22 differing paths" is tip-to-tip arithmetic walking backward
through upstream's newer content. **The merge is clean.**

**Two pins to re-check at merge time:** the local `origin/latest` is `8406f4947`, **5 commits past** the `c23c28ca6` this verification measured
against (the brief's pin was stale); and the true remote head was not queried (`git ls-remote` was outside the read-only allowlist), so re-pin
the base at the merge moment.

## 8 — Verdict

**S-gate SAFE at `cf2ecea27` — yes.** It refuses exactly what must be protected: 11 of 12 trees refused (the 2 dirty ones on S1 *and* S5),
attribution by SHA/tag/sidecar only, unverifiable trees refused by construction (S2c), and the one eligible tree passes all five guards.
Nothing would wrongly pass; the two trees holding unlanded content are protected by S5 plus the `--force`/`rm -rf`/`git clean` prohibition.

**S-gate IMPLEMENTABLE at `cf2ecea27` — yes.** Every command in the runbook is executable as written; the only step that cannot be exercised
read-only is the S1 evidence that needs the live release state, which was obtained from files (`state.json`, `releases/current`,
`releases/`) rather than the daemon. (Residual: the runbook does not name the journal/`release_info` paths it means by "the upgrade journal's
current release" / "`release_info`" — the S1 evidence source should be named by path so the ceremony lane reads it the same way.)

**Fit to merge to `latest` with no tag/cut/stage/promote — YES.** Seal green, no new red on the full pin surface, ACs pass, the 12-tree gate
behaves exactly as specified, the two dirty trees are protected, and the merge is clean (disjoint paths; a real merge is required, not a
fast-forward). Merge-time caveats: re-pin `origin/latest` (the local ref moved to `8406f4947`) and re-check the disjointness at that moment.

**Residuals (non-blocking, none gating the merge):** F1–F9 above; the four out-of-branch debts (Seal B rows, A3 `room`, A9 fence base, the
frontend fence's fixed-base pin); the PACKS.md fencing items I own as tester-doc debt (rows 1520, 1640, 5895 and the `sonic_agent_defs` row
lack the per-variable scrub / `-p no:cacheprovider` / sweep pin — row 1640 as registered writes a `.pytest_cache` into the tree it runs in);
the unevidenced census-row leg behind "~1 of the 12 removable"; and the S1 evidence-source naming gap.
