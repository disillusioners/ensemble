# ENSEMBLE-49 — staged verification of the Close-After-Merge prompt change (FINAL TIP `26949557e`, gate text v6)

Date: 2026-12-04 (UTC) · Tester: tester · **Tip under test: `26949557e`** (9 commits over `origin/latest` `0f63e145d`:
`03111ecfa` v1 → `ba64d3da6` v2 → `86cc63fca` v3 → `47a4d69bd` safety fix → `4eeebb798` v4 → `beac0fd0c` tester evidence →
`6b57921c1` v5 → `c6183ad19` tester evidence → `26949557e` v6) · branch `feature/worktree-close-after-merge` · worktree
`/home/nea/ensemble-src-wt-worktree-close-after-merge`.

> **SUPERSEDED:** the previous version of this file described tip `6b57921c1` (gate text v5, paragraph `eec3a74a…`, 4502 B).
> This version describes the **final tip `26949557e`** — v6 paragraph **`8fa3cd6ddbbb64c843f58229baec1c2558d5a2dad49bdc465ac2dd0f636e0e3a`, 4945 B, 11 lines**;
> **9 commits**, **17 paths**, diffstat **+808 / −38** over `origin/latest` (v6 itself: 9 files, +84/−29; 6 seal rows moved).
> The earlier passes (`ba64d3da6`, `47a4d69bd`, `6b57921c1`) are retained only as the defect lineage in §7.
>
> This file is tester evidence, committed pathspec-limited with its LESSONS twin; it is NOT a prompt artifact, so no seal re-pin applies.

## Verdict summary (tip `26949557e`, v6 scope)

| Step | Verdict | Headline evidence |
|---|---|---|
| 1 SEAL | **PASS** | `sha256sum -c` → 217 rows, **217 OK / 0 FAILED**; generator `--check` → `PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256` rc=0; re-verified inside a `git archive 26949557e` copy |
| 2 RAW-BYTE IDENTITY | **PASS** | giter 99–109, sonic-developer 98–108, spec §1 block 12–22: 11 lines / **4945 B** / `8fa3cd6d…` for all three; `cmp` rc=0 pairwise; zero trailing whitespace; stripped == raw |
| 3 GATES (v6 scope) | **PASS — no new red** | gate 3 **41/41** (tip copy, base copy, worktree); A8 **PASS** (A3/A9 pre-existing); anomaly tripwire `1 failed, 18 passed` and chart seal node `1 failed, 27 deselected` — identical 4-row stale set at base, **NEW=0** |
| 4 G4 SYNTHETIC PROOFS | **PASS (a)–(f)** | sibling `(c)` → 0, `(deleted)` `(d)` → 0, `set -e` zero-count `(e)` → `reached n=0` rc=0, self-PID exclusion **partial** (confirmed) with the cwd-outside rule load-bearing |
| 5 POLICY SYMMETRY | **PASS** | both teams encode G2/G1/G4 → re-dispatch once, then OPEN ITEM; G3 → receipt line only; acceptance = a receipt line per close-candidate |
| 6 ACs | **PASS** | AC1 17 paths (`comm` empty; +808/−38); AC4 12 `--force`/`-D` + 8 `git clean` hits, no permissive use; **G3 `locked` clause in both copies** (registry `locked` count 0 ⇒ no verdict change today); 29 backticked / 0 bare tokens |
| 7 EVIDENCE | **DONE** | this file + LESSONS twin → committed pathspec-limited |
| 8 VERDICT | **PASS — fit to land** | SAFE and IMPLEMENTABLE at this tip; residuals in §8 are non-blocking |

## 1 — Seal

```
PYTHONDONTWRITEBYTECODE=1 sha256sum -c agents/.prompt-artifacts.sha256   → rc=0, 217 rows, 217 ": OK", 0 non-OK
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/protection/generate_prompt_artifact_baseline.py --check --tree .
                                                                       → PROMPT-BASELINE: OK — 217 versioned artifact(s) match .prompt-artifacts.sha256  (rc=0)
```
Paragraph carriers in the seal: `agents/giter/workflow.md` = `a2bcc636…`, `agents/sonic-developer/workflow.md` = `1d7bd6e2…`.
v6 moved exactly **6** seal rows (6 insertions / 6 deletions vs `c6183ad19`). The same two checks pass inside the `git archive 26949557e` copy.

## 2 — Raw-byte identity (no stripping anywhere)

Anchors `^Close-after-merge (worktree lifecycle` … `^DONE means every CLOSE-CANDIDATE worktree` occur exactly once per file
(giter 99 & 109; sonic-developer 98 & 108). Anchor-range extractions and line-range extractions both hash to
**`8fa3cd6ddbbb64c843f58229baec1c2558d5a2dad49bdc465ac2dd0f636e0e3a`** (11 lines, 4945 B). Spec §1 fences at lines 11/23; block 12–22
has the same digest; `cmp` rc=0 copy↔copy and spec↔each copy. Zero lines matching `' $'`, zero tabs, identical final `\n`;
the whitespace-stripped variant is also 4945 B — stripping hides nothing.

## 3 — Gate surface at the tip

**Measured at `26949557e` (v6 scope):**

| Surface | Tip | Base / proof | Verdict |
|---|---|---|---|
| `tests/unit/test_sonic_push_doctrine_pins.py` | **41 passed** — tip copy, base copy AND the worktree | v6 edited `sonic-leader/rule.md:19` and `sonic-developer/rule.md:62` next to the frozen anchors; none broke | **PASS** |
| `test/packs/sonic_agent_defs_unit_test.sh` (A8) | **`PASS A8`**, `FAIL A3`, `FAIL A9`, `SELF-TEST: PASS`, `RESULT: FAIL (static)`; Layer B `A2-real`/`A3-real`/`CHECKS: PASS`, `23 passed` | A3: `room` allow entry present at base; checker/pack/meta.json byte-identical. A9: 46 → 51, +5 = the declared files | pre-existing, **NEW reds 0** |
| `tests/unit/test_anomaly_report_duty_prompts.py` | `1 failed, 18 passed` (tip copy and base copy) — only `TestTheSealRePin`; `TestThePromptArtifactBaseline` **passes** at the tip | identical 4-row stale set | pre-existing, **NEW=0** |
| `tests/test_chart_image_delivery_e2e.py` seal node | `1 failed, 27 deselected` (tip and base) — same 4 rows | identical set | pre-existing, **NEW=0** |

`agents/leader/rule.md` digest lineage: base bytes `9ee75e1f…` → tip bytes `78eb31a6…` (== the 217-row seal row 119, which is why the
baseline node passes); the 35-row `SEALED_SHA_BASELINES` fixture still carries `6a225b9f…` — stale at base already.

**Carried from the v5 pass at `6b57921c1` (NOT re-measured at `26949557e`; v6 changed 5 prompt files + the seal):**
`test_prompt_section_reference_integrity.py` 17 failed / 1918 passed (byte-identical messages, NEW=0) · `test_aegis_security_family.py`
556 passed · `test_frontend_lane_agents_fence.py` 1 failed / 11 passed (leg 1 PASS, leg 2 pre-existing) ·
`test_attestation_prompt_contract.py` 52 passed · prompt-artifact baseline surface 19 / 20 / 36 passed. The dev lane's own E-8 run
reports "surfaces 5/6/8 unchanged"; a 5-minute tester re-run of these five at the final tip is available on request.

## 4 — G4 synthetic proofs with the v6 command text

Command: `for p in /proc/[0-9]*; do [ "${p#/proc/}" = "$$" ] && continue; readlink -f "$p/cwd"; done 2>/dev/null | grep -v '(deleted)' | grep -c "^<realpath>/\|^<realpath>$" || true`
(run in a mktemp dir: `<realpath>` = `$SCRATCH/wt`, sibling = `$SCRATCH/wt-r2`).

| Proof | Input | Count | Meaning |
|---|---|---|---|
| (a) | `<realpath>` | **1** | the root is a hit (positive control) |
| (b) | `<realpath>/sub` | **1** | a descendant is a hit |
| (c) | `<realpath>-r2`, `<realpath>-r2/sub` | **0** | prefix-sharing sibling is NOT a hit (raw `grep -c` rc=1 here — `|| true` load-bearing) |
| (d) | `<realpath>/sub (deleted)`, `<realpath> (deleted)` | **0** | the `grep -v` empties the stream before the anchor runs |
| (e) | `set -e`, zero-count: WITHOUT `\|\| true` → **no output, rc=1** (abort); WITH → **`reached n=0`, rc=0**; full live pipeline against `pa-remedy-msg` from a cwd outside any tree → **`live n=0`, rc=0** (raw `/proc` census empty) | | |
| (f) | In the pipeline segment `$$` = **parent** PID (1093833) while `$BASHPID` = the subshell's (1093835). Full command from **inside** the fake tree → **3** (its own loop + two grep subshells; the live listing names `grep -v (deleted)` and `grep -c ^…` sitting in the tree); from **outside** → **0**; with a genuine `sleep` occupant: outside → **1**, inside → **5**. `$BASHPID` variant: inside → 2, outside → 0 | | the `[ … = "$$" ]` exclusion is **PARTIAL**; the operative protection is the text's mandate to run from a cwd OUTSIDE the tree (`giter/workflow.md:105`) |

## 5 — Policy symmetry (verbatim carriers)

- `leader/workflow.md:64` — "a G2/G1/G4 refusal keeps the commission OPEN (one re-dispatch, then an open item); a G3 refusal is relayed as-is and never forced"
- `leader/rule.md:108` — "A G2/G1/G4 refusal … keeps the commission OPEN: one re-dispatch, then the refusal rides my report as an open item. A G3 refusal is a receipt line only and never blocks DONE."
- `sonic-leader/workflow.md:65` — "a `wt-refuse:` with guard G2, G1 or G4 is re-dispatched to sonic-developer ONCE; if it still refuses, the refusal rides my verdict report as an OPEN ITEM; a `wt-refuse: guard=G3` line is a receipt line only …"
- `sonic-leader/rule.md:19` — "a G2/G1/G4 refusal keeps the run OPEN: one re-dispatch, then an open item … protected-class trees … are reported as `wt-refuse: guard=G3` and never closed"
- `sonic-developer/rule.md:62` — the done-clause: "… a run is not done while any CLOSE-CANDIDATE worktree I created … is still registered without a `wt-refuse:` line."

Both teams encode (i) G2/G1/G4 → re-dispatch once, then OPEN ITEM; (ii) G3 → receipt line only, never blocks DONE; (iii) acceptance = every
close-candidate carries a receipt line (not "the tree is gone"). No missing clause on either side.

## 6 — ACs at `26949557e`

**AC1 — 17 paths**, `comm -3/-23/-13` empty; `17 files changed, 808 insertions(+), 38 deletions(-)`. **AC4 —** 12 `--force`/`-D` hits and
8 `git clean` hits, every one a prohibition, a scoped carve-out, or neutral context; **no permissive use inside the Close Gate**.
**G3 `locked` clause** — "any tree whose `git worktree list --porcelain` entry carries `locked`" occurs once in each copy (giter `:104`,
sonic-developer `:103`); the registry currently carries **0** `locked` entries (106 worktrees), so the new clause changes no verdict today.
**Bare tokens** — 29 occurrences of `wt-close:`/`wt-refuse:` across the 12 touched files, **29 backticked, 0 bare**. Backticks at
`giter/rule.md:91` and `giter/workflow.md:110` present; the `giter/workflow.md:97` chained-cleanup caveat present; the E-9 heading
(`### Close Gate (worktree lifecycle)` at `sonic-developer/workflow.md:96`) in place.

## 7 — Defect lineage and v6 disposition

**Count (consistent across passes): 5 substantive lane-attributable defects (D1–D5), 6 gate-text traps (T1–T6), 2 cosmetic classes (C1–C2),
plus the v3-round hardening items H1 (`locked`/submodule pre-check) and H2 (`(deleted)` cwd).** All are addressed at `26949557e`.

| # | Item | Disposition |
|---|---|---|
| D1 | "from a checkout on latest" fossil ×3 | fixed v3 |
| D2 | detached-tree placeholders (`<tip>`, `<branch>`, KV key) | fixed v3 (`branch=none`) + v5 (KV rows listed from own read) |
| D3 | G4 overstated / prefix-unsafe | fixed v3 (anchored cwd leg) + v5/v6 (cmdline informational; `(deleted)`; `\|\| true`) |
| D4 | `giter/rule.md` `git clean` guidance vs G2 | fixed v3 (scoped carve-outs) |
| D5 | `leader/workflow.md:63` missing the gate/receipt | fixed v3 |
| T1 | cmdline self-match | fixed v5 — informational only |
| T2 | `grep -c` exit under `set -e` | fixed v5 — `\|\| true`; re-proven at v6 (§4e) |
| T3 | detached KV key | fixed v5 |
| T4 | single-guard receipt | fixed v5 — `guard=G2+G3` |
| T5 | fetch-failure verdict | fixed v5 — `reason=fetch-failed` |
| T6 / E-2 | `(deleted)` cwd suffix | fixed v5 (classification) → **v6: `grep -v '(deleted)'` in the pipeline** (E-2 closed; §4d) |
| H1 | `locked`/submodule trees caught only at the verb | **fixed v6 — G3 `locked` clause** (E-locked closed; §6) |
| H2 | self-PID exclusion | **v6 — `[ "${p#/proc/}" = "$$" ] && continue` + "run it from a cwd OUTSIDE the tree"** (E-3 shipped; exclusion confirmed PARTIAL, cwd rule load-bearing — §4f) |
| E-1 | synthetic self-check of the G4 grep half | **closed at v6** — (a)–(e) reproduced independently (§4) |
| E-4 / E-5 | `grep -c` exit / boundary anchor | **closed at v6** — §4 (c), (e) |
| E-6 / E-9 | shifted ranges re-derived | **closed** — anchors and line ranges agree (`8fa3cd6d…`) |
| E-7 | seal re-pinned after v6 byte changes | **closed** — 217 OK, 6 rows moved |
| E-8 | pin surface no new red | **closed for the v6-scoped surfaces** (gate 3, A8, tripwires); the other five surfaces are carried from v5 (§3) |
| C1 | `git branch -d` backticks | fixed v3 |
| C2 | bare receipt tokens | fixed v5 — 0 bare; **v6 adds backticks at `giter/rule.md:91` / `giter/workflow.md:110`** |

## 8 — SAFE / IMPLEMENTABLE at `26949557e`, and residuals

**SAFE — yes.** The guard set is unchanged from the v5 dry-run (9/9 verdicts) and v6 only *adds* a refusal class (locked/submodule trees, G3),
so no tree that was refused can now pass and no protected tree passes today (registry `locked` count 0). The traps that could have made the gate
wrongly refuse everything (cmdline self-match; `grep -c` abort) remain closed; the self-PID exclusion is partial by construction but the text's
cwd-outside mandate is the operative rule and is stated as such.

**IMPLEMENTABLE — yes: every literal command executes as written**, including the v6 G4 pipeline (run from a cwd outside the tree, under
`set -e`, counting 0 with `|| true`). One operational note, not a defect: the `[ … = "$$" ]` exclusion skips only the parent shell's entry
inside a pipeline (`$$` is the parent's PID there) — running the scan from outside the tree is what makes the count honest; the text says so.

**Fit to land on `latest` with no promote — YES**, from the testing standpoint, for the v6-scoped surface: seal intact, raw-byte identity
three ways, gate 3 41/41, A8 PASS, tripwires pre-existing with NEW=0, AC1/AC4 green, locked clause present, policy symmetric, 0 bare tokens.

**Residuals (non-blocking):**
1. Five pin surfaces are carried from the v5 pass rather than re-measured at this tip (psri, aegis, fence, attestation, baseline surface) —
   a 5-minute re-run closes this if wanted.
2. The self-PID exclusion could use `$BASHPID` in addition to `$$` (trims 3 → 2 inside a tree) — cosmetic, since the cwd rule is load-bearing.
3. The OURS leg's evidence home is lane-relative (fail-closed, unverifiable cross-lane); occupancy is cwd-centric by design (documented).
4. Out-of-branch debts unchanged: the fixed-base fence `LANE_BASE` rule (anomaly `e4c2e811`); A3 `room` re-pin; A9 `AGENTS_FENCE_BASE`; the
   4-row `SEALED_SHA_BASELINES` re-pin; bare-md/odd-fence debt (15 + 2 nodes); two worktrees holding `refs/heads/latest` (anomaly `9b95f950`);
   `tests/upgrade_test_lib.sh:45,52` label-less `ok` lines; the `sonic_agent_defs_unit_test.sh:9` header claims a 240 s self-cap that does not
   exist (Layer A has no timeout wrapper; anomaly `fee66fb5`); PACKS.md rows 1520/5895/5904/2819 stale or under-fenced, and no pack registered
   for this lane's pin surface (tester doc debt — to apply in the main checkout after merge).
5. Observation: the canonical checkout `/home/nea/ensemble-src` shows porcelain count 20 (pre-existing, untouched).

**FULL PIN-SURFACE RE-RUN AT `26949557e` (2026-12-04, tester):** all 9 surfaces re-measured at the final tip — `test_sonic_push_doctrine_pins.py` **41/41** (tip copy, base copy, worktree) · `sonic_agent_defs_unit_test.sh` **PASS A8** with `FAIL A3`/`FAIL A9` pre-existing and Layer B green (NEW reds **0**) · `test_prompt_section_reference_integrity.py` `17 failed, 1918 passed` at tip **and** base with byte-identical FAILED ids **and** AssertionError messages (**NEW=0, GONE=0**) · `test_aegis_security_family.py` **556 passed** · `test_frontend_lane_agents_fence.py` `1 failed, 11 passed` (leg 1 **PASS** `PROMPT-BASELINE: OK — 217`; leg 2 pre-existing — base range 12 + own 13 − overlap 1 = 24) · `test_attestation_prompt_contract.py` **52 passed** · prompt-artifact baseline surface **19 / 20 / 36 passed** (leg 2 pre-flight SAFE; stage.sh never executed) · `test_anomaly_report_duty_prompts.py` `1 failed, 18 passed` (only `TestTheSealRePin`; `TestThePromptArtifactBaseline` **passes**; 4-row stale set identical at base, **NEW=0**) · chart-image seal node `1 failed, 27 deselected` (same 4 rows, **NEW=0**); seal 217/217 OK + generator `--check` rc=0; raw-byte identity `8fa3cd6d…`/4945 B/11 lines across both copies and the spec §1 block; `status` 0 before and after every run → **NO NEW RED ANYWHERE — the full pin surface is green-or-pre-existing at this tip.**
