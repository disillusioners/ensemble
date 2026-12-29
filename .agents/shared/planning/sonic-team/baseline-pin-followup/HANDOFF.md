# HANDOFF — baseline-pin-followup

Slug: `baseline-pin-followup` · First-wave base: `origin/latest` @ `511a6e770` → tip `351188088`
· **Fix-wave base: `origin/latest` @ `b6236812`** (a disjoint disk-watchdog lane; it CONTAINS
`351188088` and its delta touches ZERO files in this lane's scope — verified).
Integration branch: `feature/bpp-n3-fix` · **Integration tip (all modules merged): `969e2b5fb`**.
This HANDOFF is committed as that commit's direct child — read the pushed tip with
`git log -1 origin/latest`.

**SURFACE FOR EVERY NUMBER IN THIS DOCUMENT:** `origin/latest` @ `b6236812` and the merged tree,
measured in the lane's worktrees off that commit. The canonical checkout `/home/nea/ensemble-src`
(branch `maint/reattach-20261222T064816Z`, dirty, stale baseline) was NEVER read for a number —
house rule `source-01-never-read-the-checkout` — and was never written to.

Prior commission read first (the authority on this work):
`.agents/shared/planning/sonic-team/baseline-pin-properties/HANDOFF.md`.

The sonic-tester's results artifact for the first wave is committed beside this file as
`sonic-tester-results.md` (it was stranded in `/tmp`; it is now durable).

## Files touched across modules

Two waves. Union (11 files across both waves). The module file sets are DISJOINT.

**First wave (N1 / N3 / N7), base `511a6e770`:**
- **bpp-canonical** (`23b3d0cd3`, merge `01b8a8fe6`) — `tests/unit/_prompt_artifact_baseline_prop.py`
- **bpp-consumers** (`6f3a19633`, merge `2cba198d0`) — `tests/unit/agents/test_aegis_security_family.py`,
  `tests/unit/agents/test_ba_agent.py`, `tests/unit/agents/test_futurer_agent.py`,
  `tests/unit/test_anomaly_report_duty_prompts.py`, `tests/unit/test_ari_tools_note_budget.py`,
  `tests/unit/test_stage_tree_lifecycle_docs.py`
- **bpp-pack** (`e640d366f`, merge `776fb9f41`) — `test/packs/sonic_agent_defs_checks.py`
- **bpp-agreement** (`24ac2e5ee`, merge `3a0ad3aaa`) — `tests/unit/test_baseline_prop_registration_agreement.py` **(NEW)**

**Fix wave (the one fix attempt), base `b6236812`:**
- **bpp-n3-seal-partition** (`86e6d76f1` → `a9056a15f` → `67a2c594a`, merge `969e2b5fb`) —
  `test/packs/sonic_agent_defs_checks.py`, `tests/unit/test_anomaly_report_duty_prompts.py`,
  `tests/test_chart_image_delivery_e2e.py`
- **bpp-n3-prior-handoff** (`12eb1bdfb`, merge `d6be4ec9e`) —
  `.agents/shared/planning/sonic-team/baseline-pin-properties/HANDOFF.md`

`git diff b6236812..HEAD -- agents/` is **EMPTY** (0 lines): the shipped corpus and the shipped
baseline were not re-stamped, edited, or touched in either wave. `git diff --name-only
b6236812..HEAD -- CHANGELOG.md releases/ .env` is **EMPTY**. No version bump, no tag, no stage,
no promote, no daemon restart; the v0.33.3 CHANGELOG entry was not touched.

## What changed

### N1 — the false `sys.modules` rationale: stated ONCE, and pointed at (unchanged by the fix wave)

**The measured truth** (the finder cannot query the knowledge base, so it rides here):

* `tests/unit/_prompt_artifact_baseline_prop.py` has **NO** `from __future__ import annotations`
  (imports at lines 47-52). Its `@dataclass(frozen=True)` classes `BaselineDiff` (line 154) and
  `MutationCase` (line 251) therefore have **runtime-evaluated** annotations — measured: a
  `tuple[str, ...]` field's `.type` is a `types.GenericAlias`, **not** a PEP-563 string.
* **Loading the helper WITHOUT the `sys.modules` registration SUCCEEDS** and every public
  function behaves identically ⇒ a consumer's registration for the HELPER is a **defensive /
  conventional mirror**, NOT a demonstrated requirement.
* The **load-bearing** registration is the one **inside** the helper, for
  `daemon/tools/prompt_artifacts.py`: that module DOES use `from __future__ import annotations`
  (line 93), its `BaselineCheckResult` field annotations ARE PEP-563 strings, and loading it
  without the registration raises `AttributeError: 'NoneType' object has no attribute '__dict__'`.

⇒ The six copies of that rationale were **false for the helper**. **Shape shipped:** one canonical
block (`REGISTRATION-RATIONALE-CANONICAL`) in the helper's module docstring; every
helper-registration **site** carries the identical **pointer** text
(`REGISTRATION-RATIONALE-POINTER: …`); the **TRUE** daemon-module claim
(`test_aegis_security_family.py::_prompt_artifacts_module()`) is **byte-for-byte identical**.
**Decision — silence is NOT agreement**: two consumers carried no claim; "no claim" is *unknown*,
not agreement, so both now carry the same pointer.

**Check:** new `tests/unit/test_baseline_prop_registration_agreement.py` — AST scanner + a pure
decision function + mutation proof against a temp copy. **15 passed** on the merged tree.

### N3 — the seal ROW COUNT is gone; the seal set is cross-checked against an INDEPENDENT partition

**This reverses the first wave's refusal, and the reversal was correct: the first wave's claim
"no second enumeration of the set exists in the tree" was FALSE.** The first wave searched
`daemon/`, `scripts/`, the docs and the planning tree — **not `tests/`**. The sonic-tester found
it, and the front door adjudicated. My own measurement now confirms it:

* `tests/unit/test_anomaly_report_duty_prompts.py` holds a **hand-written, independent** partition:
  `SEAL_REPINNED_BASE_VALUES` (base-value literals) ∪ `SEAL_UNTOUCHED_BASE_VALUES` (base-value
  literals). They are NOT derived from the seal table (which is read at runtime by AST).

**THE PARTITION HAD A HOLE — and that is the part the first wave got wrong too.** AST-parsed (not
grepped — a plain regex undercounts dict keys): the two dicts' union was **34** while the seal
table has **35**; the one sealed row in NEITHER set was `agents/charter/meta.json`. The duty
file's own docstring already said why: *"the C9 grant ceremony re-pins it … the grant pack owns
that row"* — i.e. the row was **missing from both sets**, not mis-described.

**THE PARTITION IS NOW COMPLETE.** `agents/charter/meta.json` was added to
`SEAL_REPINNED_BASE_VALUES` (not UNTOUCHED: its bytes MOVED, and `test_the_re_pinned_rows_moved`
requires `seal[rel] != base_value`, whereas in UNTOUCHED the rule is the opposite and it would
RED). **Its base value was resolved from git history, not by eye:**

| value | commit | meaning |
|---|---|---|
| `e1034e1d92e7bb30f2d39ab0a625a661287251cf5ca961cbeba3e1893dcfd492` | `91bb33ed` (2026-10-04) | the **C8-era BASE** — the value before the duty lane moved the file |
| `b71c45c4065420ef93729e440a2b8586ba030823d4cbe4b5c3015ec899bbbd49` | `e9d79d62` (2026-11-05) | the nest-report grant (POST-grant) |
| `f624efb93e9233a7eb821c1e4827f901ffa50e00d2bb1ed4ccd30b837cc9dd2b` | `16b4e70b` (2026-11-07) | the pok B4 sweep — **current**, and the seal table's value at `:1441` |

(I re-verified all three digests by hashing the blob at each commit. Note how easy this is to get
wrong: the value *tagged* "C9 grant" is the POST-grant one.)

**Measured after completion:** repinned **25** ∪ untouched **10** = **35** = `set(seal)` exactly;
the two sets are **disjoint**; **no seal row is outside the partition and no partition row is
outside the seal**. The partition invariant in the duty file now reads **TRUE**, and the partition
test lost its special case:
`set(SEAL_REPINNED_BASE_VALUES) | set(SEAL_UNTOUCHED_BASE_VALUES) == set(seal)`.

**THE PROPERTY** (pack, `test/packs/sonic_agent_defs_checks.py`): A8's seal leg compares the seal
table's parsed row **SET** against the partition's row **SET** — `missing = partition − seal`,
`extra = seal − partition` — and REDs **naming both sides**. The **expected side is built only
from the partition** (AST-extracted from the duty file's two dicts, the same technique as the
pack's existing `extract_seal_dict`); it **never reads the seal table**, so it is not vacuous.
Stdlib only — the pack still runs on a bare `python3` with no daemon package import.

**THE LITERALS ARE GONE — BOTH PLACES.** `EXPECTED_SEAL_ROWS = 35` (pack) is deleted, and the
second hand-pinned 35 — `test_the_seal_map_has_35_rows` (`assert len(seal) == 35`) in the duty
file — is deleted as **subsumed** by the set-equality partition test. No row-count literal for the
seal survives anywhere:
`git grep -n 'EXPECTED_SEAL_ROWS\|EXPECTED_BASELINE_ROWS\|BASELINE_EXPECTED_ENTRIES\|BASELINE_ROW = ' -- '*.py' '*.sh'`
prints **nothing** (use `git grep`, not `grep -rn .`: the agreement check writes temp tree copies
under `.pytest-scratch/`, which is gitignored but is on disk — see Known risks).

### N7 — the `--self-test` layer can go RED, and its expectation is now INDEPENDENT

**The first wave's claim was overstated and is corrected here (F1).** What the first wave fixed
was the **dead branch**: at base the only seal leg (`A8-seal-revert`) mutated the `ari/rule.md`
*pin value*, never the count — so the count branch had **no mutation leg at all**. The new
drop/stray legs made it reachable. But the first wave's self-test still sized its fixture's seal
**from the constant it checked**, so it **could not observe a stale literal**; that residual was
undisclosed. It is disclosed here.

**Now:** the constant is GONE, and the self-test builds **two separate constructions** over the
fixture's own shape — a synthetic **partition** (a set of paths) and a synthetic **seal table**
(a dict path→digest) — neither sized by a literal count (the count is derived from the fixture's
own shape, as the baseline filler already does), and the seal table is **not** a copy of the
partition object. A8 compares `set(fx.seal)` against `fx.partition`, so the self-test's
expectation comes from a **different derivation than the thing it checks**. This is the front
door's N7 bar, and it is now met.

**RED evidence, verbatim (own branch attribution measured by re-running each mutation and reading
the full failure message, not the truncated console line):**

| leg | branch that fired | measured value |
|---|---|---|
| `A8-seal-drop-row` | **missing** | `seal partition mismatch: missing=['agents/filler-0/rule.md'] extra=[]` |
| `A8-seal-add-stray` | **extra** | `seal partition mismatch: missing=[] extra=['agents/_stray/rule.md']` |
| `A8-seal-revert` | digest | `seal stale for agents/ari/rule.md: pinned fc0a7542…` |
| `A8-baseline-malformed` | **MALFORMED only** | `MALFORMED baseline lines: ['this is not a valid baseline line']` |
| `A8-baseline-misordered` | **MISORDERED only** | 46 misordered paths named |
| `A8-baseline-delete-row` | MISSING | `agents/_grown-0/rule.md` |
| `A8-baseline-derived-drop-row` | EXTRA | `agents/sonic-leader/soul.md` |

**A8 gained two assertions** (`diff.malformed`, `diff.misordered`) — the pack previously asserted
only `missing`/`extra`, so the malformed and order legs had nothing to fire. Commissioned by N7;
disclosed because it is the one strictness increase. The real tree is unaffected (253 rows, **0**
malformed lines, file order == sorted derived order) and A8 still PASSes `--static`.

### F1–F5 + the two EXTRAs (the reviewer's and the lead's findings), each with file:line

* **F1 (handoff vs tree)** — the first wave's handoff claimed the "seal sized from the literal"
  tautology was fixed; `pack:2064` was byte-identical to base. **Rewritten** in this document:
  what was fixed was the **dead branch**, and the residual (the self-test's expectation still
  derived from the constant it checks) was **undisclosed**. Both are stated plainly above.
* **F2 (tree)** — `pack:661-663` said "NO row-count literal lives in this file" while sitting
  directly above `EXPECTED_SEAL_ROWS = 35`. **Rewritten** at `pack:664-668` to *"Neither the
  baseline leg nor the seal leg carries a row-count literal: the baseline is a runtime-derived
  path-set property and the seal set is cross-checked against an independent partition."* An
  intermediate revision of that comment named `EXPECTED_BASELINE_ROWS`, a constant the prior
  commission had **deleted**; that false claim was caught by the prior lane's own census grep
  before the push and is gone (the census now prints nothing).
* **F3 (handoff)** — "How to verify" step 5's expected count corrected: `git grep -n
  'REGISTRATION-RATIONALE-CANONICAL' -- '*.py'` prints **10** lines = **9** pointer occurrences
  **+ 1** block line (the auditor's own `POINTER_TEXT` constant is the 9th occurrence). The
  standalone-block census (exactly one canonical file) is unaffected.
* **F4 (undisclosed limitation)** — **one line added to Known risks**: the new check's rule 3 is
  **token-based**, so a consumer that paraphrases the false rationale while avoiding
  `AttributeError` / `from __future__` stays GREEN (measured by the reviewer).
* **F5 (handoff wording)** — corrected: the re-pointed `a8_baseline_delete_row` did **not** leave
  that leg green. With A8 comparing the text, the old dict-pop still goes RED — on the **(d)
  content-pin** branch (`baseline missing sonic row: agents/sonic-leader/soul.md`). The re-point
  itself is CORRECT (the new leg is RED on MISSING, naming `agents/_grown-0/rule.md`).
* **EXTRA 1 — the prior commission's handoff.** The reviewer's note was that
  `baseline-pin-properties/HANDOFF.md:36` "still carries the false rationale in prose". **MEASURED:
  that claim is TRUE and its subject is `daemon/tools/prompt_artifacts.py`** (that module does use
  `from __future__ import annotations` at `:93` and does raise `AttributeError` unregistered), so
  the front door's own rule — *"DO NOT 'FIX' A TRUE STATEMENT"* — applies and the claim was
  **preserved**. What was done instead: the **subject is now named explicitly** (1 insertion, 1
  deletion — `that module` → `daemon/tools/prompt_artifacts.py`), so the sentence can no longer be
  misread as a claim about the shared helper. I verified there is **no byte-pin** on that file
  (the pack's `HANDOFF_FILES` tuple holds only the three agent workflow files; the other hits are
  error strings naming the *helper module*).
* **EXTRA 2 — the tester's artifact** was stranded in `/tmp` (the tester correctly refused to write
  into the fenced canonical checkout). It is committed beside this handoff as
  `sonic-tester-results.md`.
* **OPTIONAL (the lead's judgement call) — the subject file's stale prose.** `tests/
  test_chart_image_delivery_e2e.py` carried **four** (not two) provenance comments reading "The
  other 33 rows keep their values." — **false when written**: the table has had **35 rows since
  its first commit** (`beed48d3b`, 2026-10-04), and the file's own 2026-10-20 block already says
  "the other **34** keep their values". Fixed to "the other 34" — **comments only**: the diff
  touches exactly four comment lines and **zero non-comment lines**, and the AST-extracted
  `SEALED_SHA_BASELINES` dict is byte-identical before and after. **No pinned value was touched**
  and no byte-pin on that file exists (every reference AST-reads the dict).

## What is UNTESTED

- **The full repo suite was not run.** The measured scope is `tests/unit/agents/` + the five
  original pin files + `tests/unit/test_baseline_prop_registration_agreement.py` +
  `tests/test_prompt_artifact_baseline.py`.
- **Other packs that read the baseline** were not run (only `sonic_agent_defs_checks.py` was).
- **The daemon boot WARN path** (`log_baseline_drift_at_boot`) and the runtime `check_write`
  membership gate were not exercised — this lane changed tests and comments only.
- **The check's tree scan skips `.git/`, `.agents/` and `.pytest-scratch/`** — a copy hidden there
  would not be seen. (`.agents/` is where the prior commission's handoff lives, so that prose is
  outside the census by design.)
- **The anti-tautology controls were run on throwaway trees**, not on the shipped tree — by
  design (the shipped corpus and baseline are untouched).
- **Module-level untested items as reported:** `bpp-pack` did not run the full repo suite;
  `bpp-agreement` verified its merged-tree GREEN against a *simulated* pack fix in the first wave
  — **re-run against the real merged tree by this lane: 15 passed** (the seam the module flagged
  as untested is now covered).

## Known risks

- **The seal set is cross-checked, but the check is only as good as the partition's discipline.**
  The partition is hand-written base-value literals; a future seal-row addition must be added to
  the RIGHT dict (re-pinned vs untouched) **and** given the correct base value, or A8 REDs
  `missing`/`extra`. That is the intended friction — a silent shrink is now impossible — but it
  means a legitimate re-pin ceremony now touches the partition as well as the seal table.
- **The partition's base values are a human judgement.** `agents/charter/meta.json`'s base was
  resolved from git history here; a future row's base must be resolved the same way. Picking by
  eye is wrong (the value tagged "C9 grant" is the POST-grant one).
- **The seal count is NOT roster-coupled** — 35 rows while the roster grew 57→66 and the baseline
  grew 221→253. So a **roster-growth contrast cannot discriminate for this artefact**: the OLD
  literal was ALSO green on a grown roster. That is precisely why the old literal looked safe, and
  it is why the **drop/stry** mutants are the discriminating proof here (see the contrast table).
- **F4 — the new check's rule 3 is token-based.** A consumer that paraphrases the false rationale
  while avoiding the tokens `AttributeError` and `from __future__` stays GREEN (the reviewer
  measured that shape passing). The two shapes that actually spread are caught.
- **The agreement check's scanner rule is looser than first briefed**: it discovers a site as *a
  function that calls `spec_from_file_location` AND whose code references the helper path*
  (the path is the **second** argument; the first is the module name). A consumer that loads the
  helper through an indirection would not be discovered. The rule is documented in the file.
- **The canonical marker is matched as a STANDALONE-LINE block, not a substring** — because every
  consumer's pointer embeds the marker inline, the literal "exactly one file contains the marker
  string" rule is unsatisfiable as written. A copy reproducing the block *shape* elsewhere is
  caught; a copy that only pasted the marker string into prose would not.
- **The pack's self-test writes temp tree copies under `.pytest-scratch/`** (gitignored, ~32 MB
  per session). A plain `grep -rn … .` census will hit them; use `git grep` (tracked only).
- **Ordering hazard:** the new check is deliberately **LOUD-RED** (not skipped) when the canonical
  block is absent, so `bpp-agreement` alone is red in its own worktree — green only after the
  canonical module merges.
- **Pre-existing reds deliberately left red** (NOT caused by this lane, NOT fixed, NOT
  weakened): (a) `test_anomaly_report_duty_prompts.py::TestTheSealRePin::test_every_sealed_row_matches_the_real_bytes`
  — the `daemon/constants.py` seal row is stale (a seal re-pin ceremony, out of scope);
  (b) the pack's `--static` legs **A9**, **A12**, **A25**, **A26**, **A27**. The pack therefore
  still exits rc=1 on `--static` — by design, and byte-identical to base.

## How to verify

On the merged tree (`feature/bpp-n3-fix`):

```bash
cd <worktree>
# 1. the property suite (expect: 1 failed, 900 passed — the ONE failure is the
#    pre-existing daemon/constants.py seal red, byte-identical to base)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/agents/ tests/unit/test_ari_tools_note_budget.py \
  tests/unit/test_stage_tree_lifecycle_docs.py \
  tests/unit/test_anomaly_report_duty_prompts.py \
  tests/unit/test_baseline_prop_registration_agreement.py \
  tests/test_prompt_artifact_baseline.py \
  -q --tb=line -p no:cacheprovider

# 2. the agreement check alone (expect: 15 passed)
PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_baseline_prop_registration_agreement.py -q -p no:cacheprovider

# 3. the pack (expect: --static rc=1 with 23 PASS and EXACTLY 5 FAILs
#    (A9/A12/A25/A26/A27) and "PASS A8"; --self-test rc=0 with 110 RED legs, 0 VACUOUS)
python3 test/packs/sonic_agent_defs_checks.py --static ; echo rc=$?
python3 test/packs/sonic_agent_defs_checks.py --self-test ; echo rc=$?
/home/nea/ensemble-src/.venv/bin/python test/packs/sonic_agent_defs_checks.py --real ; echo rc=$?

# 4. the shipped corpus/baseline untouched, and the baseline self-consistent
git diff b6236812..HEAD -- agents/            # MUST be EMPTY
python3 scripts/protection/generate_prompt_artifact_baseline.py --check --tree .

# 5. NO row-count literal survives (use git grep — .pytest-scratch/ holds stale temp copies)
git grep -n 'EXPECTED_SEAL_ROWS\|EXPECTED_BASELINE_ROWS\|BASELINE_EXPECTED_ENTRIES\|BASELINE_ROW = ' -- '*.py' '*.sh'   # MUST be empty

# 6. the rationale is stated ONCE and pointed at (10 lines = 9 pointer occurrences + 1 block line)
git grep -n 'REGISTRATION-RATIONALE-CANONICAL' -- '*.py'

# 7. the partition is complete and independent (35 == 35, disjoint)
python3 - <<'EOF'
import ast
from pathlib import Path
def d(p,n):
    for x in ast.walk(ast.parse(Path(p).read_text())):
        if isinstance(x,ast.AnnAssign) and getattr(x.target,"id",None)==n: return ast.literal_eval(x.value)
seal=d("tests/test_chart_image_delivery_e2e.py","SEALED_SHA_BASELINES")
rep=d("tests/unit/test_anomaly_report_duty_prompts.py","SEAL_REPINNED_BASE_VALUES")
unt=d("tests/unit/test_anomaly_report_duty_prompts.py","SEAL_UNTOUCHED_BASE_VALUES")
part=set(rep)|set(unt)
print("union",len(part),"seal",len(seal),"equal",part==set(seal),"overlap",set(rep)&set(unt))
EOF
```

### The N3 CONTRAST — two proof classes, and what each one proves

**Reproduce on a throwaway tree (nothing in the shipped tree is touched):**

```bash
git worktree add --detach /tmp/wt-contrast <merged-tip> && cd /tmp/wt-contrast
# the OLD pack, for the RED row:  git show b6236812:test/packs/sonic_agent_defs_checks.py > test/packs/sonic_agent_defs_checks.py
# drop a seal row from the REAL table, then run --static with the old and the new pack
```

**(a) THE DISCRIMINATING PROOF — row mutations against the independent derivation:**

| on the same tree | OLD literal (base `b6236812`) | NEW property (merged) |
|---|---|---|
| drop `agents/wanderer/soul.md` from the seal table | `FAIL A8 seal map rows=34 expected 35` — RED, **names nothing** | `FAIL A8 seal partition mismatch: missing=['agents/wanderer/soul.md'] extra=[]` — RED, **names the path** |
| add a stray `agents/stray-probe/rule.md` row | `FAIL A8 seal map rows=36 expected 35` — RED, **names nothing** | `FAIL A8 seal partition mismatch: missing=[] extra=['agents/stray-probe/rule.md']` — RED, **names the path** |
| restored | GREEN | GREEN |

**What this proves:** the old literal also went red, but **by accident** — a count mismatch that
cannot say *which* row changed and whose expected value was a hand-maintained number. The new
property goes red **by derivation** from an independent enumeration and **names the offending
path**. This is the discriminating proof for this artefact.

**(b) THE NON-DISCRIMINATING PROOF — roster growth (reported honestly):**

| on a synthetically grown corpus (baseline 253 → 257/261, seal set unchanged) | OLD literal | NEW property |
|---|---|---|
| A8 verdict | **GREEN** | **GREEN** |

**What this proves:** *nothing about the seal count* — and that is the point. The seal set is **not
roster-coupled** (35 rows while the roster grew 57→66), so **neither** implementation goes red on a
roster move. The roster-growth contrast **cannot** discriminate here, and the first wave's
refusal leaned on exactly that non-discrimination. The seal count was always a hand-pin; it just
was not a *roster* hand-pin. The drop/stray mutants are the proof that replaces it. (A red that
goes green because its pin was refreshed is NOT a fix — and the NEW property's expected side is
never read off the table it checks, so it cannot be refreshed into agreement.)

**Suite counts (identical file selection; the new file does not exist at base):**

| | base `b6236812` | merged `969e2b5fb` |
|---|---|---|
| pytest | **1 failed, 901 passed** | **1 failed, 900 passed** (−1 = the deleted hand-pinned count test) |
| pack `--static` | rc=1, 23 PASS, 5 FAIL (A9/A12/A25/A26/A27), **A8 PASS** | rc=1, 23 PASS, 5 FAIL (**byte-identical**), **A8 PASS** |
| pack `--self-test` | rc=0, **110** legs RED, 0 VACUOUS | rc=0, **110** legs RED, 0 VACUOUS |
| pack `--real` | rc=0, CHECKS: PASS | rc=0, CHECKS: PASS |
| generator `--check` | OK, 253 artifacts | OK, 253 artifacts |

**Zero new reds.** The single failure is the pre-existing stale `daemon/constants.py` seal row
(byte-identical at base and merged).

## Bash-raises used

**none.** Every command in this lane (both waves, mine and all six modules') ran within the default
600 s budget. The longest were the full-suite runs (~100-116 s each) and the pack's `--self-test`.
One long-running child command (`grep -rn … /home/nea`, 15+ min, in the first wave) was **killed,
not raised**: it was a scope error in the child, not a legitimate long merge. No raise was
requested from sonic-leader and none was consumed. No background `proc` job was needed for a merge.

## Complexity self-assessment

**medium** — unchanged from the first wave's pre-dispatch verdict, and the fix wave is within the
same band.

Rationale from the plan: modules with **disjoint** file sets, each fitting one sonic-coder one-shot
turn; **tests and comments only** (no production code, no schema, no migration, no
release/stage/promote, no daemon runtime); the only cross-module coupling is one marker string and
one partition contract, both merge-order dependencies rather than semantic ones.

It did not reach `high`: no production behaviour change, no data-model or interface surface, no
cross-service coordination, and no decision whose blast radius exceeded the test tree. The
heaviest module was the pack (a dense file: a N1 comment, an N3 rewrite, a growable fixture, a
`Fixture` field, two new A8 assertions, four new mutation legs, and a new AST extraction); its
110 legs stayed green and its `--static`/`--real` results are byte-identical to base.

It was not `low`: the N3 item needed a real measurement (a first-wave refusal that was OVERRULED on
evidence, and a partition hole that only a second, AST-based measurement found), the N7 item needed
mutation evidence with branch attribution, and the new check needed a non-tautological proof. The
coders also found defects in MY briefs (the marker-as-substring rule, the `spec_from_file_location`
argument position, the comment-token vs comment-block claim text, and a comment I wrote naming a
constant that does not exist) — each corrected in the artefact and reported.

Nothing was escalated to sonic-leader and no override was applied, so there is no
original-verdict/override pair to record here. **One divergence from the front door's first N3
ruling was overruled by the lead and is now implemented as instructed** — the reasoning that led to
the refusal is preserved above so the reversal is auditable rather than silent.
