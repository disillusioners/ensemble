# HANDOFF — baseline-pin-followup

Slug: `baseline-pin-followup` · Base: `origin/latest` @ `511a6e770c2ae98b45fd6b70c05397918986c4f4`
Integration branch: `feature/baseline-pin-followup` · Integration tip: `3a0ad3aaaed5f169aa244f5e5c13ef3b896a8549`
(merge of all four modules; `origin/latest` re-verified unmoved immediately before the push)

**SURFACE FOR EVERY NUMBER IN THIS DOCUMENT:** `origin/latest` @ `511a6e770`, measured in the
worktrees off that commit. The canonical checkout `/home/nea/ensemble-src` (branch
`maint/reattach-20261222T064816Z`, dirty, stale baseline) was NEVER read for a number — house
rule `source-01-never-read-the-checkout`.

Prior commission read first (the authority on this work):
`.agents/shared/planning/sonic-team/baseline-pin-properties/HANDOFF.md`.

## Files touched across modules

Union (9 files, +1118 / -35 vs base). The four module file sets are DISJOINT — no file is
claimed by two modules.

- **bpp-canonical** (`23b3d0cd3`, merge `01b8a8fe6`) — `tests/unit/_prompt_artifact_baseline_prop.py`
- **bpp-consumers** (`6f3a19633`, merge `2cba198d0`) — `tests/unit/agents/test_aegis_security_family.py`,
  `tests/unit/agents/test_ba_agent.py`, `tests/unit/agents/test_futurer_agent.py`,
  `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/test_ari_tools_note_budget.py`,
  `tests/unit/test_stage_tree_lifecycle_docs.py`
- **bpp-pack** (`e640d366f`, merge `776fb9f41`) — `test/packs/sonic_agent_defs_checks.py`
- **bpp-agreement** (`24ac2e5ee`, merge `3a0ad3aaa`) — `tests/unit/test_baseline_prop_registration_agreement.py` **(NEW)**

`git diff 511a6e770..HEAD -- agents/` is **EMPTY** (0 lines): the shipped corpus and the shipped
baseline were not re-stamped, edited, or touched. `git diff --name-only 511a6e770..HEAD --
CHANGELOG.md releases/ .env` is **EMPTY**. No version bump, no tag, no stage, no promote, no
daemon restart; the v0.33.3 CHANGELOG entry was not touched.

## What changed

### N1 — the false `sys.modules` rationale is corrected, stated ONCE, and pointed at

**The measured truth** (verified at base, `511a6e770`; the finder cannot query the knowledge
base, so this rides here):

* `tests/unit/_prompt_artifact_baseline_prop.py` has **NO** `from __future__ import annotations`
  (its imports are lines 47-52). Its `@dataclass(frozen=True)` classes `BaselineDiff` (line 154)
  and `MutationCase` (line 251) therefore have **runtime-evaluated** annotations — measured: a
  `tuple[str, ...]` field's `.type` is a `types.GenericAlias`, **not** a PEP-563 string.
* **Loading the helper WITHOUT the `sys.modules` registration SUCCEEDS**, and every public
  function behaves identically. ⇒ the registration a consumer performs for the HELPER is a
  **defensive / conventional mirror**, NOT a demonstrated requirement.
* The **load-bearing** registration is the one **inside** the helper, for
  `daemon/tools/prompt_artifacts.py`: that module DOES use `from __future__ import annotations`
  (line 93), its `BaselineCheckResult` field annotations ARE PEP-563 strings, and loading it
  without the registration raises `AttributeError: 'NoneType' object has no attribute '__dict__'`.

⇒ The six copies of "it declares @dataclass classes under `from __future__ import annotations` …
without the registration `exec_module` raises AttributeError" were **false for the helper** and
**contradicted the helper's own docstring**.

**The shape shipped** (per the front-door ruling: one truth, pointers instead of copies):

* **ONE canonical statement** now lives in the helper's module docstring, in a delimited block
  whose first line is exactly `REGISTRATION-RATIONALE-CANONICAL` (measured: exactly ONE file in
  the tree carries that marker *as a standalone block line*).
* Every helper-registration **site** now carries the identical pointer text
  `REGISTRATION-RATIONALE-POINTER: the true reason for registering THIS helper in sys.modules is
  stated ONCE, in tests/unit/_prompt_artifact_baseline_prop.py (the
  REGISTRATION-RATIONALE-CANONICAL block in that file's module docstring). Do not restate it
  here: a copy is how the false version spread.`
* The **TRUE** daemon-module claim — `test_aegis_security_family.py::_prompt_artifacts_module()`
  (~2654-2669) — was left **byte-for-byte identical** (verified by diff, not by assertion).
* **Decision — silence is NOT agreement.** Two consumers (`test_ari_tools_note_budget.py`,
  `test_stage_tree_lifecycle_docs.py`) carried **no claim at all**. "No claim" is *unknown*, not
  agreement, so both now carry the same pointer as the rest. This makes the invariant total and
  checkable instead of leaving two holes in it.

### N3 — `EXPECTED_SEAL_ROWS`: the count IS the invariant (measured, not assumed)

**What generates the seal rows** (measured): nothing in the tree enumerates them.

* The seal table is `SEALED_SHA_BASELINES` in `tests/test_chart_image_delivery_e2e.py` — a
  hand-adjudicated **content-sha256 pin table**, read by the pack with `ast.literal_eval`
  (`extract_seal_dict`). It holds **35 rows**: **28 `agents/...` rows over 22 distinct agent
  dirs** + **7 `daemon/...` rows** (`sources/base.py`, `sources/registry.py`, `sources/dispatcher.py`,
  `sources/adapters/discord/adapter.py`, `sources/adapters/slack/adapter.py`,
  `sources/adapters/telegram.py`, `constants.py`).
* The prompt-artifact generator enumerates a **DIFFERENT** set: it covers only **24 of the 28**
  `agents/...` rows, and its artifact universe is `growth.md / rule.md / soul.md / tools_note.md /
  workflow.md` — it never enumerates `meta.json` or `skills-template/*` (4 of the seal's rows live
  outside it).
* **No daemon-side list** enumerates the 7 `daemon/...` rows (searched `daemon/`, `scripts/`, the
  docs and the planning tree).
* **The seal does not track the roster.** The repo has **66 agent dirs**; the seal covers **22**.
  The 44 unsealed include *every* agent added since the seal was authored (`sonic-*`,
  `adaptive-*`, `designer`, `sketcher`, `critic`, …). The seal has never grown with the roster.

⇒ **The seal row count is NOT a roster artifact**, so the house rule
`prompt-baseline-02-count-is-roster-artifact` (which is about the *baseline* count) does **not**
fire on it. **The count therefore STAYS**, for a reason that is now written down:

* Re-deriving it at runtime **from the table itself** is tautological — the pack already extracts
  the table at runtime, so comparing its length with its own length measures nothing.
* Any other derivation is a **literal list of the 35 paths** (or a literal `28 + 7`
  decomposition) — the same brittleness with more surface, and the decomposition's halves have no
  source of truth either. **MEASURED: a literal decomposition ALSO survives a grown roster** (see
  the contrast table), i.e. it buys nothing over the single number.

**What DID change** (the real defect, and the same disease as N1): the comment directly above the
leg — `# (b) seal consistency — compute, never hardcode.` — **contradicted the code under it**
(the code hardcodes). It is replaced by a true comment stating that the seal table is
hand-adjudicated and not roster-derived, that its row count is a tripwire against a silent
shrink/grow, that the count is deliberately not re-derived (that would measure nothing), and that
a literal decomposition would be strictly worse. **Per POK
`verify-static-pin-forbids-comment-literal`, the new prose carries NO numeral** — the only `35`
left in the pack's comments is the pre-existing fixture comment (line ~2062), which is still true.

### N7 — the `--self-test` layer can now go RED, at a grown corpus

**The tautology that was fixed** (measured): the good fixture sized the seal **from the literal**
(`for i in range(EXPECTED_SEAL_ROWS - 1)`), so the seal-count leg could never observe a stale
literal — it was **vacuous**.

**Shipped:**

* `build_good_fixture(extra_rows=0)` is now **growable**, and `run_self_test` builds the good
  fixture at `extra_rows=5` ⇒ the whole self-test now runs at a **grown corpus** (46 synthetic
  rows vs 41 before). The good fixture stays GREEN at that corpus, so the property is proven
  derivation-based, not literal-based.
* **Four new legs**, each RED on **its own branch** (branch attribution measured by re-running
  each mutation and reading the full failure message, NOT from the truncated console line):

  | leg | branch that fired | measured value |
  |---|---|---|
  | `A8-seal-drop-row` | seal-count leg | `seal map rows=34 expected 35` |
  | `A8-seal-add-stray` | seal-count leg | `seal map rows=36 expected 35` |
  | `A8-baseline-malformed` | **MALFORMED** | `MALFORMED baseline lines: ['this is not a valid baseline line']` (missing/extra empty) |
  | `A8-baseline-misordered` | **MISORDERED** | 46 misordered paths named (missing/extra/malformed empty) |
  | `A8-baseline-delete-row` (re-pointed) | MISSING | `agents/_grown-0/rule.md` |
  | `A8-baseline-derived-drop-row` | EXTRA | `agents/sonic-leader/soul.md` |

* **A8 gained two assertions** (`diff.malformed`, `diff.misordered`) — the pack previously asserted
  only `missing`/`extra`, so the malformed and order legs had nothing to fire. This is a
  **commissioned scope item of N7**, disclosed here because it is the one strictness increase in
  the lane: A8 now compares via the shared helper's `compare_baseline_text` and the `Fixture`
  carries the raw baseline `baseline_text` (set in `build_real_fixture`, carried in the
  `dataclasses.replace(...)` copy list). The real tree is unaffected (measured: 253 rows, **0**
  malformed lines, file order == sorted derived order) and A8 still PASSes `--static`.
* `a8_baseline_delete_row` had to be **re-pointed** at the text (`baseline_text`) — with A8 now
  comparing the text, the old dict-pop would have left that leg **green** and the mutation matrix
  would have silently narrowed. Caught before commit; the leg is RED and its branch is MISSING.

### The new check — `tests/unit/test_baseline_prop_registration_agreement.py` (NEW, 15 tests)

AST-driven scanner + a pure `evaluate_claim()` decision + mutation proof against a **temp copy**
of the tree (never the real tree, never a committed mutation). It pins: the canonical block
exists exactly once and lives in the helper's module docstring; every helper-registration site
carries the exact pointer; the two previously-silent consumers carry it; no site contradicts the
helper; and the decision ACCEPTS the real pointer while REJECTING the old false claim, a verbatim
canonical copy, a pointer carrying `AttributeError`, and a pointer carrying `from __future__`.
**Re-run against the MERGED tree: 15 passed.**

## What is UNTESTED

- **The full repo suite was not run.** The measured scope is `tests/unit/agents/` + the five
  original pin files + `tests/unit/test_baseline_prop_registration_agreement.py` +
  `tests/test_prompt_artifact_baseline.py`.
- **Other packs that read the baseline** were not run (only `sonic_agent_defs_checks.py` was).
- **The daemon boot WARN path** (`log_baseline_drift_at_boot`) and the runtime `check_write`
  membership gate were not exercised — this lane changed tests and comments only, no daemon code.
- **The pack's `--real` layer was run** (rc=0) but the daemon-side source resolver was not
  exercised beyond it.
- **The new check's tree scan skips `.git/`, `.agents/` and `.pytest-scratch/`** — a copy hidden
  there would not be seen. (Reported by the module; not fixed here.)
- **The check's rule 3 bans `AttributeError` / `from __future__` wherever they appear in a
  helper-mentioning claim block.** A *legitimate* mention of the DAEMON module's load-bearing
  `AttributeError` inside such a block would red. No such case exists in the tree today.
- **Module-level untested items as reported:** `bpp-pack` did not run the full repo suite;
  `bpp-agreement` verified its merged-tree GREEN against a *simulated* pack fix (bpp-pack had not
  committed yet) — **re-run against the real merged tree by this lane: 15 passed** (the
  integration seam the module flagged as untested is now covered).
- **The anti-tautology control was run on a throwaway tree**, not on the shipped tree — by
  design (the shipped corpus and baseline are untouched).

## Known risks

- **The count `EXPECTED_SEAL_ROWS = 35` intentionally survives.** It is a hand-adjudicated table
  size, not a roster artifact (measured, above) — but it IS a hand-written literal, and a
  legitimate future seal-row addition will red A8 until the constant is bumped in the same
  commit. **This is a deliberate, reasoned refusal to derive it**, not an oversight. The
  alternative was measured and rejected as tautological (re-derivation) or strictly worse
  (literal decomposition / literal path list).
- **The front door's premise for N3 did not hold.** The ruling assumed the seal's rows are
  derivable "from the roster's agent rows as the generator enumerates them + the daemon rows as
  the daemon's own list enumerates them". **Neither source exists for this artefact** (measured:
  the generator covers only 24 of the 28 agent rows and no daemon list exists). The ruling's own
  conditional ("roster-shaped ⇒ property ⇒ the literal goes") therefore does not fire, and the
  commission's escape clause ("if it is *not* a roster artifact … leave it alone and say so
  plainly") does. **This is the lane's one deliberate divergence from the ruling and it is
  reported rather than worked around.**
- **The agreement check is a new single point of failure for the tree scan** (it walks the repo).
  It is self-contained (stdlib + pytest, no `import daemon.*`), it is the only new test file, and
  its cost is ~3 s warm / ~12 s cold against the repo's 30 s per-test timeout (~2.5x margin).
- **The check's scanner rule is looser than my brief specified** (see "brief defects" below): it
  discovers a site as *a function that calls `spec_from_file_location` AND whose code references
  the helper path*, rather than "first argument ends with the helper path". A future consumer
  that loads the helper through an indirection would not be discovered. The rule is documented in
  the file's own docstring.
- **The canonical marker is matched as a STANDALONE-LINE block, not a substring** — because every
  consumer's pointer contains the marker inline, the literal "exactly one file contains the
  marker string" rule is unsatisfiable as written (anomaly filed by the module). A copy that
  reproduced the block *shape* elsewhere would be caught; a copy that only pasted the marker
  string into prose would not.
- **Ordering hazard:** every consumer module is broken standalone until `bpp-canonical` lands
  (merge order 1) — and the new check is deliberately **LOUD-RED** (not skipped) when the
  canonical block is absent. `bpp-agreement` alone is therefore red in its own worktree; it is
  green only after slots 1-3 merge. Any cherry-pick of `bpp-agreement` without them is red.
- **Provider / tool incident during the lane:** the `bpp-pack` coder spent 15+ minutes inside one
  `grep -rn … /home/nea` (the entire home directory, ~50 worktrees) instead of scoping to its own
  worktree. The runaway scan was killed and the child steered back into scope with the fact that
  the canonical block is absent from its branch **by design**. No source was affected; the module
  then landed complete. No anomaly was filed by the module for this.
- **Pre-existing reds deliberately left red** (NOT caused by this lane, NOT fixed, NOT weakened):
  (a) `test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`
  — the `daemon/constants.py` seal row is stale (a seal re-pin ceremony, out of scope);
  (b) the pack's `--static` legs **A9** (agents/ fence base), **A12**, **A25**, **A26**, **A27**
  (missing `agents/sonic-leader/workflow.md` literals). The pack therefore still exits rc=1 on
  `--static` — by design, and byte-identical to base.
- **Brief defects found by the coders (recorded, not hidden).** My briefs stated three things
  that were wrong; each was corrected by the owning module and documented in the artefact:
  (1) the "exactly one file contains `REGISTRATION-RATIONALE-CANONICAL`" rule is unsatisfiable
  because the pointer text embeds that string — the marker is a **standalone block line**;
  (2) the site-discovery rule said the *first* argument of `spec_from_file_location` is the path —
  it is the **second** (the first is the module name);
  (3) the claim text was specified per **comment token**, which makes a re-wrapped pointer block
  unsatisfiable — it is read as **comment blocks**.
  Also: my brief said "7 consumer files, 8 sites"; the accurate count is **7 sites (functions)
  across 7 files**, carrying **8 pointer occurrences** (the aegis file's leading comment block and
  its docstring are two occurrences of the same site). All 8 occurrences are covered.

## How to verify

On the merged tree (`feature/baseline-pin-followup`, tip `3a0ad3aaa`):

```bash
cd <worktree>
# 1. the property suite (expect: 1 failed, 901 passed — the ONE failure is the
#    pre-existing daemon/constants.py seal red, byte-identical to base)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/agents/ tests/unit/test_ari_tools_note_budget.py \
  tests/unit/test_stage_tree_lifecycle_docs.py \
  tests/unit/test_anomaly_report_duty_prompts.py \
  tests/unit/test_baseline_prop_registration_agreement.py \
  tests/test_prompt_artifact_baseline.py \
  -q --tb=line -p no:cacheprovider

# 2. the NEW agreement check on the merged tree (expect: 15 passed)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_baseline_prop_registration_agreement.py -q -p no:cacheprovider

# 3. the pack: --static must show "PASS A8" and EXACTLY 5 FAILs (A9/A12/A25/A26/A27);
#    --self-test must be rc=0 with 110 RED legs and 0 VACUOUS
python3 test/packs/sonic_agent_defs_checks.py --static ; echo rc=$?
python3 test/packs/sonic_agent_defs_checks.py --self-test ; echo rc=$?
/home/nea/ensemble-src/.venv/bin/python test/packs/sonic_agent_defs_checks.py --real ; echo rc=$?

# 4. the shipped baseline is untouched and self-consistent
git diff 511a6e770..HEAD -- agents/            # MUST be EMPTY
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .

# 5. the rationale is stated ONCE and pointed at (not copied)
git grep -n 'REGISTRATION-RATIONALE-CANONICAL' -- '*.py'   # 8 pointer occurrences + 1 block line
```

### The N3 ANTI-TAUTOLOGY CONTRAST TABLE (reproducible from the committed tree)

**Measured on ONE synthetic grown corpus**: a throwaway tree at the base, plus ONE synthetic
agent dir (4 versioned artifacts), re-stamped by the **one house generator** ⇒ the baseline grows
**253 → 257** rows while the **seal table stays at 35** (the seal is not roster-derived). Nothing
in the shipped tree is touched.

```bash
git worktree add --detach /tmp/wt-grown 511a6e770
cd /tmp/wt-grown
mkdir -p agents/aaa-synth-growth
for f in soul.md rule.md workflow.md tools_note.md; do printf '# synthetic\n' > "agents/aaa-synth-growth/$f"; done
python3 scripts/protection/generate_prompt_artifact_baseline.py --tree .   # -> 257 artifacts
# bring in the MERGED pack (this is the tree the table is measured against)
cp <merged-worktree>/test/packs/sonic_agent_defs_checks.py test/packs/sonic_agent_defs_checks.py
python3 test/packs/sonic_agent_defs_checks.py --static | grep -E '^(PASS|FAIL) A8'
# the OLD pack, for the RED row
git show 147628841^:test/packs/sonic_agent_defs_checks.py > test/packs/sonic_agent_defs_checks.py
python3 test/packs/sonic_agent_defs_checks.py --static | grep -E '^(PASS|FAIL) A8'
```

| on the SAME grown corpus (baseline **257** rows, seal table still **35**) | result |
|---|---|
| **OLD** pack A8 — hand-written baseline count literal `249` | `FAIL A8 baseline rows=257 expected 249` — **RED** |
| **MERGED** pack A8 — runtime-derived path-set property | `PASS A8` — **GREEN** |
| the seal-count leg (`EXPECTED_SEAL_ROWS`) | **GREEN** (35 == 35) — the count is **NOT roster-coupled** |
| a literal **decomposition** of the seal count (28 agents + 7 daemon) | **GREEN** too — it survives the grown roster exactly as the single number does, so it **buys nothing** over one number while adding a second literal with no source of truth |

⇒ The baseline count is roster-coupled (it goes red on a roster move) and was replaced by a
property by the prior commission. The **seal count is not roster-coupled** (it stays green on a
roster move) and is therefore a genuine invariant — and the decomposition counter-example is
*measured*, not asserted, which is why it is not shipped.

**Suite counts (identical file selection; the new file simply does not exist at base):**

| | base `511a6e770` | merged `3a0ad3aaa` |
|---|---|---|
| pytest | **1 failed, 886 passed** | **1 failed, 901 passed** (+15 = the new check file) |
| pack `--static` | rc=1, 23 PASS, 5 FAIL (A9/A12/A25/A26/A27), **A8 PASS** | rc=1, 23 PASS, 5 FAIL (**byte-identical**), **A8 PASS** |
| pack `--self-test` | rc=0, **106** legs RED, 0 VACUOUS | rc=0, **110** legs RED, 0 VACUOUS (+4 new legs) |
| pack `--real` | rc=0, CHECKS: PASS | rc=0, CHECKS: PASS |
| generator `--check` | OK, 253 artifacts | OK, 253 artifacts |

**Zero new reds.** The single failure is the pre-existing stale `daemon/constants.py` seal row.

## Bash-raises used

**none.** Every command in this lane (mine and all four modules') ran within the default 600 s
budget. The longest were the two full-suite runs (109 s each) and the pack's `--self-test`
(4 new legs + a 46-row grown corpus). The one long-running child command
(`grep -rn … /home/nea`, 15+ min) was **killed**, not raised: it was a scope error in the child,
not a legitimate long merge. No raise was requested from sonic-leader and none was consumed. No
background `proc` job was needed for a merge.

## Complexity self-assessment

**medium** — the verdict assessed BEFORE dispatch and unchanged by what the lane actually cost.

Rationale from the plan: four modules with **disjoint** file sets, each fitting one sonic-coder
one-shot turn; **tests and comments only** (no production code, no schema, no migration, no
release/stage/promote, no daemon runtime); the only cross-module coupling is one marker string,
which is a merge-order dependency rather than a semantic one.

It did not reach `high`: no production behaviour change, no data-model or interface surface, no
cross-service coordination, and no decision whose blast radius exceeded the test tree. The
heaviest module was the pack (one dense file: a N1 comment, a N3 comment, a growable fixture, a
`Fixture` field, two new A8 assertions and four new mutation legs); its 106 pre-existing legs
stayed green throughout and its `--static`/`--real` results are byte-identical to base.

It was not `low`: the N3 item needed a real measurement (and a reasoned refusal to derive), the N7
item needed mutation evidence at a grown corpus with branch attribution, and the new check needed
a non-tautological proof — plus the coders found three defects in my briefs that had to be
corrected in the artefacts and reported.

Nothing was escalated to sonic-leader and no override was applied, so there is no
original-verdict/override pair to record here. **One deliberate divergence from the front-door
ruling is recorded in `## Known risks` (N3) — it is a reasoned refusal to derive the seal count,
with the measurement that justifies it, not a silent workaround.**
