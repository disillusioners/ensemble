# ENSEMBLE-49 — staged verification of the Close-After-Merge prompt change (FINAL TIP `6b57921c1`, gate text v5)

Date: 2026-12-04 (UTC) · Tester: tester · **Tip under test: `6b57921c1`** (7 commits over `origin/latest` `0f63e145d`:
`03111ecfa` v1 → `ba64d3da6` v2 → `86cc63fca` v3 → `47a4d69bd` safety fix → `4eeebb798` v4 → `beac0fd0c` tester evidence
→ `6b57921c1` v5) · branch `feature/worktree-close-after-merge` · worktree `/home/nea/ensemble-src-wt-worktree-close-after-merge`.

> **SUPERSEDED:** the previous version of this file described tip `47a4d69bd` (gate text v3, paragraph `b4187cba…`, 3654 B).
> This version describes the **final tip `6b57921c1`** — v5 paragraph **`eec3a74a00a5f4daffde0836b6af3cf6bf929ddfc9a761e5df0083346a0cdbcc`, 4502 B, 11 lines**;
> **17 paths**, diffstat **+723 / −38** over `origin/latest`. The earlier passes (at `ba64d3da6` and `47a4d69bd`) are retained
> only as the defect lineage in §7.
>
> This file is tester evidence, committed pathspec-limited with its LESSONS twin; it is NOT a prompt artifact, so no seal re-pin applies.

## Verdict summary (tip `6b57921c1`)

| Step | Verdict | Headline evidence |
|---|---|---|
| 1 SEAL | **PASS** | `sha256sum -c agents/.prompt-artifacts.sha256` → 217 rows, **217 OK / 0 FAILED**, tail `agents/worker/workflow.md: OK`; generator `--check` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` (rc=0); re-verified inside a `git archive 6b57921c1` copy (217 OK / 0 non-OK, generator rc=0) |
| 2 GATES | **PASS — no new red** | 9 surfaces at the tip: 5 green, 4 red-but-PRE-EXISTING, **NEW=0 in every red** |
| 3 ACs | **PASS** | AC1 = exactly 17 paths (`comm` empty both ways; +723/−38) · AC4 = 12 `--force`/`-D` + 8 `git clean` hits, all prohibition / scoped carve-out / neutral context · AC5 = **raw-byte** identity: both copies and the spec §1 block are 11 lines / 4502 B / `eec3a74a…`, `cmp` rc=0 pairwise, zero trailing whitespace, stripped-variant size == raw |
| 4 DRY-RUN (v5) | **PASS 9/9** | every expected verdict confirmed; `guard=G2+G3` now encodable; rc-tg → G1 `reason=no-branch` |
| 5 TRAP PROOFS | **PASS (a)–(d)** | cmdline self-match demonstrated and made informational-only; `set -e` abort vs `|| true`; `(deleted)` demo; `fetch-failed` text + dry-run probes |
| 6 BARE-TOKEN SWEEP | **PASS** | 27 occurrences of `wt-close:`/`wt-refuse:` across the 12 touched files, **27 backticked, 0 bare** |
| 7/8 VERDICT | **PASS — fit to land** | SAFE and IMPLEMENTABLE at this tip; two non-blocking residuals (§8) |

## 1 — Seal

```
PYTHONDONTWRITEBYTECODE=1 sha256sum -c agents/.prompt-artifacts.sha256   → rc=0, 217 rows, 217 ": OK", 0 non-OK
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
                                                                       → PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256  (rc=0)
```
12 seal rows for the 12 touched prompt files; `agents/giter/workflow.md` = `93c7c613…`, `agents/sonic-developer/workflow.md` = `d8f13acf…`
(the two paragraph carriers), `agents/leader/rule.md` = `78eb31a6…` (the committed v4 bytes). The same two checks pass inside a
`git archive 6b57921c1` copy — the seal is correct at the tip independent of the working tree.

## 2 — Pin surface at the tip (9 surfaces)

File-reading modules were measured with `cwd` = a `git archive 6b57921c1` copy (tip) and a `git archive origin/latest` copy (base),
same venv — immune to a moving worktree. Git-dependent surfaces (the A8 pack's static checker, the fence's leg 2, aegis's one
`git diff` node) ran in the clean worktree (`status` 0 before and after).

| Surface | Tip | Base / proof | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` | **41 passed** — tip copy, base copy AND the worktree | 41 passed (base) | **PASS** — v5's edit adjacent to the frozen anchors in `sonic-leader/rule.md` broke none |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | `PASS A8` (seal 217/20, Ari plane==1), `FAIL A3`, `FAIL A9`, `SELF-TEST: PASS`, `RESULT: FAIL (static)`; Layer B `A2-real`/`A3-real`/`CHECKS: PASS`, `23 passed` | A3: `room` allow entry present at base; checker/pack/meta.json byte-identical. A9: 46 → 51, the +5 = exactly the declared files | pre-existing, **NEW reds 0** |
| `tests/unit/tools/test_prompt_section_reference_integrity.py` | `17 failed, 1918 passed` — failed ids **and** AssertionError messages byte-identical to base (diff rc=0) | snapshot fidelity proven vs `git show <ref>:<path>`; the 4 touched files named by failures carry the same token/count base↔tip | pre-existing, **NEW=0 / GONE=0** |
| `tests/unit/test_anomaly_report_duty_prompts.py` | `1 failed, 18 passed` (tip copy, base copy and the registered invocation) — only `TestTheSealRePin`; `TestThePromptArtifactBaseline` **passes** | identical 4-row stale set; `agents/leader/rule.md` current base `9ee75e1f…` → tip `78eb31a6…`, sealed `6a225b9f…` | pre-existing, **NEW=0** |
| `tests/unit/agents/test_aegis_security_family.py` | **556 passed** (clean worktree) | base skipped (green) | **PASS** |
| `tests/unit/test_frontend_lane_agents_fence.py` | `1 failed, 11 passed` — leg 1 **PASS** (generator rc=0, `PROMPT-BASELINE: OK — 217`), leg 3 armed (0 skipped) | leg 2 red at base (12 offenders in `4bf02c12..origin/latest`); own contribution exactly 13 `agents/` paths; 12 + 13 − 1 = 24 | pre-existing, **NEW=0** |
| `tests/unit/tools/test_attestation_prompt_contract.py` | **52 passed** (tip copy; seal re-verified 217/217 before and after) | base skipped (green) | **PASS** |
| prompt-artifact baseline surface (3 legs) | **19 passed** · **20 passed, 0 failed** · **36 passed** (leg 2 pre-flight: mktemp fixtures only, `stage.sh` never executed); registered `edit_file_flexibility_unit_test` 227 passed / 2 platform-skips | — | **PASS** |
| `tests/test_chart_image_delivery_e2e.py` seal node | `1 failed, 27 deselected` — same 4 stale rows | identical set at base | pre-existing, **NEW=0** |

## 3 — ACs

**AC1 — 17 paths.** `git diff --name-only origin/latest` = 12 prompt files + `agents/.prompt-artifacts.sha256` + 2 planning docs + the
2 tester evidence files; `comm -3/-23/-13` all empty; `17 files changed, 723 insertions(+), 38 deletions(-)`. `6b57921c1` itself touches
9 files (+69/−34): the spec, the overview, the seal, `giter/{tools_note,workflow}.md`, `leader/workflow.md`,
`sonic-developer/{rule,workflow}.md`, `sonic-leader/rule.md`. `daemon/` and `tests/` untouched (rc=0).

**AC4 — `--force` / `-D` / `git clean`.** `--force|-D`: 12 hits — 11 added prohibitions ("never `--force`", "never `-D`", "WITHOUT
`--force`", "no --force") + 1 unchanged context line (the pre-existing "Warn before force operations" guard). `git clean`: 8 hits —
3 removed base lines (the pre-amendment forms), 3 scoped carve-outs at `giter/rule.md:12,57,121` ("outside the Close Gate only —
Close Gate G2: no clean at all"), 2 outright prohibitions in the G2 lines. **No permissive use inside the Close Gate.**

**AC5 — raw-byte identity (no stripping anywhere).** Anchors: `^Close-after-merge (worktree lifecycle` and `^DONE means every
CLOSE-CANDIDATE worktree` — exactly one of each per file; giter 98–108, sonic-developer 97–107. Extractions by anchor range and by
line range both hash to **`eec3a74a00a5f4daffde0836b6af3cf6bf929ddfc9a761e5df0083346a0cdbcc`** (11 lines, 4502 B) for both copies and
for the spec §1 block (fences at lines 11/23, block 12–22). `cmp` rc=0 for copy↔copy and spec↔each copy; `diff` empty. Zero lines with
trailing spaces in all three; zero tabs; final byte `\n` identical. The whitespace-stripped variant is also 4502 B — stripping hides
nothing, so the earlier 1-byte trailing-blank divergence cannot be masked at this tip.

**Prior-round defects — all closed at this tip:** no added line contains "from a checkout on latest"; `giter/rule.md` `git branch -d`
row backticked; `leader/workflow.md:63` names the Close Gate; the three `git clean` sites scoped; `leader/rule.md:108` carries the close
duty; `sonic-leader/workflow.md` carries the close-candidate wording; bare receipt tokens zero.

## 4 — Close Gate dry-run under v5 (read-only, 106-tree inventory; `origin/latest` anchored `0f63e145d`; zero `locked`/`prunable`)

| tree | G2 | G1 | G3 | G4 | verdict |
|---|---|---|---|---|---|
| `-wt-stage-v0.32.15` | 0 | rc=0 | release-stage | 0 | REFUSE G3 |
| `-wt-v3154-base` | 0 | rc=0 (behind 659) | `*-base` | 0 | REFUSE G3 |
| `-wt-scripts-pin` | 0 | rc=0 | scripts-pin | 0 | REFUSE G3 |
| `-wt-tool-usage-digest` | **120** (62 `D`, 58 `M`) | rc=0 | holds `latest` | 0 | REFUSE **`guard=G2+G3`** |
| `-wt-pa-remedy-msg` | 0 | rc=0 (ahead 0) | — | 0 | **CLOSE-CANDIDATE** |
| `-wt-ari-managing-empyrea` | **1** (`??` RESULTS) | rc=0 | — | 0 | REFUSE G2 |
| `-wt-ifg-guard` | 0 | **rc=1** (ahead 2) | — | 0 | REFUSE G1 |
| `-wt-rc-tg` | 0 | **rc=1**, detached, `for-each-ref --contains` → **0** | — | 0 | REFUSE G1 `reason=no-branch` |
| `-wt-ari-stop-int` | **5** (2 `D`, 2 `M`, 1 `??`) | rc=0 | — | 0 | REFUSE G2 |

G4 was evaluated with the v5 form — `for p in /proc/[0-9]*; do readlink -f "$p/cwd"; done 2>/dev/null | grep -c "^<realpath>/\|^<realpath>$" || true`
— counting 0 for all nine; the cmdline leg was computed informationally only (anchored per-arg count 0 for all nine).

## 5 — Trap proofs (read-only)

**(a) cmdline self-match.** `grep -l -a "<realpath of pa-remedy-msg>" /proc/[0-9]*/cmdline | wc -l` → **2**; the matching pid's argv is
the scanner itself (`/bin/sh -c rp=/home/nea/ensemble-src-wt-pa-remedy-msg …`). With the pattern supplied via `-f <file>` the count is **0**.
v5 text (`agents/giter/workflow.md:104`, byte-identical in the sonic-developer copy): "The cmdline leg (`/proc/*/cmdline`) is
INFORMATIONAL ONLY and is NEVER a refusal trigger — a naive substring scan self-matches the scanner's own argv." The nine verdicts
never used the cmdline count.

**(b) `grep -c` exit status under `set -e`.** Without `|| true`: `bash -c 'set -e; n=$(… | grep -c "^<realpath>/\|^<realpath>$"); echo …'`
→ **no `reached` line, rc=1** (aborts on the zero-count — the good — case). With the v5 form (`|| true`) → **`reached n=0`, rc=0**.
Positive control (`printf "<realpath>/sub" | grep -c …`) → 1, rc=0. v5 text: "COUNT THE MATCHES, NOT THE EXIT STATUS (`grep -c` exits 1
on a zero count, so append `|| true` …)".

**(c) `(deleted)` suffix.** Controlled demo (plain `/tmp` scratch, confirmed not a registered worktree, removed): an exiting process's
cwd reads `/tmp/…delcwd.kt7sBq (deleted)`; the anchored pattern counts **0** for it. v5 text: "a `(deleted)` suffix means the process is
exiting — not a hit".

**(d) fetch failure.** `reason=fetch-failed` occurs once in each copy (giter `:102`): "if the fetch fails there is NO verdict — refuse
(`reason=fetch-failed`)". `git fetch --dry-run origin latest` → rc=0, `origin/latest` unchanged; `git fetch --dry-run origin
nonexistent-ref-ens49-probe` → **rc=128** ("couldn't find remote ref") — the failure shape the text turns into a refusal.

## 6 — Bare-token sweep

Across the 12 touched prompt files: **27 occurrences** of `wt-close:` / `wt-refuse:` — **27 backticked, 0 bare** (per file:
giter/workflow 2+5, sonic-developer/workflow 2+5, leader/workflow 2+2, sonic-leader/workflow 2+3, sonic-developer/rule 0+1,
sonic-leader/rule 0+1, giter/tools_note 1+1; the other five files 0).

## 7 — Defects across the passes and their disposition at `6b57921c1`

**Count correction.** The `47a4d69bd`-era report said "3 substantive defects" while listing more; the consistent figure is: **5
substantive lane-attributable defects** (D1–D5, found in the first pass at `ba64d3da6`), **6 gate-text traps** (T1–T6, found in the
v3 pass at `47a4d69bd`), and **2 cosmetic classes** (C1–C2). Every one is addressed at `6b57921c1` except the two residuals in §8.

| # | Defect (where found) | Disposition |
|---|---|---|
| D1 | Amendment A incomplete — `git branch -d … from a checkout on latest` fossil at `giter/workflow.md:97,:184` and `leader/workflow.md:668` (first pass) | **Fixed v3** — upstream-judged form everywhere; 0 added lines carry the fossil |
| D2 | Gate text unbound for detached trees (`<branch-tip>`, `<branch>`) (first pass) | **Fixed v3** (`<tip>` = `rev-parse HEAD`; `branch=none` skip) and **v5** (KV rows "LIST them from its own KV read first; a detached tree has no branch-scoped row") |
| D3 | G4 overstated and prefix-unsafe (exe leg blind to `.venv` interpreters; literal `^<tree>` counts siblings) (first pass) | **Fixed v3** (boundary-anchored cwd leg; exe leg dropped) and **v5** (cmdline leg informational-only; `(deleted)`; `|| true`) |
| D4 | `giter/rule.md` general `git clean` guidance contradicted G2's "never `git clean`" (first pass) | **Fixed v3** — the three sites scoped "outside the Close Gate only" |
| D5 | `leader/workflow.md:63` primary Git Flow omitted the Close Gate/receipt its next line required (first pass) | **Fixed v3** — `:63` runs the Close Gate after the push and asks for the receipt |
| T1 | G4 cmdline leg's raw-substring form self-matches the scanner's argv → would refuse every tree (v3 pass) | **Fixed v5** — informational-only, never a trigger (proof §5a) |
| T2 | `grep -c` exits 1 on zero → `set -e` aborts on the good case (v3 pass) | **Fixed v5** — `|| true` prescribed (proof §5b) |
| T3 | `wt.active.<branch>.<task-id>` unbound for a detached tree (v3 pass) | **Fixed v5** (see D2) |
| T4 | Singular `guard=<G#>` could not encode a multi-guard refusal — tree 4 fails G2 **and** G3 (v3 pass) | **Fixed v5** — `(several guards failed: guard=G2+G3)` |
| T5 | `git fetch origin latest` failure had no defined verdict (v3 pass) | **Fixed v5** — `reason=fetch-failed`, fail-closed (proof §5d) |
| T6 | `readlink -f` on a deleted cwd yields `" (deleted)"` and escaped the anchored pattern (v3 pass) | **Fixed v5** — "(deleted) … not a hit" (proof §5c) |
| C1 | `giter/rule.md` `git branch -d` table row lost its backticks (first pass) | **Fixed v3** |
| C2 | Bare `wt-close:`/`wt-refuse:` tokens (1 accepted + 3 more lines) (v3 pass) | **Fixed v5** — 0 bare (§6) |

## 8 — SAFE / IMPLEMENTABLE at `6b57921c1`, and residuals

**SAFE — yes.** The gate refuses exactly what must be protected: release-stage (G3), `-base` (G3), scripts-pin (G3), the `latest`-holder
(G3 and G2, now encodable as one line), dirty trees (G2), unmerged branches (G1), the orphaned detached tip (G1 `reason=no-branch`,
0 refs). The single close candidate is merged, clean and unoccupied. Nothing would wrongly pass; the two traps that could have made it
wrongly refuse *everything* (T1, T2) are closed and proven.

**IMPLEMENTABLE — yes: every literal command in the v5 text executes as written** (`git -C <path> status --porcelain`, `git fetch origin
latest` (dry-run probes rc=0 / rc=128), `git -C <path> rev-parse HEAD`, `git merge-base --is-ancestor`, `git for-each-ref --contains`,
`realpath <path>`, the G4 command with `|| true`, `git worktree list --porcelain | grep -c '^worktree '` → 106). The mutating verbs were
not executed (read-only commission): `git worktree remove` refuses dirty/locked trees per its manpage, `--set-upstream-to`/`-d` exist
per `git branch -h`. Placeholders are bound in every legal state: `<tip>` via `rev-parse HEAD`, detached trees skip the branch verbs with
`branch=none`, KV rows are listed from the lane's own read. `delete_keys` remains a tool-lane call (one key per call).

**Fit to land on `latest` with no promote — YES, from the testing standpoint:** seal intact, no new red across the 9-surface pin set
(every red pre-existing with NEW=0), AC1/AC4/AC5 green with raw-byte identity, gate SAFE and IMPLEMENTABLE, 0 bare tokens.

**Residuals I would still fix before the gate is ever used live (non-blocking):**
1. **`locked` / submodule trees are not pre-checked by G2/G3** — they pass all four guards and are refused only at the verb
   (`guard=verb`). Safe (git refuses) but post-hoc; the porcelain `locked` marker is free to read — add it to G3.
2. **The OURS leg's evidence home is lane-relative** ("my creation receipt, or its `wt.claim.<slug>` row") — fail-closed, but another
   lane's context cannot verify it (this lane's KV holds no `wt.claim.<slug>` row for any of the nine trees). Acceptable by design;
   name the receipt home explicitly when the gate is generalized.
3. **Occupancy is cwd-centric by design** — a process launched from a tree's `.venv` with its cwd elsewhere is invisible to G4
   (the exe leg was dropped because uv symlinks resolve out of the tree; the cmdline leg is informational). Documented, accepted.
4. **Out-of-branch debts** (unchanged): the fixed-base fence `LANE_BASE` rule (structurally unsatisfiable for prompt-writing lanes —
   anomaly `e4c2e811`); A3 `room` re-pin; A9 `AGENTS_FENCE_BASE`; the 4-row `SEALED_SHA_BASELINES` re-pin; bare-md/odd-fence debt
   (15 + 2 nodes); two worktrees holding `refs/heads/latest` (anomaly `9b95f950`); `tests/upgrade_test_lib.sh:45,52` label-less `ok` lines;
   PACKS.md rows 1520 (`anomaly_report_duty_prompts` records 19/19 PASS while red today), 5895, 5904, 2819 under-fenced/stale, and no
   pack registered for this lane's pin surface (tester doc debt — to apply in the main checkout after merge).
5. **Observation:** the canonical checkout `/home/nea/ensemble-src` shows porcelain count 20 (pre-existing, untouched by this commission).
