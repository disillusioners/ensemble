# ENSEMBLE-49 — staged verification of the Close-After-Merge prompt change (FINAL TIP)

Date: 2026-12-04 (UTC) · Tester: tester · **Tip under test: `47a4d69bd`** (4 commits over `origin/latest` `0f63e145d`:
`03111ecfa` → `ba64d3da6` → `86cc63fca` → `47a4d69bd`) · branch `feature/worktree-close-after-merge` ·
worktree `/home/nea/ensemble-src-wt-worktree-close-after-merge`.
Scope: STEP 1 seal · STEP 2 pin surface · STEP 3 ACs · STEP 4 Close Gate dry-run (v3 semantics) · STEP 5 cosmetic sweep ·
STEP 6/7 verdict.

> This file is tester evidence. It is committed pathspec-limited alongside its LESSONS twin; it is NOT a prompt
> artifact, so no seal re-pin is required. The earlier version of this file described tip `ba64d3da6` and was
> superseded by this one.

## Verdict summary (tip `47a4d69bd`)

| Step | Verdict | Headline evidence |
|---|---|---|
| STEP 1 SEAL | **PASS** | `sha256sum -c agents/.prompt-artifacts.sha256` → 217 rows (count unchanged), **217 OK / 0 FAILED**, tail `agents/worker/workflow.md: OK`; house generator `generate_prompt_artifact_baseline.py --check --tree .` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0). Re-verified inside an isolated committed-tip copy (`git archive 47a4d69bd`): 217 OK / 0 non-OK, generator rc=0 |
| STEP 2 GATES | **PASS — no new red** | 9 surfaces measured at the tip: 5 green, 4 red-but-PRE-EXISTING, **NEW=0 in every red** |
| STEP 3 ACs | **PASS** | AC1 = exactly 17 paths (`comm -3` empty both ways, +539/−38) · AC4 = 12 `--force`/`-D` hits (11 added prohibitions + 1 unchanged context) and 8 `git clean` hits (5 prohibitions + 3 scoped carve-outs), **no permissive use** · AC5 = both canonical copies byte-identical, 11 lines / 3654 B / sha `b4187cba…`, `diff` empty; the spec's fenced block is byte-identical to both |
| STEP 4 DRY-RUN (v3) | **PASS 9/9** | every expected verdict confirmed independently; prefix-sibling hazard closed; rc-tg refuses with `reason=no-branch` |
| STEP 5 COSMETIC | **1 accepted + 3 findings** | the accepted bare `wt-refuse:` at `agents/sonic-developer/rule.md:62` is **not** the only one: `agents/giter/tools_note.md:91`, `agents/leader/workflow.md:64`, `agents/leader/workflow.md:668` also carry bare `wt-close:`/`wt-refuse:` |
| STEP 6/7 VERDICT | **PASS on evidence** | gate is SAFE on today's population; IMPLEMENTABLE with 3 text gaps (§7); tip is fit to land with no promote, subject to the moving-tree seal obligation below |

## 1 — Seal

```
sha256sum -c agents/.prompt-artifacts.sha256   → rc=0, 217 rows, 217 ": OK", 0 non-OK, 0 "FAILED"
tail -n 2                                     → agents/worker/tools_note.md: OK / agents/worker/workflow.md: OK
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
                                               → PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256  (rc=0)
```
12 seal rows exist for the 12 touched prompt files; `agents/sonic-leader/workflow.md` = `688b9b6e…` (the safety-fix re-seal).
Inside an isolated `git archive 47a4d69bd` copy the same check is 217 OK / 0 non-OK — **the seal is correct at the tip**.

## 2 — Pin surface at the tip (9 surfaces)

| Surface | Tip measurement | Base / proof | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` | **41 passed** (0.9 s) | 41 passed (base snapshot) | **PASS** |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | pack `RESULT: FAIL (static)`; `PASS A8` at the tip (generator `--check` rc=0 inside the committed-tip copy; seal == HEAD blobs) | `FAIL A3` byte-identical at base (`room` allow entry exists at base; checker/pack/meta.json byte-identical) · `FAIL A9` residual 46 → 51, the +5 = exactly the declared files | pre-existing, **NEW=0** |
| `tests/unit/tools/test_prompt_section_reference_integrity.py` | `17 failed, 1918 passed` — failed ids **and** AssertionError messages byte-identical to base (diff rc=0) | 13 of 17 failing files byte-identical base↔HEAD; the 4 lane-edited ones carry the same defect/token/count (line drift +11 proven by line sha256) | pre-existing, **NEW=0** |
| `tests/unit/test_anomaly_report_duty_prompts.py` (committed-tip copy) | `1 failed, 18 passed` — only `TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`; `TestThePromptArtifactBaseline` **passes** at the tip | same 4-row stale set at base; `agents/leader/rule.md` current: base `9ee75e1f…` → tip `909eb745…` (WIP `78eb31a6…` absent) | pre-existing, **NEW=0** |
| `tests/unit/agents/test_aegis_security_family.py` | **556 passed** at the tip (the one failure inside the `git archive` copy is a gitless-copy artifact: the node shells out to `git diff`; it passes from the real checkout) | base leg skipped (green) | **PASS** |
| `tests/unit/test_frontend_lane_agents_fence.py` | `1 failed, 11 passed` **at the tip** (leg 1 green on the committed tree — `PROMPT-BASELINE: OK — 217`, rc=0); on the dirty tree leg 1 is red, scaling exactly with the uncommitted dirt (7 → 9) | leg 2 red at base too (12 offenders at `4bf02c12..origin/latest`); the branch's own `agents/` contribution is exactly the 13 declared paths | pre-existing, **NEW=0** |
| `tests/unit/tools/test_attestation_prompt_contract.py` | **52 passed** (measured on the committed-tip copy as well) | base leg skipped (green) | **PASS** |
| prompt-artifact baseline surface (3 legs) | `19 passed` + `20 passed, 0 failed` + `36 passed` (legs are hermetic: agents-root redirected to `tmp_path`, fixtures under `mktemp`) | — | **PASS** |
| `tests/test_chart_image_delivery_e2e.py` seal node (committed-tip copy) | `1 failed, 27 deselected` — same 4 stale rows, `agents/leader/rule.md` current `909eb745…` | identical set at base | pre-existing, **NEW=0** |

Digest-space note: the seal tripwire's `current` is sha256 of file **bytes**, not the git blob sha — the two spaces are not
interchangeable (base bytes `9ee75e1f…` / tip bytes `909eb745…` / WIP bytes `78eb31a6…`; git blobs `114276a9…` / `9007f0d8…` / `4a6e1fa6…`).

## 3 — ACs

**AC1 — 17 paths.** `git diff --name-only origin/latest` = 12 prompt files + `agents/.prompt-artifacts.sha256` + 2 planning docs
+ the 2 tester evidence files; `comm -3` empty in both directions; `17 files changed, 539 insertions(+), 38 deletions(-)`.
Both evidence files are tracked (added in `86cc63fca`).

**AC4 — `--force` / `-D` / `git clean`.** `--force|-D`: 12 hits — 11 added, all PROHIBITION ("never `--force`", "never `-D`",
"WITHOUT `--force`", "no clean at all"), plus 1 unchanged context line (the pre-existing "Warn before force operations" guard).
`git clean`: 8 hits — 5 added (3 scoped carve-outs at `giter/rule.md:11,56,120` + 2 outright "never `git clean`" in the G2 lines)
and 3 removed base lines. **No permissive use inside the Close Gate.**

**AC5 — canonical copies byte-identical (v3).** `agents/giter/workflow.md` 98–108 and `agents/sonic-developer/workflow.md` 76–86:
11 lines each, **3654 bytes** each, sha `b4187cba9510aaa1e5cc9d73c8e1fdebddb5db3d2e2a95d021d61ce1ac97eb3a` for both;
copy-vs-copy `diff` empty (rc=0); the spec's §1 fenced block is byte-identical to both.
Extraction note: the v3 paragraph's last line now reads `DONE means every CLOSE-CANDIDATE worktree…`, so an end anchor of
`/^DONE means every worktree/` matches nothing — use `^DONE means every CLOSE-CANDIDATE` or the line ranges.

**Previous-round defects — all closed at this tip:** the "from a checkout on latest" fossil is gone from added lines (0 hits);
`giter/rule.md:115` is backticked; `leader/workflow.md:63` names the Close Gate; the three `git clean` sites are scoped;
`leader/rule.md:108` carries the close duty; `sonic-leader/workflow.md:65` carries the close-candidate wording.

## 4 — Close Gate dry-run under v3 (read-only, 106-tree inventory)

Order G2 → G1 → G3 → G4. `origin/latest` anchored at `0f63e145d…` (did not move). Registry N = 106; zero `locked`/`prunable`.

| tree | G2 | G1 | G3 | G4 | verdict |
|---|---|---|---|---|---|
| `-wt-stage-v0.32.15` | 0 | rc=0 | release-stage | 0 | REFUSE G3 |
| `-wt-v3154-base` | 0 | rc=0 (behind 659) | `*-base` | 0 | REFUSE G3 |
| `-wt-scripts-pin` | 0 | rc=0 | scripts-pin | 0 | REFUSE G3 |
| `-wt-tool-usage-digest` | **120** (62 `D`, 58 `M`) | rc=0 | holds `latest` | 0 | REFUSE **G2+G3** |
| `-wt-pa-remedy-msg` | 0 | rc=0 (ahead 0) | — | 0 | **CLOSE-CANDIDATE** (branch exists, upstream unset, `origin/latest..B`=0 → verbs bound) |
| `-wt-ari-managing-empyrea` | **1** (`??` RESULTS) | rc=0 | — | 0 | REFUSE G2 |
| `-wt-ifg-guard` | 0 | **rc=1** (ahead 2) | — | 0 | REFUSE G1 |
| `-wt-rc-tg` | 0 | **rc=1**, detached, tip in **0** refs | — | 0 | REFUSE G1 `reason=no-branch` |
| `-wt-ari-stop-int` | **5** (2 `D`, 2 `M`, 1 `??`) | rc=0 | — | 0 | REFUSE G2 |

**Prefix-sibling hazard — CLOSED.** Synthetic proof: the old literal `grep -c "^…wt-ifg-guard"` returns **2** (it counts the
`-r2` sibling); the v3 anchored form returns **1**; sibling-only → **0**; exact path → **1**. Same for `…tool-usage-digest`
vs `…-base` (2 → 1). Live scans read 0/0 for both forms today (no sibling occupied), so the synthetic proof is the evidence.

## 5 — Cosmetic sweep

Bare (un-backticked) `wt-close:` / `wt-refuse:` tokens across the 12 touched prompt files: 7 occurrences on 4 lines.
`agents/sonic-developer/rule.md:62` (bare `wt-refuse:`) is **accepted** by the commissioner. Three further lines carry bare tokens:
`agents/giter/tools_note.md:91`, `agents/leader/workflow.md:64`, `agents/leader/workflow.md:668` — cosmetic findings; fix = wrap the
tokens in backticks (a prompt edit ⇒ seal re-pin ⇒ re-run the pin surface).

## 6 — Scope decision

ensure.md **Gate Tier 0** applies ("docs-only / `.agents/` diffs — changed-pack PASS covers the gate"): the diff touches
12 prompt files + the seal + 2 planning docs + 2 tester evidence files and **zero** `daemon/` or `tests/` code
(`git diff --quiet origin/latest HEAD -- daemon/ tests/` ⇒ rc=0). The Core `concurrency_atomic_unit_test` and the `dev.sh`
static grep were therefore **not run** (out of blast radius). Every surface that pins or hashes the touched files **was** run.
Full suite not warranted.

## 7 — SAFE / IMPLEMENTABLE at this tip

**SAFE — yes, on today's population.** The gate refuses exactly what must be protected: release-stage (G3-e), `-base` (G3-b),
scripts-pin (G3-c), the `latest`-holder (G3-d + G2), dirty trees (G2), unmerged branches (G1), and the orphaned detached tip
(G1 `reason=no-branch`, tip in 0 refs). The single close candidate is genuinely merged, clean and unoccupied. No tree would
wrongly pass. Caveats: the OURS leg has no defined evidence home (the creating lane's `wt.claim.<slug>` row lives in *that*
lane's store — unverifiable from another lane's context, though fail-closed); `git worktree remove` can still refuse a
`locked`/submodule tree that G2/G3 do not pre-check (caught post-hoc by `guard=verb`).

**IMPLEMENTABLE — every literal command is executable as written; three text gaps remain (no verdict flips today):**
(a) the G4 **cmdline leg is prose only** and its naive raw-substring form **self-matches** (`grep -l -a "<path>" /proc/*/cmdline`
returns 1 for every tree because the scanner's own argv carries the path; with `-f` pattern-file → 0) — implemented as written it
would refuse everything; the text must state the anchored-arg form (and exclude the scanner's own PID);
(b) the KV verb leaves `wt.active.<branch>.<task-id>` **unbound for a detached tree** (`branch=none`), and `<slug>`'s derivation
is unstated;
(c) the refusal receipt's singular `guard=<G#>` cannot encode a multi-guard refusal — tree 4 fails G2 **and** G3.
Hardening (not verdicts): `git fetch origin latest` has no defined failure verdict (should fail closed); `locked`/submodule
trees are only caught at the verb; `readlink -f` on a deleted cwd yields `" (deleted)"` and escapes the anchored pattern;
`grep -c` exits 1 on a zero count, so a `set -e` implementation aborts on the *good* case.

## 8 — Moving-tree disclosure (material, and the reason some readings had to be redone)

While this verification ran, a **v4 editing lane began rewriting the same worktree** (daemon log: instance `1f5796ff…`,
"Apply Close Gate v4 to Prompts"). Uncommitted edits to 9 prompt files (waves at 00:36:30Z, 00:41:04Z, 00:49:53Z; later the
2 planning docs as well) made the working tree a moving object, and `agents/.prompt-artifacts.sha256` was **not** re-pinned.
Consequences handled here: every file-reading surface that measured the dirty tree was re-measured against an isolated
`git archive 47a4d69bd` copy (seal tripwires, aegis, attestation, prompt-section integrity) — those are the tip numbers quoted
above; the dirty-tree readings are retained only as contamination evidence. The committed tip itself is internally consistent:
**HEAD blob == seal row** for every sampled file (e.g. `agents/leader/rule.md` tip blob `909eb745…` == seal row, working tree
`78eb31a6…` ≠ seal).
**Obligation for the v4 lane:** land the edits AND regenerate the seal (`generate_prompt_artifact_baseline.py`), then re-run the
scoped pin surface (the v4 WIP also edits the sentence adjacent to the frozen push-doctrine anchors in
`agents/sonic-leader/rule.md`, so gate 3 must be re-run) — and re-verify at the new tip.

## 9 — Findings carried forward (none blocking this tip)

Gate-text items: the three §7 gaps above; the cosmetic bare tokens of §5; `git fetch origin latest` mislabelled "explicit
refspec" (it is the branch-name form; it does refresh `refs/remotes/origin/latest`).
Out-of-branch debts: A3 `room` re-pin; A9 `AGENTS_FENCE_BASE` (3f45cd6dd) advance; the 4-row `SEALED_SHA_BASELINES` re-pin;
the frontend fence's fixed-base rule (structurally unsatisfiable for prompt-writing lanes — anomaly `e4c2e811`); the
bare-md/odd-fence debt (15 + 2 nodes) in `agents/charter/*` and 13 other prompt files; two worktrees holding `refs/heads/latest`
(anomaly `9b95f950`); `tests/upgrade_test_lib.sh:42-48` prints label-less `ok` lines.
