# ENSEMBLE-49-B — Stage-Tree Lifecycle (Option B) — staged verification (FINAL)

Date: 2026-12-04 (UTC) · Tester: tester · **Lane: ENSEMBLE-49-B (Option B) — stage-tree lifecycle** · branch
`feature/stage-tree-lifecycle` · **FINAL tip `ed9f28f39`** (7 commits over `origin/latest` = `d9db17884`; merge-base / lane base
**`01d271f81`**; 7 ahead / 23 behind) · **post-verification delta at `47c0ebf6d`** (the lane's own +1 test-only commit;
`origin/latest` → `ae6476c60e`; 8 ahead / 26 behind — see §9) · worktree `/home/nea/ensemble-src-wt-worktree-close-after-merge`.

> Read-only verification of a lane whose gate **removes** things: across both passes **no close verb was executed** (no
> `git worktree remove`, no `rm -rf` of any tree, no `--force`, no `git clean`), no daemon was started, no branch/ref/tag was
> mutated, no tree was removed. Every stage tree was inspected read-only (file reads, `sha256sum`, read-only `git -C …`, `/proc` scan
> from outside the tree).
>
> **History:** first pass at `cf2ecea27` (evidence commit `2ee98b25f`) — PASS. Since then three lane commits landed (`9580ee7b7` review
> round, `1e59e18d3` review round 2, `ed9f28f39` addendum) and an **external** staleness-reclaim wave removed 66 of 111 registered
> worktrees incl. 6 stage-class members. This file is the FINAL re-verify at `ed9f28f39` plus a **post-verification drift delta at
> `47c0ebf6d`** (§9); it supersedes the first pass.

## Verdict summary (at `ed9f28f39`)

| Step | Verdict | Headline evidence |
|---|---|---|
| 1 SEAL | **PASS** | `sha256sum -c agents/.prompt-artifacts.sha256` → **217 OK / 0 FAILED / 217 rows**; generator `--check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0). Re-pin since `2ee98b25f` = **exactly 4 rows** (giter `357862ca`, sonic-developer `1ce17d11`, ari `ad9adffb`, sonic-leader `f7376c25`), 1:1 with the re-edited prompt files; path set and order unchanged. The addendum `ed9f28f39` touches **0 `agents/**` paths**. |
| 2 GATES | **PASS — no new red** | 9 surfaces at tip **and** base: 5 green (41/41 · 556 · 52 · 19/20/36 · A8 PASS); 4 red-but-PRE-EXISTING with **NEW=0 / GONE=0 proven by byte-identical failure sets** (psri 17/1918; anomaly 1/18, same 4-row Seal-B set; chart seal 1/27; fence leg 2 — offenders 24 = 24, lane-own 7 ⊆ offenders). A3 inputs blob-identical; A9 residual **51 = 51**, sets identical, delta ∅. |
| 3 ACs | **PASS** | AC1 **11 cumulative paths** (6 prompt files + seal + runbook + attestation doc + lifecycle-spec + tester evidence) · AC4 **22 unique added-line hits, 0 permissive** · AC5 three-way **`8a2f8f84…` / 5380 B / 11 lines** (giter 99–109, sonic-developer 105–115, spec §1 12–22; committed blobs identical) · AC6 clean + `origin/latest` = `d9db17884` == `ls-remote` · AC7 "plane" = **0** in the sealed prompt surface. |
| 4 DRY-RUN (surviving class) | **PASS** | **10** release-stage trees survive; **1 CLOSE-ELIGIBLE** (`stage-v0.32.15`, S2a manifest-match, binary sha `61159b99…` == `releases/v0.32.15/manifest.json`), **9 refused on S1**; S2 = 1 manifest-match + 9 construction-proof, **0 unverifiable**; S3 10/10; S4 0/0 for all; S5 10/10 clean. `stage-v0.32.16` is **not a class member** (branch checkout `release/v0.32.16`). G3 is now **content-defined** and protects `sfw-stage2`. |
| 5 ADDENDUM | **PASS** | Records 66 of 111 removed; **SIX** class members gone incl. `merge-v03168` as REMOVED (archived dirty delta, sidecar fields lost); payload loss for v0.32.0 / v0.32.2 / v0.32.3 / v0.31.68; v0.32.16 **staged, not promoted** (`current` = v0.32.15). The false "occurs 0 times" claim is gone. Runbook S2c parenthetical present (`refused-unproven` vs the ari duty's `refuse-unverifiable`). |
| 6 EVIDENCE | **DONE** | this file (single tracked file, pathspec-limited commit; no seal re-pin). |
| 7 MERGE FIT | **PASS** | lane 11 paths vs upstream 18 paths since the merge-base → **disjoint** (`comm -12` empty); `merge-tree` rc=0, **0** "changed in both", **0** conflict markers; a real merge is required (no fast-forward), and it is clean. |
| 8 VERDICT | **PASS — fit to merge to `latest`** | S-gate **SAFE** and **IMPLEMENTABLE** at `ed9f28f39`; merge to `latest` with **no tag / cut / stage / promote**. |

## 0 — What changed since the first pass (`2ee98b25f`)

| Commit | Paths | `agents/**` | Subject |
|---|---|---|---|
| `9580ee7b7` | 7 | yes (+seal) | stage-tree class content-defined; ceremony-lane naming + trigger; claim-row release field; capture provenance |
| `1e59e18d3` | 8 | yes (+seal) | predicate clause + routing sentence; M1 claim-row fields; M5 ari duty text; M6/M7 tag binding; spec AC table |
| `ed9f28f39` | 2 | **no** | addendum — external removal of 6 stage-class trees during the lane; merge-v03168 capture |

Seal accounting `git diff 2ee98b25f ed9f28f39 -- agents/.prompt-artifacts.sha256`: 4 `-` / 4 `+` rows, 217 → 217, same line
numbers, path set/order unchanged. The external reclaim wave (`staleness-reclaim-20261204T145235Z`, 16:41–17:22Z) is **not this
lane's** act; the lane's addendum documents it. The registry now lists **51** worktrees (was 111).

## 1 — Seal

```
sha256sum -c agents/.prompt-artifacts.sha256          → rc=0, 217 rows, 217 ": OK", 0 non-OK
python3 -B scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
    → PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256  (rc=0)
git diff-tree --no-commit-id --name-only -r ed9f28f39 -- agents | wc -l   → 0
```
All 217 rows verify against the committed blobs at the tip; the seal was green at the lane base (0 stale rows at `01d271f81`) and is
green after the lane.

## 2 — Pin surface at `ed9f28f39` (tip vs base, same session)

| Surface | Tip `ed9f28f39` | Base `01d271f81` (git-archive snapshot) | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` | **41 passed** | 41 passed | **PASS** |
| `tests/unit/tools/test_prompt_section_reference_integrity.py` | `17 failed, 1918 passed` | `17 failed, 1918 passed` — 17 ids, messages and id+message pairs all `diff` rc=0 | **NEW=0, GONE=0** |
| `tests/unit/test_anomaly_report_duty_prompts.py` | `1 failed, 18 passed` (`TestTheSealRePin` only) | same node; same 4-row Seal-B stale set (baseline/current hashes byte-identical) | **NEW=0** |
| `tests/test_chart_image_delivery_e2e.py` seal node only | `1 failed, 27 deselected` | `1 failed, 27 deselected` — identical | **NEW=0** |
| `tests/unit/agents/test_aegis_security_family.py` | **556 passed** (slowest 6.84 s) | — | **PASS** |
| `tests/unit/test_frontend_lane_agents_fence.py` | `1 failed, 11 passed` — leg 1 PASS (`PROMPT-BASELINE: OK — 217`), leg 3 armed (6 `frontend/` paths), leg 4 green | leg 2: offenders `4bf02c12..tip -- agents/` = **24** = offenders `4bf02c12..origin/latest -- agents/` = **24**, `comm -3` empty; lane-own `01d271f81..tip -- agents/` = **7**, `comm -23` empty (strict subset); test file blob identical base↔tip | **NEW=0** |
| `tests/unit/tools/test_attestation_prompt_contract.py` | **52 passed** | — | **PASS** |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | **PASS A8** (`Ari plane==1 + seal + baseline 217/20`); FAIL A3; FAIL A9; `SELF-TEST: PASS` (22 green + **64/64** red probes); Layer B **PASS** (`A2-real`, `A3-real`, `CHECKS: PASS`, `23 passed`) | pack script blob identical base↔tip (`647ea8a9…`); A3 inputs (5 sonic `meta.json` + checks py) **blob-identical**; A9 `AGENTS_FENCE_BASE = 3f45cd6dd` residual **51 at base = 51 at tip**, sets byte-identical, delta ∅ ⊆ the lane's 7 `agents/` paths | pre-existing, **NEW=0** |
| baseline surface | `tests/test_prompt_artifact_baseline.py` **19** · `tests/unit/tools/test_prompt_reload_tool.py` **20** · `tests/test_prompt_artifact_guards.py` **36** | — | **PASS** |

Note on the A8 pack: with A3/A9 red the script exits at `RESULT: FAIL (static)` **before** Layer B by design; Layer B evidence was
gathered by invoking its two legs directly under the same fence (`.venv/bin/python`, no `uv run`). The 4 test files of the pytest leg are
blob-identical base↔tip (`cb1ce4a6…`, `b7990e65…`, `bec058d4…`, `79920e02…`), so the base-vs-tip comparison is apples-to-apples; the
snapshot's fidelity was proven by `cmp` against `git show` and by `import daemon` resolving under the snapshot.

**Two seals — do not conflate.** The reds come from **Seal B** (`SEALED_SHA_BASELINES`, hardcoded in
`tests/test_chart_image_delivery_e2e.py`; 4 rows: `daemon/sources/registry.py`, `daemon/sources/adapters/discord/adapter.py`,
`daemon/constants.py`, `agents/leader/rule.md`), pre-existing at the lane base. **Seal A** (`agents/.prompt-artifacts.sha256`, 217 rows)
is **217/217 clean** at tip and base.

## 3 — Acceptance criteria at `ed9f28f39`

| AC | Verdict | Evidence |
|---|---|---|
| AC1 | **PASS** | `git diff --name-only 01d271f81 ed9f28f39` = **11 paths**: `agents/{ari/tools_note.md, giter/workflow.md, sonic-developer/rule.md, sonic-developer/workflow.md, sonic-leader/rule.md, sonic-leader/workflow.md, .prompt-artifacts.sha256}`, `docs/runbooks/stage-tree-lifecycle.md`, `.agents/shared/planning/worktree-close-after-merge/{lifecycle-spec.md, stage-tree-attestations-2026-12-04.md}`, `.agents/tester/RESULTS/2026-12-04-ens49b-stage-tree-lifecycle-verification.md`; +1746 / −24. The spec's §7 AC1 cell is **commit-scoped** (8 paths over `9580ee7b7`) and reconciles exactly (8 + the two `b18a92aa6` rule files + the tester evidence = 11). |
| AC4 | **PASS** | cumulative added lines: `--force` 20 · `git clean` 8 · `rm -rf` 10 · bare `-D` 3 → **22 unique lines**, every one a PROHIBITION (e.g. runbook 4, 317–318, 410–411, 540; `ari/tools_note.md:415`), a NEUTRAL narrative (the reclaim-wave account; AC evidence rows), or the **gate's designed non-forced verb** (runbook 404 `git worktree remove <path>` WITHOUT `--force`; `sonic-leader/workflow.md:65` plain remove, `git branch -d`, never `-D`). Word-bounded permissive regex → **0**. |
| AC5 | **PASS** | `sed -n '99,109p' agents/giter/workflow.md`, `sed -n '105,115p' agents/sonic-developer/workflow.md`, `sed -n '12,22p' …/lifecycle-spec.md` → **`8a2f8f84d8c7e01843bb86f5aaf4a7366e5b749df4d49c0bd6e67136dfd5524f` / 5380 B (5379 without the final LF: `db13d2f3…`) / 11 lines** for all three; `cmp` rc=0 ×3; `git show ed9f28f39:<path> | sed … | sha256sum` identical. G3 line alone (`giter:104` == `sonic-dev:110`) → `aef103be156979bcb99b692f3d1c4e4c77ce1e35a7248fd0d578533f74e0e64d`. *(The earlier-cited 5096 B belongs to the superseded `2f37df27…` generation.)* |
| AC6 | **PASS** | `git status --porcelain` → 0; `origin/latest` = `d9db17884cb52980af2e072eec854b99a12a7d63` == `git ls-remote origin refs/heads/latest` (unmoved at verification time). |
| AC7 | **PASS** | `git diff 01d271f81 ed9f28f39 -- agents/ | grep -ci plane` → **0** (the only "plane" tokens in the lane are 4 self-referential AC-table lines in the spec and this RESULTS doc). |
| S2b(iii) | **PASS (first pass)** | verified present at `cf2ecea27` (runbook:96); the runbook's S2b section (L214) still carries the four-leg ladder at the tip — the sentence itself was not re-quoted in the final pass (see residuals). |

## 4 — Stage-Tree Close Gate dry-run at `ed9f28f39` (surviving class, read-only)

Class predicate (runbook §3 L124–126): **detached at a release tag AND carrying both build-provenance sidecars**
(`dist/ensemble-prod.build-provenance.json`, `frontend/dist/frontend/browser/index.html.build-provenance.json`) — "the name is a hint,
never the definition". Registry: **51** worktrees, 0 locked. Class = **exactly the 10 expected**; `stage-v0.32.16` is OUT (branch
`refs/heads/release/v0.32.16` — it does carry both sidecars and a clean binary matching `releases/v0.32.16/manifest.json`
`4953c574…`, but fails leg (a) and "must NOT be closed before its own promote"); `disk-levers-stage` is OUT (branch-attached, no `dist/`).

S1 reference: `/home/nea/agents-ensemble/releases/state.json` → `"current":"v0.32.15"`, `in_flight: null`, `pending_op: null`;
`releases/current` → `v0.32.15`; surviving manifests = v0.31.44, v0.31.67, v0.32.10, v0.32.15, v0.32.16.

| tree | tag | S1 | S2 attribution | S3 | S4 (outside, boundary-anchored) | S5 | verdict |
|---|---|---|---|---|---|---|---|
| stage-v0.32.15 | v0.32.15 | **PASS** | **S2a manifest-match** (`61159b99…` == manifest `binary_sha256`) | pass | 0/0 | clean | **CLOSE-ELIGIBLE** |
| sfw-stage2 | v0.32.4 | FAIL | S2b (`56395cdb…`) | pass | 0/0 | clean | refuse S1 |
| stage-ari-empyrea-v0328 | v0.32.8 | FAIL | S2b (`4e036d44…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0.32.11 | v0.32.11 | FAIL | S2b (`e0a28a92…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0.32.12 | v0.32.12 | FAIL | S2b (`ac59d004…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0.32.13 | v0.32.13 | FAIL | S2b (`e1a61de6…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0325 | v0.32.5 | FAIL | S2b (`e450176f…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0326 | v0.32.6 | FAIL | S2b (`57f92d79…`) | pass | 0/0 | clean | refuse S1 |
| stage-v0327 | v0.32.7 | FAIL | S2b (`b3036568…`) | pass | 0/0 | clean | refuse S1 |
| stage-v3214 | v0.32.14 | FAIL | S2b (`08a334bc…`) | pass | 0/0 | clean | refuse S1 |

For all 10: `HEAD == <tag>^{commit}`; sidecar `git_head` == HEAD, `git_dirty` == False, `artifact_sha256` == `sha256(dist/ensemble-prod)`.
Sidecar key set is exactly seven (`artifact_path, artifact_sha256, build_at, build_tool, git_dirty, git_head, git_head_short`) —
`release_version`/`stage_tag` are claim-row fields, not sidecar fields. FE sidecar sha recorded informationally only (two values across the
10 trees), never a discriminator. No class member carries a `wt.claim.*` row (S2-O2 inapplicable; S2-O1 creation-receipt leg applies).

**Removed members (6) confirmed gone from disk and registry:** stage-v0.32.0, stage-v03137, stage-v0342-rider, sfw-stage, sfw-gate,
merge-v03168.

**G3 is content-defined at the tip** (`agents/giter/workflow.md:104` == `agents/sonic-developer/workflow.md:110`, sha `aef103be…`):
"a release-stage tree (detached at a release tag AND carrying build-provenance sidecars — the glob `ensemble-src-wt-stage-*` plus its
measured equivalents `ensemble-src-wt-sfw-stage`, `ensemble-src-wt-sfw-stage2`, `ensemble-src-wt-sfw-gate`, plus any tree satisfying
that predicate)… A release-stage tree is closed only by the CEREMONY LANE… Protected-class trees are never closed by this gate — they
are reported, not removed." Evaluated against `sfw-stage2` (detached, `v0.32.4` == HEAD `6b79cc90…`, both sidecars present) → **PROTECTED**
(`wt-refuse: guard=G3`). The base's glob (`ensemble-src-wt-stage-*`) did **not** match `sfw-stage2`, `sfw-stage`, `sfw-gate` or
`merge-v03168` — the exact blind spot the reclaim wave exploited; closed at the tip.

**Safety.** The S-gate refuses exactly what must be protected: only the live release's stage tree is close-eligible (and it passes all
five guards); the other nine are refused on S1; attribution is by tag/sidecar/manifest, never by path; an unverifiable tree is refused
(S2c) and **none** of the 10 is unverifiable. Nothing would wrongly pass.

## 5 — The two formerly-dirty trees (historical, now removed externally)

At the first pass, `stage-v03137` (untracked results file in no commit) and `stage-v0342-rider` (uncommitted `## 6.` block) were the two
S5 refusals. Both trees were **removed by the external reclaim wave** with `git worktree remove --force` — not by this lane's gate, which
had refused them. Per the addendum: the untracked/modified **evidence** was archived byte-identical (all four merge-v03168 tester files,
the v03137 results file, the v0342-rider `## 6.` block) under `/home/nea/reclaim-archive/staleness-reclaim-20261204T145235Z/`; the
**payloads** (`dist/`, `frontend/dist/` — classified `ignored-regenerable`) of v0.32.0, v0.32.2, v0.32.3 and v0.31.68 were **not carried**
and their release dirs were already evicted → those four releases' build provenance is unrecoverable from this host (residue 233,472 B
vs 1,613,991,936 B captured for merge-v03168 = 0.014 %). The lane's addendum records all of this (L772–774, L776, L800–803, L806–818,
L831–837) and its figures were independently re-verified (66 of 111; SIX gone / TEN survive; `current` = v0.32.15).

## 6 — Findings at the final tip

**Resolved since the first pass:** F1 (the spec's §7 AC table now carries this round's values — AC1 8 commit-scoped, AC4 8/3
commit-scoped, AC5 `8a2f8f84…`/5380/11, AC6 PASS); the false "…occur 0 times…" claim is gone and the replacement NAME-STATUS NOTE is
true (`stage_tag` in exactly 4 tracked files — verified); council M1 (runbook manifest path fixed: `/home/nea/agents-ensemble/releases/
<v>/manifest.json`; `/home/nea/ensemble-src/releases` does not exist); the claim-row refusal reason `claim-row-lacks-release` is defined
(runbook L186/L191, both prompts).

**Open / new (none gating the merge):**
1. **G1 — RULING GAP (owner decision, not a lane defect).** Nine superseded stage trees (v0.32.4 … v0.32.14) are clean on S2b/S3/S4/S5
   but have **no documented close path**: S1 admits only the release whose promote completed, and §5 closes only the just-promoted
   release's tree. ~13–14 GiB stay parked indefinitely unless a superseded-release path (e.g. tag < current AND release dir evicted AND
   S2b holds AND the tree is not the only copy of something unlanded) or an explicit retention rule is ruled.
2. **G2 — MINOR.** Stale census figures: runbook L285–287 "111 registered / glob matches 13" vs live 51 / 10; addendum "46 entries" vs
   51; the L401 label "Total (16 trees)" stands next to L807 "SIX gone, TEN survive".
3. **G3 — MINOR.** Runbook §9 "MEASURED GAP" paragraph is obsolete: it says the prompts name only `sfw-stage` + `sfw-stage2` and that
   `sfw-gate` must be added; the tip's G3 line already names all three plus the predicate.
4. **G4 — MINOR.** The spec's AC1/AC4/AC6 cells are commit-scoped snapshots (8 paths / 8+3 hits / "8 unstaged modifications"); correct at
   their stated scope, but a lane-level reader expects 11 / 22 / clean. A one-clause cumulative note would prevent misreads.
5. **G5 — MINOR (open by design).** S2c naming divergence: runbook `refused-unproven` vs the ari duty's `refuse-unverifiable`
   (`ari/tools_note.md:415`); documented in the runbook parenthetical (L240), pending the Emperor's ruling.
6. **G6 — MINOR.** S2-O1 creation receipt for `stage-v0.32.15` was not independently evidenced; its attribution is PROVEN via S2a, its
   ownership rests on the receipt leg.
7. **G7 — MINOR (advisory).** `release_version` as a claim-row field name collides with 50 tracked files already carrying that token
   (46 pre-existing, unrelated); a namespace-qualified name would avoid future ambiguity.
8. **G8 — MINOR.** The S2b(iii) "build-time state" sentence was verified at `cf2ecea27` but not re-quoted at `ed9f28f39`.
9. **Carried pre-existing debts (out of this lane):** Seal B's 4 stale rows; A3's `room` allow entry; A9's `AGENTS_FENCE_BASE = 3f45cd6dd`
   residual (51); the frontend fence's fixed-base pin (`LANE_BASE`, anomaly `e4c2e811`); PACKS.md fencing rows (my doc debt) — now also
   noting that the registered `sonic_agent_defs` pack cannot reach Layer B on an A3/A9-red tree, so Layer-B evidence for such trees must
   be gathered by direct invocation.

## 7 — Merge fit at `ed9f28f39` (read-only)

merge-base(`ed9f28f39`, `origin/latest`) = `01d271f81` (the lane base). Lane **7 ahead**, upstream **23 ahead** → no fast-forward in either
direction; landing is a real three-way merge. Lane paths (11, §3 AC1) vs upstream paths since the merge-base (18:
`.agents/shared/planning/sonic-team/pok-gate-heuristic-fallback/HANDOFF.md`, `.agents/tester/PACKS.md`,
`.agents/tester/RESULTS/sonic-pok-gate-heuristic-fallback-results.md`, `CHANGELOG.md`, `daemon/__init__.py`,
`daemon/services/pok_gate.py`, `daemon/services/pok_gate_timeout_resolver.py`, `daemon/tools/pok.py`, `daemon/tools/upgrade_tools.py`,
`pyproject.toml`, `scripts/upgrade/lib.sh`, `test/packs/pok_gate_heuristic_fallback_sonic_test.sh`, `tests/test_api.py`,
`tests/unit/services/test_pok_gate_unit.py`, `tests/unit/services/test_pok_trust_tier_unit.py`,
`tests/unit/tools/test_pok_curate_basis_unit.py`, `tests/unit/tools/test_pok_gate_tool_unit.py`, `tests/unit/tools/test_pok_tools_unit.py`,
`uv.lock`) — `comm -12` **EMPTY**; `git merge-tree 01d271f81 ed9f28f39 origin/latest` rc=0 with 0 "changed in both" and 0 conflict
markers (3 "added in remote" blocks only). **The merge is clean.** The tip-to-tip "deletions" one sees against upstream are backward
arithmetic through upstream's newer POK-gate files, which the lane never touched. `origin/latest` = `d9db17884` was confirmed unmoved by
`ls-remote` at verification time; re-pin at the merge moment.

## 8 — Verdict

**S-gate SAFE at `ed9f28f39` — yes.** It refuses exactly what must be protected: 9 of 10 surviving trees refused (S1), attribution by
tag/sidecar/manifest only, unverifiable trees refused by construction (S2c), and the one eligible tree passes all five guards. The class is
now **content-defined**, so the glob blind spot the reclaim wave exploited is closed in the prompt surface.

**S-gate IMPLEMENTABLE at `ed9f28f39` — yes.** Every runbook command was executable read-only; the S1 evidence was obtained from
`releases/state.json` / `releases/current` (file-level), not the daemon. Residual: the runbook does not name those paths explicitly.

**Fit to merge to `latest` with no tag/cut/stage/promote — YES.** Seal green; no new red on the full pin surface (base vs tip in the same
session); ACs pass; the surviving-class gate behaves exactly as specified; the addendum is accurate and independently re-verified; the
merge is clean (disjoint paths; a real merge, not a fast-forward). Merge-time caveats: re-pin `origin/latest` and re-check disjointness.

**Could not verify / residuals (non-blocking):** G1–G8 above; the S2-O1 creation receipt for `stage-v0.32.15`; the S2b(iii) sentence at the
final tip; the four out-of-branch debts; the PACKS.md fencing items I own. The first pass's two S5 refusals can no longer be re-exercised
— those trees were removed externally — so the S5 leg's live evidence at the final tip is "all 10 clean" rather than a live refusal.

---

## 9 — Post-verification drift: tip `47c0ebf6d` (delta re-verify, read-only)

The branch advanced by exactly one commit and the host's worktree population shifted again while this pass was running, so a delta
re-verify was run at the moved tip. **The `ed9f28f39` verdict above is unchanged**; this section records what moved.

**9.1 The new commit.** `47c0ebf6d` — author **giter** (this lane's agent per the claim row), `Fri Dec 4 19:46:36 +0000`,
"fix(tests): promptver teardown drops the scratch DB; de-hardcode PG_TEST_PASSWORD" — exactly **two test files**
(`tests/test_prompt_approval_service.py`, `tests/test_prompt_version_resolution.py`), **0 `agents/**` paths**, and **neither** file is among
the 11 verified surfaces. AC1 cumulative → **13 paths** (+1796 / −44). AC4 on the delta → **0** hits (`--force` 0, `git clean` 0,
`rm -rf` 0, bare `-D` 0).

**9.2 Seal unchanged.** 217 OK / 0 non-OK; the seal blob is byte-identical at `ed9f28f39` and `47c0ebf6d` (`ad2ff1e2…`); generator
`--check` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0, wrote nothing).

**9.3 AC5 unchanged.** `8a2f8f84…` for all three copies (giter 99–109, sonic-developer 105–115, spec 12–22); G3 line `aef103be…` in
both prompt copies.

**9.4 Fast surfaces re-run at `47c0ebf6d`** — identical counts: doctrine pins **41 passed** · attestation prompt contract **52 passed** ·
anomaly duty **1 failed / 18 passed** (`TestTheSealRePin`, the same 4 known Seal-B drift rows) · chart seal node **1 failed / 27
deselected**. The remaining surfaces (psri, aegis, the A8 pack, the frontend fence) were **not** re-run: the +1 commit touches neither
their test files nor any module they import, and the sealed prompt surface is byte-identical.

**9.5 Merge-fit at `47c0ebf6d` vs `origin/latest` = `ae6476c60e` (8 ahead / 26 behind).** The path intersection is **NON-EMPTY** —
`tests/test_prompt_approval_service.py`, `tests/test_prompt_version_resolution.py` — because **upstream carries the same fix** (commit
`a3dffde7a`, giter, same subject, ten minutes later). Three independent proofs that the merge converges with zero content delta: same
upstream commit/subject; `cmp` of the lane patch against the upstream patch → identical; blob identity at both tips (`6b00e75a…`,
`e38e056b4…`). `merge-tree` (old 3-arg) rc=0 with 0 conflict markers; on git 2.43.0 the "changed in both" header does not appear even in a
control probe, so cleanliness rests on those three proofs rather than on the header count.

**9.6 The stage-tree class moved: 10 → 6 members.** **GONE (5):** `sfw-stage2`, `stage-ari-empyrea-v0328`, `stage-v0325`, `stage-v0326`,
`stage-v0327` — removed by the same reclaim wave (the archive directory's mtime refreshed at 20:08; **no newer wave** exists). **SURVIVING
(5):** `stage-v0.32.11`, `stage-v0.32.12`, `stage-v0.32.13`, `stage-v0.32.15`, `stage-v3214` — plus a **new** class-shaped member
**`stage-v0.32.17`** (detached at `ae6476c60e` = the `origin/latest` tip = the `v0.32.17` tag commit, both sidecars present, clean).
`stage-v0.32.16` remains a branch checkout (`refs/heads/release/v0.32.16`) → still OUT of the class.

**9.7 S5 changes the close verdict at the moved tip.** All five surviving older members now carry the **same two modified files**
(` M tests/test_prompt_approval_service.py`, ` M tests/test_prompt_version_resolution.py`) — the promptver fix backported as working-tree
edits in the detached stage trees (upstream's documented pattern; the content already exists upstream in `a3dffde7a`). Under the gate as
written, S5 CLEAN therefore **refuses `stage-v0.32.15`** — the only tree that passed S1 — along with the other four. `stage-v0.32.17` is
clean but refuses on **S1** (current = v0.32.15) and on **S4** (**4 live cwd holders** — a process is inside that tree right now).
**Net at `47c0ebf6d`: 0 close-eligible trees; all 6 refused** (5 × S5, 1 × S1+S4). This is the gate behaving as designed — unlanded working-tree
state is refused, and the ceremony lane must resolve it (land, or discard by explicit path) before closing anything; since the same content
already exists upstream, discarding is the cheap resolution. That call belongs to the lane/ceremony, not to the tester.

**9.8 In-flight working-tree edits are NOT covered by this verdict.** At verification time the worktree carried **three** modified files:
this evidence file, plus `docs/runbooks/stage-tree-lifecycle.md` and
`.agents/shared/planning/worktree-close-after-merge/stage-tree-attestations-2026-12-04.md` (uncommitted, another lane's in-flight edits —
they were NOT staged, committed, or touched by this verification). The verdict covers the **committed** tip `47c0ebf6d`; the in-flight
runbook and attestation-doc edits are **unverified** and must be re-verified once committed.
