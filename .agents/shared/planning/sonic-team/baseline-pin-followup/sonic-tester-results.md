# Sonic Tester RESULTS — baseline-pin-followup (N1 / N3 / N7)

**Verdict: `TEST: NEEDS-REVISION`** — every acceptance step reproduces and there are
ZERO new reds, but the NEW N3 comment ships a demonstrably FALSE clause
("no second enumeration of the set exists in the tree"), and the N3 refusal rests
on that false premise. Anomaly `44833a69-28cd-4dc9-9571-62254da507b5` (major).

| | |
|---|---|
| Repo | `/home/nea/ensemble-src` |
| Base | `511a6e770c2ae98b45fd6b70c05397918986c4f4` |
| Merged tip | `351188088fdccb8d28283c6bdbe73201078d8844` (pushed to `origin/latest`) |
| Diff range | `511a6e770..351188088` |
| Scratch worktrees | `-wt-test-bpp` (merged), `-wt-test-bpp-base` (base), `-wt-test-bpp-grown` (synthetic corpus), `-wt-test-bpp-seal` (seal mutants) — ALL REMOVED |
| Canonical checkout | untouched (branch `maint/reattach-20261222T064816Z`, dirty, pre-existing) |

## Suite counts

| | base `511a6e770` | merged `351188088` | delta |
|---|---|---|---|
| pytest (same file selection; the new file does not exist at base) | **1 failed, 886 passed** (95.42 s) | **1 failed, 901 passed** (109.47 s; re-run 103.59 s) | **+15 = the new agreement file. ZERO new reds.** |
| pack `--static` | rc=1, 23 PASS, **5 FAIL** (A9/A12/A25/A26/A27), **A8 PASS** | rc=1, 23 PASS, **5 FAIL** (A9/A12/A25/A26/A27), **A8 PASS** | **whole output file BYTE-IDENTICAL** |
| pack `--self-test` | rc=0, **106** legs RED, **0 VACUOUS** | rc=0, **110** legs RED, **0 VACUOUS** | +4 new legs, none vacuous |
| pack `--real` | rc=0, CHECKS: PASS | rc=0, CHECKS: PASS | identical |
| registered wrapper `sonic_agent_defs_unit_test.sh` | rc=1 `RESULT: FAIL (static)` | rc=1 `RESULT: FAIL (static)` | verdict lines **IDENTICAL** (the 5 pre-existing reds) |
| generator `--check` | OK, 253 artifacts | OK, 253 artifacts | identical |
| `git diff 511a6e770..351188088 -- agents/` | — | **EMPTY** | shipped corpus + baseline untouched |

The ONE failing node is PRE-EXISTING and byte-identical at base and merged
(only the source line number shifts 639 → 640, explained by the +1 net line the
pointer docstring adds to that same file):

```
FAILED tests/unit/test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes
E   AssertionError: the sealed rows are stale (the tripwire is a HARD RED):
        - daemon/constants.py: baseline=83c480df66f3… current=ef5efb588329…
```

## Step-by-step

1. **Property suite** — 1 failed / 901 passed. ✅ as expected.
2. **New agreement check alone** — `15 passed in 6.48s`, rc=0. ✅
3. **Pack** — `--static` rc=1 with exactly 5 FAILs (A9/A12/A25/A26/A27) and `PASS A8`;
   `--self-test` rc=0, 110 RED legs, 0 VACUOUS; `--real` rc=0. ✅ Base comparison: base
   `--static` rc=1 with **5** FAILs and A8 PASS (full file byte-identical to merged);
   base `--self-test` 106 legs / 0 VACUOUS; base `--real` rc=0.
   **DEVIATION vs the commission brief:** the brief expected "base expects 6 FAILs incl. A8".
   That does **not** reproduce — base A8 PASSes. The handoff's table (5 FAILs, A8 PASS at
   base) is correct; the brief's expectation is wrong.
4. **Generator** — `PROMPT-BASELINE: OK — 253 versioned artifact(s) match .prompt-artifacts.sha256`, rc=0. ✅
5. **N3 anti-tautology contrast — REPRODUCED** (see below). ✅
6. **N3 seal leg can go RED** — ✅ (see below).
7. **N7 four new legs, own-branch attribution** — ✅ (see below).
8. **N1 sensitivity + positive control** — ✅ (see below).
9. **N3 comment** — contains **NO numeral** ✅; but one clause is **FALSE** ❌ (see below).
10. **Fences** — all pass. ✅

## Step 5 — anti-tautology contrast (independently reproduced)

Synthetic corpus: base worktree + 2 synthetic agent dirs (4 versioned artifacts each),
re-stamped by the ONE house generator ⇒ baseline 253 → 257 → **261** rows, seal table
still **35**.

| sub-row | measured |
|---|---|
| (a) OLD pack (`147628841^`, `EXPECTED_BASELINE_ROWS = 249`) | `FAIL A8 baseline rows=257 expected 249` — **RED** ✅ |
| (b) MERGED pack (runtime-derived path-set property) | `PASS A8` — **GREEN** ✅ |
| (c) seal-count leg | **GREEN** (35 == 35) ✅ |
| (d) literal DECOMPOSITION (28 agents + 7 daemon) shipped as a pack variant | `PASS A8` — **GREEN** ⇒ buys nothing over one number ✅ (counter-example confirmed) |
| (e) seal NOT roster-coupled | seal rows = 35 at 66 roster dirs (pristine base) AND 35 at 68 roster dirs / 261 baseline rows (grown) ⇒ **seal leg stays GREEN** ✅ |

Independent measurements backing (e): `SEALED_SHA_BASELINES` = 35 rows = 28 `agents/`
rows over 22 distinct dirs + 7 `daemon/` rows; roster = 66 dirs (base) / 68 (grown); the
generator universe covers only 24 of the 28 `agents/` rows (the 4 uncovered:
`agents/_prompt_system/innate-skills/chart/skill.md`, `agents/charter/meta.json`,
`agents/charter/skills-template/install-mermaid-cli.{md,lib.sh}`) and 0 of the 7 daemon rows.

## Step 6 — the seal leg CAN go RED (verbatim)

```
--- A8 verdict line ---
FAIL A8 seal map rows=34 expected 35          # DROP one seal row
FAIL A8 seal map rows=36 expected 35          # ADD a stray seal row
PASS A8 (Ari plane==1 + seal + baseline 20 sonic rows + derived path-set property)   # restored
```

## Step 7 — N7: four new legs, own-branch attribution (full messages, not the truncated console line)

```
===== A8-seal-drop-row (expected branch: seal-count) =====
    | FAIL A8 seal map rows=34 expected 35
===== A8-seal-add-stray (expected branch: seal-count) =====
    | FAIL A8 seal map rows=36 expected 35
===== A8-baseline-malformed (expected branch: malformed) =====
    | FAIL A8 baseline path set != derived versioned-artifact path set — MISSING from baseline (in tree, not stamped): ∅; EXTRA in baseline (stamped, not in tree): ∅; MALFORMED baseline lines: ['this is not a valid baseline line']; MISORDERED paths: ∅
  value[missing]=∅  value[extra]=∅  value[malformed]=['this is not a valid baseline line'] FIRED  value[misordered]=∅
  branches fired: ['malformed']  -> OWN-BRANCH ISOLATION PROVEN
===== A8-baseline-misordered (expected branch: misordered) =====
    | FAIL A8 baseline path set != derived versioned-artifact path set — MISSING …: ∅; EXTRA …: ∅; MALFORMED baseline lines: ∅; MISORDERED paths: ['agents/sonic-tester/workflow.md', 'agents/_grown-0/rule.md', … 46 paths …]
  value[missing]=∅  value[extra]=∅  value[malformed]=∅  value[misordered]=[46 paths] FIRED
  branches fired: ['misordered']  -> OWN-BRANCH ISOLATION PROVEN
```

`--self-test` reports **110 RED legs, 0 VACUOUS**.

## Step 8 — N1 sensitivity + positive control (verbatim)

```
STEP 8.0  CONTROL (scratch copy as-shipped)            : 15 passed      rc=0
STEP 8.1  SENSITIVITY — the FALSE rationale reintroduced into
          tests/unit/agents/test_futurer_agent.py      : 2 failed, 13 passed  rc=1
  E   AssertionError: every helper-registration site must POINT at the canonical block …
  E     - tests/unit/agents/test_futurer_agent.py:493 _baseline_prop -> pointer-missing, false-claim-attributeerror, false-claim-future-annotations
  E   AssertionError: these sites contradict the helper:
  E     - tests/unit/agents/test_futurer_agent.py:493 _baseline_prop claims 'AttributeError' about the helper (FALSE: the helper declares no `from __future__ import annotations`, and MEASURED 2026-12-29 it loads fine without the registration)
  E     - tests/unit/agents/test_futurer_agent.py:493 _baseline_prop claims 'from __future__' about the helper (FALSE: …)
STEP 8.2  POSITIVE CONTROL A — correct pointer restored  : 15 passed      rc=0
STEP 8.3  POSITIVE CONTROL B — a NEW correctly-pointing consumer added : 15 passed  rc=0
```

## Step 9 — the N3 comment

The replacement comment block (directly above the seal-count leg) carries **NO numeral**
(`re.findall(r"[0-9]+", block) == []`). The only `35` in the pack file are the static pin
itself (`EXPECTED_SEAL_ROWS = 35`, line 663, **in code**) and the PRE-EXISTING fixture
comment at line 2062 (`# Seal: 35 rows, …`) — unchanged from base (base line 2048) and
still true (the good fixture's seal has 35 rows).

**BUT one clause is FALSE** — see below.

## THE FINDING (why the verdict is NEEDS-REVISION, not PASS)

The new comment states:

> `no second enumeration of the set exists in the tree, so a literal decomposition would be strictly worse.`

**Measured FALSE.** `tests/unit/test_anomaly_report_duty_prompts.py` carries a COMPLETE
second enumeration of the 35-row seal set as a three-way partition:

```
SEAL_REPINNED_BASE_VALUES  (24 rows)
SEAL_UNTOUCHED_BASE_VALUES (10 rows)
{"agents/charter/meta.json"}   (the C9 row — the grant pack owns it)
------------------------------------------------------------------------
union == set(SEALED_SHA_BASELINES)   # 35 == 35   — asserted by that file's OWN test
                                         test_the_re_pinned_and_untouched_sets_partition_the_map
                                         (tests/unit/test_anomaly_report_duty_prompts.py:675)
```

Consequences, measured:

```
DERIVED count (from the duty partition, NEVER reading the seal table) = 35
shipped literal EXPECTED_SEAL_ROWS                                  = 35   (equal)
mutant drop: seal rows now 34; derived count still 35 -> the derived-count leg goes RED
mutant add : seal rows now 36; derived count still 35 -> the derived-count leg goes RED
restored   : seal rows 35;    derived count 35       -> GREEN
```

So the count **is** re-derivable **non-tautologically** (the derivation never reads
`SEALED_SHA_BASELINES`; it is not "the table's length compared with itself"), and the
derived form has **equal** sensitivity to the shipped literal. The lane's N3 refusal
rested on the claim that "any other derivation is a literal list of the 35 paths (or a
literal 28 + 7 decomposition)" — a search that covered `daemon/`, `scripts/`, the docs
and the planning tree but **not `tests/`**, where the pre-existing partition lives.

**Scope of the defect:** the SHIPPED BEHAVIOUR is correct and sensitive (the literal 35
goes RED on both mutants, step 6). The defect is in the justification prose of a lane
whose stated thesis is that a comment must be TRUE — and it makes the shipped literal
look more necessary than it is. Minimum fix: correct that clause (or re-derive the count
from the duty partition, which the lane's own "no second enumeration" premise would have
permitted). **No production code, no test logic, no schema is affected.**

## Other deviations found (reported, not worked around)

- **Commission brief's base expectation is wrong:** "base expects 6 FAILs incl. A8" does
  not reproduce — base `--static` = 5 FAILs (A9/A12/A25/A26/A27) with **A8 PASS**, and the
  whole `--static` output file is byte-identical base vs merged. The handoff's table is right.
- **Handoff verify-step 5 undercounts:** it says `git grep … # 8 pointer occurrences + 1
  block line`; measured on the merged tip it is **9 + 1**, because the auditor's own
  `POINTER_TEXT` constant (`tests/unit/test_baseline_prop_registration_agreement.py:123`)
  embeds the pointer text verbatim. The CONSUMER count in the same handoff (7 sites / 7
  files / 8 pointer occurrences) is correct. The "stated exactly once" rule is unaffected —
  the standalone-block census still yields exactly one file
  (`tests/unit/_prompt_artifact_baseline_prop.py:47`). Anomaly `b77aefc7-afed-480c-a5cf-841e1d5a651b` (minor).

## Fences (step 10)

| fence | result |
|---|---|
| `git diff 511a6e770..351188088 -- agents/` | **EMPTY** ✅ |
| `git diff --name-only 511a6e770..351188088 -- CHANGELOG.md releases/ .env` | **EMPTY** ✅ |
| `git diff --name-only 511a6e770..351188088 -- .agents/tester/` | **EMPTY** (no registry churn) ✅ |
| shipped corpus / baseline | 66 agent dirs and 253 baseline rows at BOTH base and merged ✅ |
| scratch worktrees | all removed; `git worktree list` shows NO `bpp` worktree ✅ |
| canonical checkout working tree | untouched — no `bpp` scratch path present, 232 dirty paths unchanged in kind, no push/tag/stage/commit ✅ |
| pack registration | `sonic_agent_defs_unit_test` already registered in `.agents/tester/PACKS.md`; the lane shipped no NEW pack, so no new registry row is required (gate-verifiable = registered ✅) |

## Refused / not done

- **No write to the canonical checkout.** The commission fenced it ("Do not touch the
  canonical checkout's working tree"), so this RESULTS file was NOT published into
  `/home/nea/ensemble-src/.agents/tester/RESULTS/`, and no `PACKS.md` row was appended
  there either (the pack is already registered; the lane changed no registration
  contract). Publish with:
  `cp /tmp/sonic-baseline-pin-followup-results.md /home/nea/ensemble-src/.agents/tester/RESULTS/`
- **The wrapper's Layer B was never reached** at base or merged: `sonic_agent_defs_unit_test.sh`
  exits at Layer A on the 5 pre-existing reds (identically at both tips). The `--real` layer
  and the ari terminology pins were exercised directly instead
  (`/home/nea/ensemble-src/.venv/bin/python test/packs/sonic_agent_defs_checks.py --real` → rc=0).
- **No full-repo suite** — the lane is test/comment-only and the brief scoped the selection.
- **The lane's own "untested" items were NOT exercised**: the daemon boot WARN path
  (`log_baseline_drift_at_boot`) and the runtime `check_write` membership gate (no daemon
  code changed); other packs that read the baseline; the agreement check's scan of
  `.git/`, `.agents/` and `.pytest-scratch/` (skipped by design).
