# HANDOFF — baseline-pin-properties

Slug: `baseline-pin-properties` · Base: `origin/latest` @ `5a7290eddbec49977694db3ee5198e5f166f055a`
Integration branch: `feature/baseline-pin-properties` · Integration tip: `017622f4f` (merge of all five modules)

**SURFACE FOR EVERY NUMBER IN THIS DOCUMENT:** `origin/latest` @ `5a7290edd`, measured in the
worktree `/home/nea/ensemble-src-wt-baseline-pin-properties` (off `origin/latest`).
The canonical checkout `/home/nea/ensemble-src` (branch `maint/reattach-20261222T064816Z`, dirty,
carrying a stale 221-row `agents/.prompt-artifacts.sha256`) was NEVER read for a number — house rule
`source-01-never-read-the-checkout`. Truth at base: **253 baseline rows**; `agents/ari/tools_note.md`
at baseline row **60**; the baseline's file order == the runtime-derived sorted order.

## Files touched across modules

Union (8 files, +1309 / -127 vs base). Per-module grouping preserved; the module file sets are
DISJOINT (no file is claimed by two modules).

- **bpp-helper** (`9d68d573c`) — `tests/unit/_prompt_artifact_baseline_prop.py` **(NEW, 335 lines)**
- **bpp-pack-a8** (`147628841`) — `test/packs/sonic_agent_defs_checks.py`
- **bpp-count-pins** (`c4d9d4a6e`) — `tests/unit/agents/test_ba_agent.py`,
  `tests/unit/agents/test_futurer_agent.py`, `tests/unit/test_anomaly_report_duty_prompts.py`
- **bpp-positional-pins** (`ded19f0e8`) — `tests/unit/test_ari_tools_note_budget.py`,
  `tests/unit/test_stage_tree_lifecycle_docs.py`
- **bpp-aegis-matrix** (`740770a84`) — `tests/unit/agents/test_aegis_security_family.py`

`git diff 5a7290ed..HEAD -- agents/` is **EMPTY**. The shipped baseline and the corpus were not
re-stamped, edited, or otherwise touched. No version bump, no tag, no stage, no promote, no daemon
restart, no `.env` write, no `releases/**` write; the v0.33.3 CHANGELOG entry was not touched.

## What changed

Six hand-written baseline row/position pins were replaced by **runtime-derived properties**. The
single source is `scripts/protection/generate_prompt_artifact_baseline.py`'s own source,
`daemon/tools/prompt_artifacts.py`, loaded BY FILE PATH (`importlib.util.spec_from_file_location`,
**registered in `sys.modules` BEFORE `exec_module`** — load-bearing: `daemon/tools/prompt_artifacts.py` declares
`@dataclass` classes under `from __future__ import annotations`, and without the registration
`exec_module` raises `AttributeError`).

**New shared helper** `tests/unit/_prompt_artifact_baseline_prop.py` (stdlib only: `importlib.util`,
`sys`, `collections.abc`, `dataclasses`, `pathlib`, `types` — no daemon package import, no
langchain, no DB, no network):
`derived_versioned_paths()` (the SORTED runtime-derived `agents/<dir>/<artifact>` set — never a
hand-written list, never reads the baseline), `baseline_entries_from_text()` / `baseline_entries()`,
`compare_baseline_paths(baseline_entries, computed_paths)` -> `BaselineDiff(missing, extra,
malformed, misordered)`, `compare_baseline_text()`, `MutationCase`, and the committed `MUTATION_CASES`.

- **Count pins (1, 4, 5, 6) -> SET property.** `EXPECTED_BASELINE_ROWS = 249` (pack) and
  `BASELINE_EXPECTED_ENTRIES = 253` (ba_agent, futurer_agent, anomaly_report_duty_prompts) are
  **deleted entirely** — no replacement number exists anywhere in the tree (verified by grep). The
  assertion is now: the baseline's parsed PATHS == the derived versioned-artifact PATHS, **both
  directions**, with **both diffs named** in the failure message (MISSING = in tree not stamped /
  EXTRA = stamped not in tree). Membership only — digests stay pinned by the 20 sonic live-digest
  rows, the generator `--check`, and `sha256sum -c`.
- **Positional pins (2, 3) -> derived index.** `BASELINE_ROW = 44` is deleted from both files. The
  expected row is computed from the **runtime-derived** path set and the baseline is then checked at
  that index. This is deliberately NOT the tautological form (searching the baseline for the entry
  and asserting the baseline contains it there, which can never fail).
- **The pack's fixture no longer depends on a roster count.** The `--self-test` good fixture carries
  its **own** derived side; its filler count is derived from the fixture's own shape
  (`len(SONIC_BASELINE_PATHS)`), never a literal. `Fixture.derived_paths` was added to the
  `dataclasses.replace(...)` copy list in `run_self_test`, so every leg mutates its own copy.
- **The COMMITTED non-vacuity matrix.** The aegis leg's mutant evidence was throwaway (it lived only
  in a transcript); it is now committed. `MUTATION_CASES` holds 4 synthetic cases —
  `derived-row-dropped` -> missing, `artifact-removed` -> extra, `malformed-baseline-line` ->
  malformed, `baseline-rows-reordered` -> misordered — and a parametrized leg asserting the named
  field is NON-EMPTY lands in the aegis leg **and** in each new leg (ba_agent, futurer_agent,
  anomaly_report_duty_prompts, ari_tools_note_budget, stage_tree_lifecycle_docs). The aegis leg also
  gained a **coverage pin** (all four diff legs must be covered, so a dropped case cannot silently
  narrow the evidence) and a **same-source pin** (the helper derives the same paths as the file's own
  loader).

**Scope extension (as directed):** pins 5 (`test_futurer_agent.py`) and 6
(`test_anomaly_report_duty_prompts.py`) were added to the commission's census — same brittleness
class as pin 4, both live re-break bombs. Fixed.

**Census corrections carried out (measured, not assumed):** pins 2 and 3 live in `tests/unit/`, NOT
`tests/unit/agents/` (those two paths do not exist at base). The pack carries **105**
counter-mutation legs at base, not 55.

## What is UNTESTED

- The **full repo suite** was not run. The measured scope is `tests/unit/agents/` + the five pin
  files + `tests/test_prompt_artifact_baseline.py`.
- **Other packs that read the baseline** were not run (only `sonic_agent_defs_checks.py` was).
- The **daemon boot WARN** path (`log_baseline_drift_at_boot`) and the runtime
  `check_write` membership gate were not exercised; this lane changed tests only, no daemon code.
- The **pack's `--self-test` at a non-253 corpus** was not run (the anti-tautology control below
  covered the *property* at 257, not the pack's self-test layer at 257).
- The **integration seam between the helper and a DIFFERENT helper implementation** is untested:
  only the canonical helper exists, so the "helper API drift" risk below is closed by inspection
  rather than by execution.
- The **anti-tautology control** was run on a throwaway tree at the M1-M4 merge tip; it was not
  re-run after the M5 merge (M5 does not touch the count/position properties).
- Module-level untested items as reported: bpp-helper ran no pytest file of its own (its brief
  allowed only one file); bpp-count-pins did not run the full repo suite nor the other packs;
  bpp-aegis-matrix did not run the full repo suite.

## Known risks

- **Integration seam — the helper is a single point of failure for five files.** Every consumer
  loads `tests/unit/_prompt_artifact_baseline_prop.py` by file path. If it is ever renamed or moved,
  all five consumers break **loudly** (each raises a named "helper not found / not loadable" error,
  never a silent skip). This is by design, but it means the helper path is now load-bearing for a
  test suite it did not previously touch.
- **API deviation from the brief (recorded, not hidden).** The brief's contract said
  `BaselineDiff.misordered: bool`. Both sibling scratch implementations and the canonical helper
  built it as a **tuple of misordered paths** — and all three `bpp-count-pins` consumers read it
  with `list(diff.misordered)`, which raises `TypeError` on a bool. The tuple is strictly better (it
  names the offending paths). Resolved by measurement and by an explicit clarification to the
  helper's owner; the canonical helper declares `misordered: tuple[str, ...]`.
- **Element format of `misordered` is not uniform across implementations** (bare path vs
  `i:path` vs `baseline:X != derived:Y`). Only emptiness is asserted by any consumer, so no
  assertion depends on the element format — but a future consumer that prints the elements would
  see the canonical form (bare paths).
- **Pre-existing reds deliberately left red** (NOT caused by this lane, NOT fixed here, and NOT
  weakened): (a) `test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`
  — the `daemon/constants.py` seal row is stale (a seal re-pin ceremony, out of scope);
  (b) the pack's `--static` legs **A9** (agents/ fence base), **A12**, **A25**, **A26**, **A27**
  (missing `agents/sonic-leader/workflow.md` literals). The pack therefore still exits rc=1 on
  `--static` — by design, and byte-identical to base.
- **Ordering hazard:** every consumer module is broken standalone until `bpp-helper` lands
  (merge order 1). This was true during the lane and is true of any cherry-pick of a consumer
  module without the helper.
- **Provider fault during the lane:** the first `bpp-helper` coder died twice on an upstream
  `invalid_request_error` (the daemon classified it non-retryable) and was replaced. Anomaly
  `b799501f` (cluster `605a0b62`). Its worktree was clean at both failures — no partial work.
- **The `agents/.prompt-artifacts.sha256` seal is now covered by a property rather than a count**,
  so a roster add/retire no longer forces a hand edit of a test constant. The **re-stamp ceremony**
  obligation is unchanged: any edit to a covered prompt artifact must still re-stamp the baseline in
  the SAME commit.

## How to verify

On the merged tree (`feature/baseline-pin-properties`, tip `017622f4f`):

```bash
cd <worktree>
# 1. the property suite (expect: 1 failed, 886 passed — the ONE failure is the
#    pre-existing daemon/constants.py seal red, byte-identical to base)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/agents/ tests/unit/test_ari_tools_note_budget.py \
  tests/unit/test_stage_tree_lifecycle_docs.py \
  tests/unit/test_anomaly_report_duty_prompts.py tests/test_prompt_artifact_baseline.py \
  -q --tb=line -p no:cacheprovider

# 2. the pack: --static must show "PASS A8" and EXACTLY 5 FAILs (A9/A12/A25/A26/A27);
#    --self-test must be rc=0 with 106 RED legs and 0 VACUOUS
python3 test/packs/sonic_agent_defs_checks.py --static ; echo rc=$?
python3 test/packs/sonic_agent_defs_checks.py --self-test ; echo rc=$?
/home/nea/ensemble-src/.venv/bin/python test/packs/sonic_agent_defs_checks.py --real ; echo rc=$?

# 3. the shipped baseline is untouched and self-consistent
git diff 5a7290ed..HEAD -- agents/            # MUST be EMPTY
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .

# 4. NO hand-written baseline count survives anywhere
grep -rn 'EXPECTED_BASELINE_ROWS\|BASELINE_EXPECTED_ENTRIES\|BASELINE_ROW = ' \
  --include='*.py' --include='*.sh' . | grep -v '\.git/' ;   # MUST be empty
```

**Anti-tautology positive control (the proof the new assertions are not re-derivations).** On a
throwaway tree grown to **257 rows** (one synthetic agent dir sorting before `ari`, re-stamped by
the ONE house generator, so `agents/ari/tools_note.md` moved row 60 -> 64):

| on the SAME 257-row corpus | result |
|---|---|
| NEW pack A8 | `PASS A8 (… + derived path-set property)` — GREEN |
| OLD pack A8 (count pin 249) | `FAIL A8 baseline rows=257 expected 249` — RED |
| NEW five pin files | 195 passed (only the pre-existing seal red) — GREEN |
| OLD `test_ba_agent.py` (count pin 253) | `AssertionError: the baseline carries 257 rows, expected 253` — RED |
| OLD `test_ari_tools_note_budget.py` (positional pin 44) | `AssertionError: the agents/ari/tools_note.md row moved off row 44` — RED |

The new assertions encode no number, so they survive a roster move that breaks every old pin.

**Suite counts (identical file selection: `tests/unit/agents/` + the five pin files +
`tests/test_prompt_artifact_baseline.py`):**

| | base `5a7290ed` | merged `017622f4f` |
|---|---|---|
| pytest | **3 failed, 857 passed** | **1 failed, 886 passed** |
| pack `--static` | 6 FAILs (A8 + A9 + A12 + A25 + A26 + A27), rc=1 | 5 FAILs (same five, byte-identical), rc=1, **A8 PASS** |
| pack `--self-test` | rc=0, 105 legs RED, 0 VACUOUS | rc=0, **106 legs RED, 0 VACUOUS** |
| pack `--real` | CHECKS: PASS | CHECKS: PASS |
| generator `--check` | OK, 253 artifacts | OK, 253 artifacts |

Per file: `test_ba_agent.py` 53 -> 57 · `test_futurer_agent.py` 26 -> 30 ·
`test_anomaly_report_duty_prompts.py` 18+1F -> 22+1F (same pre-existing F) ·
`test_ari_tools_note_budget.py` 41+1F -> **46** (the F is FIXED) ·
`test_stage_tree_lifecycle_docs.py` 35+1F -> **40** (the F is FIXED) ·
`test_aegis_security_family.py` 556 -> 563. **Zero new reds.**

## Bash-raises used

**none.** Every command in this lane (mine and all five modules') ran within the default 600 s
budget — the longest were the two full-suite runs at 106 s and 103 s. No raise was requested from
sonic-leader and none was consumed. No background `proc` job was needed.

## Complexity self-assessment

**medium** — the verdict assessed BEFORE dispatch and unchanged by what the lane actually cost.

Rationale from the plan: five modules with **disjoint** file sets, each fitting one sonic-coder
one-shot turn; **tests only** (no production code, no schema, no migration, no release/stage/promote,
no daemon runtime); the only cross-module coupling is one shared helper file, which is a merge-order
dependency rather than a semantic one; the commission's brief plus the sibling aegis leg had already
settled the principle, so there was no design ambiguity to resolve at depth.

It did not reach `high`: no production behaviour changes, no data-model or interface surface, no
cross-service coordination, and no decision whose blast radius exceeded the test tree. The heaviest
module (the pack) was one file with a pre-existing counter-mutation leg and a known technique, and
its 105 pre-existing legs stayed green throughout. Nothing was escalated to sonic-leader and no
override was applied, so there is no original-verdict/override pair to record here.
