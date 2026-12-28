# HANDOFF — test-debt-followup-f2-repin-registry

FROZEN [sonic-handoff-v2] · task `test-debt-followup-f2-repin-registry` · project agents-ensemble (83da04de)
route sonic · THREE modules in FOUR merge-order slots (slot 3 = module m-f2's SECOND commit) · complexity: **medium**

- Integration branch (the lane worktree): `feature/test-debt-followup-f2-repin-registry`
- Worktree: `/home/nea/ensemble-src-wt-test-debt-followup`
- Base: `d2a657f5d1a30a6ef320a13ba7c56edb4da3237b` (= `origin/latest` at lane open)
- FINALIZE: `origin/latest` **ADVANCED during the lane** (`d2a657f5d` -> `a93e52b25`; the unrelated
  ari-room prompt-bullet lane). It was absorbed with `merge --no-ff` as `8f1d7bfed` — it touches NONE of
  this lane's four files and NONE of the pinned subject — and EVERY measurement in this handoff was
  RE-RUN on the absorbed tip (24 passed / 57 passed / PASS=33 FAIL=0 rc 0 / 140 passed 0 failed rc 0).
- REVIEW ROUND 1 (the commission's ONE fix round, 2026-12-28): the reviewer re-derived the line-count constants and
  the 13-label provenance from the git graph (NOT from this prose) and confirmed them, and the tester re-ran the
  discrimination proof in both directions on the tip (mutant A `PASS=26 FAIL=7` rc 1, mutant B `PASS=24 FAIL=9` rc 1) —
  the rest of the lane re-verified unchanged; the ONLY correction is the anti-tautology isolation claim below and in
  `.agents/tester/QUARANTINE.md` (the delete recipe measures 2F/22P, not 1F/23P).
- Lane tip as first pushed (after the FINALIZE absorb): `8f1d7bfede285a878dc7e47682812e69142ae061`
  (pushed; the remote then advanced it to `2feedff427`)
- **FIX ROUND 1** (the commission's ONE re-dispatch): the remote advanced AGAIN (`2feedff427` ->
  `cd0b676af`; the ari-room lane's PACKS.md row + its evidence) and was absorbed; this lane's work was
  already contained in it (`2feedff427` is an ancestor). This fix round changes **2 files, TEXT ONLY** —
  this handoff and `.agents/tester/QUARANTINE.md` (one table row, one line). It corrects ONE claim: the
  anti-tautology isolation claim (below).
- **BYTE-IDENTITY PROOF (why the pack measurement carries over):** the mutation pack
  (`503ebdc5b64c32bf`) and the retention-elements file (`77f190d82949ff8c`) are byte-identical to
  `2feedff427`, so `PASS=33 FAIL=0` STILL HOLDS on this tip; the six protected files and the payload
  pack are byte-identical to the ORIGINAL lane base `d2a657f5d`.
- Merged tip (this fix round's content, before this handoff commit):
  `69b51d6a3b9355b1acd61614b3e3423a6fb24575`
- Diff range: the LANE's work = `d2a657f5d..2feedff427` (4 files, +138 / -14); this FIX ROUND =
  `cd0b676af..69b51d6a3` (2 files, text only)

| slot | module branch | module commit(s) | merge | files |
|---|---|---|---|---|
| 1 | `feature/test-debt-followup-repin` @ `879e6c75e` | `879e6c75e` | `efb7d45ff` | `tests/unit/test_executor_family_retention_elements.py`, `.agents/tester/QUARANTINE.md` |
| 2 | `feature/test-debt-followup-f2` @ `bd0c68963` | `bd0c68963` | `ee9c2f6cc` | `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` |
| 3 | `feature/test-debt-followup-f2-reconcile` @ `01f30d5ba` | `01f30d5ba` | `5f31fde89` | same file as slot 2 — COMMENT-ONLY (m-f2's second commit, same owner) |
| 4 | `feature/test-debt-followup-registry` @ `c145c0184` | `c145c0184` | `2dacef6f8` | `.agents/tester/PACKS.md` |
| — | this handoff | the commit carrying this file | — | `.agents/shared/planning/sonic-team/test-debt-followup-f2-repin-registry/HANDOFF.md` |

Three items, three modules, two waves: ITEM 1 (m-f2) and ITEM 2 (m-repin) in wave 1 (parallel, disjoint files);
ITEM 3 (m-registry) in wave 2, after wave 1 was merged and MEASURED. Slot 3 is m-f2's SECOND commit — the
`PREEXISTING_REDS` comment reconciliation, which could only be written once ITEM 2's outcome was known.

## Files touched across modules

Module `m-repin` (slot 1):
- `tests/unit/test_executor_family_retention_elements.py` — `EXPECTED_LABEL_COUNTS` 75 → 88 entries (the 13
  previously-unlisted labels, each with a one-line justification) + the line-accounting re-derivation
- `.agents/tester/QUARANTINE.md` — the 2-red row MOVED out of `## Active` into `## Resolved (history)`,
  re-cast in that table's 5-column format

Module `m-f2` (slot 2):
- `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` — the F2 both-forms leg reworked:
  `CI=1` on one invocation, the hermetic fixture run, the real " - " ids pinned

Module `m-f2-reconcile` (slot 3, same owner):
- `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` — COMMENT-ONLY: the `PREEXISTING_REDS`
  header block reconciled to the resolved reality. Verified comment-only: the non-comment diff is EMPTY.

Module `m-registry` (slot 4):
- `.agents/tester/PACKS.md` — the `sonic_executor_family_census_mutation_sensitivity_test` row re-stamped to the
  final measured numbers, and its stale description sentence corrected

## What changed

**ITEM 1 — the F2 both-forms leg now DISCRIMINATES on this host.**

The measurement that drove it: pytest 9.0.2 puts the untrimmed ` - {msg}` suffix on a FAILED summary line ONLY
when `running_on_ci()` is true (`_pytest/compat.py:309` — `CI` or `BUILD_NUMBER` set non-empty); `--tb=no` is
IRRELEVANT to it. Measured on this host: `CI=1` → `FAILED <nodeid> - AssertionError: <msg>`; `CI` unset →
`FAILED <nodeid>`. Before this change BOTH F2 forms were byte-identical, so the leg compared a stream with
itself — vacuous.

1. `CI=1` is now set on EXACTLY ONE of the two F2 pytest invocations — the one WITHOUT `--tb=no`. Both forms stay
   in the comparison.
2. A **hermetic fixture run** was added: a small pytest file written INTO THE F2 SCRATCH COPY ONLY (never into
   the repo, never into the tree under test), whose parametrized node id CONTAINS ` - ` and which FAILS. It is run
   twice (form A = `--tb=no`, CI unset; form B = no `--tb=no`, `CI=1`) and asserts: form A's raw FAILED line
   carries NO suffix while form B's DOES (the NON-VACUITY proof — the two forms are genuinely different byte
   streams); the EXTRACTED id is IDENTICAL in both forms and EQUALS the full expected id (the discriminating
   assertion); the id SURVIVES the `PREEXISTING_REDS` subtraction. The expected id is DERIVED
   (`pytest --collect-only -q` in the scratch copy), never hardcoded.
3. The **9 real collected ids** that contain ` - ` are pinned: derived in the F2 scratch copy from
   `pytest --collect-only -q tests/unit/test_executor_family_retention_elements.py` (lines starting with the test
   path AND containing ` - `). For EACH id: the trimmed form (`FAILED <id>`) and the suffixed form
   (`FAILED <id> - AssertionError: msg`) both extract VERBATIM, and it survives the subtraction. The count is
   PRINTED (measured 9) and asserted NON-EMPTY, deliberately NOT hard-pinned — the property under test is
   SURVIVAL, and a count pin would false-red an unrelated future lane that adds a ` - `-bearing element.
4. `extract_failed_nodeids()` is UNCHANGED: the exception-shaped strip `s/ - [A-Za-z_][A-Za-z0-9_.]*:.*//` was
   neither widened nor narrowed.

**The discrimination proof, BOTH directions** (developer-measured on the merged tip `2dacef6f8`; independently
reproduced by m-registry at the same tip — both numbers agree exactly):

| run | result |
|---|---|
| correct extractor | `PASS=33 FAIL=0`, rc 0 |
| mutant A — suffix strip DELETED | `PASS=26 FAIL=7`, rc 1 → **RED** |
| mutant B — bare strip `s/ - .*//` | `PASS=24 FAIL=9`, rc 1 → **RED** |

The mutant failure lists are themselves the proof of the design: with the two retention-elements reds resolved
the REAL-run pair is now vacuous (no failures to render), and EVERY failing leg under both mutants is a
hermetic / real-dash-id / synth / id-preserving leg — i.e. the discrimination is carried by the NEW legs,
unconditionally. On the coder's own branch (base tree, the 2 reds still red) the same mutants measured
`PASS=23 FAIL=10`; the 3-leg delta is exactly the three real-run legs that were live there and are vacuous here.

**ITEM 2 — the owning re-derivation of the two retention-element pins (the FIX, not a quarantine).**

The DIRECTION was decided in the plan: RE-DERIVE. The reasoning: the house rule is that a strict-equality census
pin must be restamped in the same commit as any legitimate target change; all 13 unlisted labels are attributable
to two legitimate, already-landed, already-reviewed lanes; a permanently-red pin has no discriminating power
left; and the re-derived pin is provably NOT a tautology (the anti-tautology proofs below). The per-label review
was the QUALITY GATE on that direction, not a re-litigation of it — the coder was told to STOP and report if any
of the 13 was not justifiable. None was.

1. `EXPECTED_LABEL_COUNTS` 75 → 88. The 13 previously-unlisted labels, each with a ONE-LINE comment naming the
   lane/commit that added it and what it asserts:
   - **7 from `14b7d1cbe`** (2026-12-08, "wire the working-tree anti-drift census into stage.sh") — the
     working-tree census gate legs: `stage.sh runs the working-tree census gate on the staged tree` ·
     `the working-tree census gate is GREEN on the real tree` · `the green gate prints no offending path` ·
     `the gate REFUSES an ABSENT scripts/maintenance/ (non-vacuous)` ·
     `the non-vacuous refusal names the absent maintenance dir` ·
     `the gate REFUSES an undeclared scripts/maintenance/ file (rc != 0)` ·
     `the refusal NAMES the undeclared maintenance path`
   - **6 from `e12e25005`** (2026-12-28, "pin the member->exec-list direction as a NAMED lower bound") — the
     `the named exec-critical member <path> is exec-listed` legs for `scripts/stop-ensemble.sh`,
     `scripts/install-dir-guard.sh`, `scripts/maintenance/disk_sweep_fence.sh`,
     `scripts/maintenance/run_disk_inflight_detector.sh`, `scripts/maintenance/retire_stage_trees.sh`,
     `scripts/maintenance/create_stage_tree.sh`
   - Measured on the pack: 88 labels, 88 distinct, 0 duplicates, 0 lost (13 unlisted before this change).
2. The line accounting 968 → 1139, re-derived as a SIX-TERM sum, with every constant carrying a one-line comment
   naming its commit and which side of the `fd4acbaf1` merge it is:

   | constant | value | provenance |
   |---|---|---|
   | `BASE_LINES` | 590 | BASE `91438f753` |
   | `OURS_ADDED` | 114 | OURS side of the `fd4acbaf1` merge — `14d07f8e9` (590 → 704 lines) |
   | `THEIRS_ADDED` | 264 | THEIRS side of the same merge — `3c900fa8` (590 → 854 lines) |
   | `CENSUS_GATE_ADDED` | 58 | POST-merge lane `14b7d1cbe` (2026-12-08) — NEITHER side of `fd4acbaf1` |
   | `SATELLITES_CUTOVER_ADDED` | 40 | POST-merge lane `4d79dbb3a` (2026-12-20) — NEITHER side of `fd4acbaf1` |
   | `EXEC_LIST_BOUND_ADDED` | 73 | POST-merge lane `e12e25005` (2026-12-28) — NEITHER side of `fd4acbaf1` |
   | `COLLAPSED_BLANKS` | 0 | no lane removed a blank line |

   The 171 post-merge lines (58 + 40 + 73) belong to NEITHER side of the `fd4acbaf1` composition merge — they are
   three SEPARATE later lanes — hence three NAMED buckets and NOT 171 dumped into `OURS_ADDED` (which would
   misname their provenance and lose the merge's own two-sided attribution). The four pre-existing constants keep
   their exact meaning and their exact values. The failure message now shows the full six-term expression.
3. **ANTI-TAUTOLOGY PROOFS** (scratch copy via `RETENTION_TARGET`; the tree under test stays READ ONLY — the pack
   copy is byte-identical and `git diff` is empty). MEASURED — each variant with its command:
   - control (no mutation) → **24 passed**, rc 0.
   - (a-delete) the WHOLE assert line `assert_eq "every family path exists in the repo" "" "$_missing"` REMOVED
     (`sed -i '/assert_eq "every family path exists in the repo"/d' "$SC/pack.sh"`; 1139 → 1138 lines) →
     **2 failed, 22 passed** — BOTH pins red: the LABEL pin (a label was lost) AND the ACCOUNTING pin (the line
     count moved). Under a delete-a-line mutation the two pins are **NOT independent**, and this recipe is
     **not** a LABEL-only probe.
   - (a′-in-place) the label text BLANKED IN PLACE with the line retained
     (`sed -i 's/assert_eq "every family path exists in the repo"/assert_eq ""/' "$SC/pack.sh"` — the pin's
     `[^"]+` regex then no longer matches it; line count constant at 1139) → **1 failed, 23 passed** — the
     LABEL pin reds ALONE (accounting still green at 1139) — "assertion-label multiset drifted from the pinned
     inventory (ours + theirs - base + the post-merge lanes' labels)". **This is the LABEL-only isolation
     probe.**
   - (b-add) one line appended (`printf '\n' >> "$SC/pack.sh"`; 1139 → 1140) → **1 failed, 23 passed** — the
     ACCOUNTING pin reds ALONE (the label multiset is unchanged) — "line accounting: 1140 !=
     590+114+264+58+40+73-0".
   - (c-restore) → **24 passed**, rc 0.
   **CLAIM: each re-derived pin discriminates IN ISOLATION** — the LABEL pin reds alone under a
   line-count-preserving label alteration, the ACCOUNTING pin reds alone under an added line — so **neither
   pin is tautological**.
4. `.agents/tester/QUARANTINE.md`: the 2-red row MOVED out of `## Active` into `## Resolved (history)` and
   re-cast in that table's 5-column format (`| Test | Pack | Date Resolved | Fix | Confirming Runs |`), with the
   fix = this owning re-pin and the confirming runs = the measured 24/0 and 140/0 plus both anti-tautology
   proofs. A row for a red that is no longer red is a stale row.

**ITEM 3 — the registry row.**

`.agents/tester/PACKS.md`, the `sonic_executor_family_census_mutation_sensitivity_test` row, re-stamped from
`PASS=14 FAIL=0` @ `f4be64654…` to the FINAL measured `PASS=33 FAIL=0` (rc 0) @ `5f31fde89…`, with the per-leg
evidence for that tip, the extractor-mutant proof, and the supporting same-tip measurements (retention-elements
24 nodes / 0 failed; payload pack 140 passed / 0 failed). The stale description sentence — "The two PRE-EXISTING
reds in `tests/unit/test_executor_family_retention_elements.py` (RED AT BASE `17a8b410ad` too) are subtracted from
every mutant's signal" — is GONE (0 occurrences): the row now states that those nodes are GREEN after the owning
re-pin (`879e6c75e`, merged `efb7d45ff`), that the QUARANTINE row now lives under `## Resolved (history)`, and
that the retained subtraction list is a DELIBERATE NO-OP with its reasoning and its honest residual.

**FINALIZE — the remote advanced during the lane and was absorbed.** `origin/latest` moved
`d2a657f5d` -> `a93e52b25` (the unrelated ari-room prompt-bullet lane: `agents/ari/tools_note.md`,
`agents/.prompt-artifacts.sha256`, a new `tests/unit/agents/test_ari_room_tools_note_completeness.py`,
and its own handoff). It touches NONE of this lane's four files and NONE of the pinned subject
(`tests/test_executor_family_payload.sh` and `scripts/upgrade/executor_family.sh` are byte-identical
across the absorb), so the merge was CLEAN. Every measurement in this handoff was RE-RUN on the
absorbed tip `8f1d7bfed`: retention-elements **24 passed**, declaration units **57 passed**, mutation
pack **PASS=33 FAIL=0** (rc 0, `real " - " ids count=9`), payload pack **140 passed / 0 failed** (rc 0).

**BEFORE / AFTER (measured on this tree, quoted verbatim):**

| measure | base `d2a657f5d` | final `2dacef6f8` | delta |
|---|---|---|---|
| retention-elements unit file | `2 failed, 22 passed` | **`24 passed`** | 2F → 0F; the two reds are RESOLVED, not masked |
| payload pack (`tests/test_executor_family_payload.sh`) | `140 passed, 0 failed` rc 0 | `140 passed, 0 failed` rc 0 | unchanged — the pack was NOT touched (sha256 identical) |
| declaration unit files | `57 passed` | `57 passed` | unchanged |
| mutation pack (`…census_mutation_sensitivity_test.sh`) | `PASS=23 FAIL=0` | **`PASS=33 FAIL=0`** rc 0 | +10 = the hermetic-fixture legs and the real-dash-id pins |
| extractor mutant A (suffix strip deleted) | — | `PASS=26 FAIL=7` rc 1 | RED — the leg is not vacuous |
| extractor mutant B (bare strip) | — | `PASS=24 FAIL=9` rc 1 | RED — the leg is not vacuous |
| `EXPECTED_LABEL_COUNTS` | 75 entries | 88 entries | +13, each justified |
| line accounting | 968 (= 590+114+264-0) | 1139 (= 590+114+264+58+40+73-0) | six-term attribution |
| payload-pack line count | 1139 | 1139 | unchanged (the pin moved to the truth, not the pack) |

## What is UNTESTED

- **A pytest 8.x host is UNTESTED.** The suffix-bearing form is proven live only on pytest 9.0.2 /
  `running_on_ci()`; the 8.x output shape is not exercised here.
- **The hermetic fixture's expected id is DERIVED at runtime** from `pytest --collect-only`. A future pytest that
  changes the collect-output shape would make the derivation empty — the leg's non-empty assertion fires (a LOUD
  red), but that shape is UNTESTED on other versions.
- **The 9 real ids are derived dynamically and their COUNT is deliberately not pinned.** Only the SURVIVAL
  property is pinned. A future `ELEMENTS` change that adds a ` - `-bearing element is followed automatically; the
  count would change silently (it is printed).
- **The retained `PREEXISTING_REDS` list: a future re-red of those two nodes would be SUBTRACTED** and would NOT
  surface as a "new red" in the pack's own signal. UNTESTED by construction — there is no re-red to test. The
  opposite choice (emptying the list) is a reviewer decision; see Known risks.
- **The anti-tautology proofs cover ONE label deletion and ONE line addition** on a scratch copy. They do NOT
  cover a mutation of the pin file's own STRUCTURE (renaming an `assert_*` function, or changing the label regex)
  — the multiset is compared against a hardcoded inventory, so a change to the regex in the pin itself is not
  exercised.
- **The 13 new `EXPECTED_LABEL_COUNTS` entries are justified by their ORIGIN lanes**, not re-derived from first
  principles against the pack's semantics.
- **No whole-tree / regression sweep was run** — only the four touched surfaces and the two measured packs. The
  daemon, the stage, the promote, the prod DB, the network and the install dir were NOT exercised (both packs are
  hermetic by construction).
- **The PACKS.md row's per-leg breakdown** (census rc / new reds / pack failures) comes from a DIAGNOSTIC TWIN at
  the same tip — the identical pack with only the scratch-cleanup patched so the per-leg artefacts survive. This
  provenance is disclosed inside the row itself; the headline `PASS=33 FAIL=0` is the unmutated pack's own summary.
- **The QUARANTINE row's placement** at the end of the `## Resolved (history)` table and its 5-column re-cast
  follow the house format, but were not confirmed against an independent reviewer.
- **The module commits do not identify their coder in git**: m-repin / m-f2 / m-f2-reconcile carry the repo's
  configured identity (`giter <giter@ensemble.local>`, the same as the prior lane's commits); only m-registry's
  carries `sonic-coder`. THIS HANDOFF's module→commit table is the authoritative provenance.
- **The mutation pack was NOT re-run against a tree where the two retention-elements reds exist AND the F2
  changes are present** (that combination only existed on m-f2's branch, where it measured `PASS=33 FAIL=0` and
  the mutants measured `PASS=23 FAIL=10` / `PASS=24 FAIL=9`).

## Known risks

- **The retained `PREEXISTING_REDS` list is a reviewer decision, stated plainly.** KEEPING it: the F2 SYNTH leg's
  exact-subtraction discrimination (the near-miss `::test_line_accounting_reconciles_v2` MUST SURVIVE the
  subtraction) needs a populated list — it is only meaningful against a list that actually subtracts something —
  and the two nodes' verdicts are PROVABLY INVARIANT under this pack's mutants (M1/M2/M3 touch only
  `scripts/upgrade/executor_family.sh` and the `daemon/tools/upgrade_journal.py` mirror, never the
  retention-elements file nor its input). EMPTYING it would instead make the pack catch a future re-drift of
  exactly those two nodes. We kept it and documented the residual in the pack's own comment; a reviewer may
  prefer the opposite, and it is a one-line change either way.
- **The label-pin ASSERT MESSAGE TEXT changed** (from "assertion-label multiset drifted from ours+theirs-base" to
  "assertion-label multiset drifted from the pinned inventory (ours + theirs - base + the post-merge lanes'
  labels)"). Nothing machine-matches it (grep-verified), but the OLD string survives in dated historical prose —
  the prior lane's QUARANTINE row and handoff — which is deliberately NOT rewritten: a dated record of the
  message that was in force at that date is true.
- **The stored POK entry `executor-family-list-missing-upgrade-scripts` is STALE.** It claims
  `test_executor_family_payload.sh` has a known pre-existing RED leg (boot_smoke.sh / pointer-alias-repair.sh
  anti-drift). Measured on this tree: **140 passed / 0 failed, rc 0, 0 `FAIL:` lines** — the satellites cutover
  (`4d79dbb3a`, 2026-12-20) re-grounded that needle and the retention-elements file carries the matching
  `TRANSLATION (satellites-cutover 2026-12-20)` note. POK curation is NOT the developer's authority — this is
  flagged to sonic-leader for supersede.
- **The PACKS.md row records the tip it measured at** (`5f31fde89`), one merge behind the final tip — the house
  convention, since the row's own commit necessarily moves the tip.
- **The line-accounting pin is now a SIX-term sum.** A future lane that adds a post-merge lane must add a named
  bucket; the accounting REDS otherwise (the intended behaviour) and the failure message now names six terms.
- **Merge seams: FIVE `merge --no-ff` merges, all CLEAN, zero conflicts** (four module slots + the
  FINALIZE absorb of the advanced `origin/latest`) (disjoint files per module; slot 3's
  comment-only edit was made ON TOP of the merged tip by the same module owner, so it could not collide). The
  only cross-module dependencies were DATA (ITEM 3 needed wave 1's measured numbers; slot 3 needed ITEM 2's
  outcome) — both resolved by the two-wave split plus one same-owner second commit, never by guessing.
- **The canonical checkout `/home/nea/ensemble-src` was NEVER written to.** Its `PACKS.md` carries pre-existing
  uncommitted local edits — a separate, fenced thing. The lane's own copies were edited in the lane worktrees.
- **The lane worktrees are closed at the end of the commission** (Close Gate: G2 clean, G1 merged into
  `origin/latest`, G3 ours-and-unprotected, G4 unoccupied).

## How to verify

Run from the merged tree (`/home/nea/ensemble-src-wt-test-debt-followup` OR any checkout at `8f1d7bfed`):

    # 1. retention-elements suite — expect "24 passed" (was "2 failed, 22 passed" at base)
    PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider

    # 2. declaration pins — expect "57 passed"
    PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_declarations.py tests/unit/test_disk_executor_family_declaration.py \
        -q -p no:cacheprovider

    # 3. mutation pack — expect "PASS=33 FAIL=0" (rc 0) and 'F2: real " - " ids count=9'
    WT=$PWD PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python \
        timeout 900 bash test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh

    # 4. payload pack — expect "140 passed, 0 failed" / "ALL PASS" (rc 0)
    timeout 900 bash tests/test_executor_family_payload.sh

    # 5. the two reds are GONE and the quarantine row MOVED
    grep -c 'test_line_accounting_reconciles' .agents/tester/QUARANTINE.md      # expect 1 (in ## Resolved (history))
    awk '/^## Active/,/^## Resolved/' .agents/tester/QUARANTINE.md | grep -c 'test_line_accounting_reconciles'
    #   expect 0 — the row is no longer an ACTIVE quarantine

    # 6. the registry row is re-stamped
    grep -o 'PASS=33 FAIL=0' .agents/tester/PACKS.md | head -1                   # expect PASS=33 FAIL=0
    grep -c 'two PRE-EXISTING reds in' .agents/tester/PACKS.md                   # expect 0 (the stale claim is gone)

    # 7. the ITEM 1 discrimination proof, BOTH directions (scratch copies only; the tree stays READ ONLY)
    TIP=$(git rev-parse HEAD); SCRATCH="$(mktemp -d)"
    cp test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh "$SCRATCH/pack.sh"
    # 7a. mutant A — delete the suffix strip line
    python3 - "$SCRATCH/pack.sh" <<'PY'
    import sys
    p = sys.argv[1]; src = open(p).read().split("\n")
    out = [l for l in src if "sed 's/ - [A-Za-z_][A-Za-z0-9_.]*:.*//'" not in l]
    open(p, "w").write("\n".join(out))
    PY
    WT=$PWD PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python timeout 900 bash "$SCRATCH/pack.sh"
    #   expect rc 1 and "PASS=26 FAIL=7"
    # 7b. mutant B — the bare strip
    cp test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh "$SCRATCH/pack.sh"
    python3 - "$SCRATCH/pack.sh" <<'PY'
    import sys
    p = sys.argv[1]; s = open(p).read()
    s = s.replace("sed 's/ - [A-Za-z_][A-Za-z0-9_.]*:.*//'", "sed 's/ - .*//'")
    open(p, "w").write(s)
    PY
    WT=$PWD PYTHON_BIN=/home/nea/ensemble-src/.venv/bin/python timeout 900 bash "$SCRATCH/pack.sh"
    #   expect rc 1 and "PASS=24 FAIL=9"
    rm -rf "$SCRATCH"

    # 8. the ITEM 2 anti-tautology proofs (scratch copy via RETENTION_TARGET; the tree stays READ ONLY)
    #    every expectation below is the MEASURED outcome, not an expectation of one
    SC="$(mktemp -d)"; cp tests/test_executor_family_payload.sh "$SC/pack.sh"
    RETENTION_TARGET="$SC/pack.sh" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider --tb=no
    #   expect 24 passed (the control)

    # (a-delete) the WHOLE assert line removed -> the count moves 1139 -> 1138, so BOTH pins red
    sed -i '/assert_eq "every family path exists in the repo"/d' "$SC/pack.sh"
    RETENTION_TARGET="$SC/pack.sh" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider --tb=no
    #   expect 2 failed, 22 passed — BOTH pins red: a delete also moves the line count
    #   (under a delete-a-line mutation the two pins are NOT independent; this is NOT a LABEL-only probe)

    # (a'-in-place) the label text BLANKED IN PLACE, line retained (count constant at 1139)
    cp tests/test_executor_family_payload.sh "$SC/pack.sh"
    sed -i 's/assert_eq "every family path exists in the repo"/assert_eq ""/' "$SC/pack.sh"
    RETENTION_TARGET="$SC/pack.sh" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider --tb=no
    #   expect 1 failed, 23 passed — the LABEL pin reds ALONE (the LABEL-only isolation probe)

    # (b-add) one line appended -> only the count moves
    cp tests/test_executor_family_payload.sh "$SC/pack.sh"; printf '\n' >> "$SC/pack.sh"
    RETENTION_TARGET="$SC/pack.sh" PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider --tb=no
    #   expect 1 failed, 23 passed — the ACCOUNTING reds ALONE
    rm -rf "$SC"

## Bash-raises used

none — every command ran inside the 600 s default. The long pack runs (mutation pack x4, payload pack x2) were run
as background `proc` processes, never as blocking calls.

## Complexity self-assessment

**medium** — as assessed in the plan (the leader's estimate was ~60-90 min of coder time, inside the sonic band).
Three modules over four merge-order slots, two waves, test-only surfaces: two shell/python test files plus two
tester ledger files. ZERO runtime/source change — `scripts/upgrade/lib.sh`, `daemon/tools/upgrade_tools.py`,
`scripts/upgrade/executor_family.sh`, `daemon/tools/upgrade_journal.py` and the payload pack itself are all
byte-identical (sha256-verified) between base and tip. No daemon / stage / promote / tag / version / floor
surface. No DECISION GATE was hit: ITEM 1's trap was resolved by measurement before dispatch (the `CI=1` switch
and both mutants' semantics were measured in the plan, not discovered in the coder's turn), and ITEM 2's
attribution was derived from the git graph in the plan (the `fd4acbaf1` merge's two sides measured at 704 and
854 lines) rather than guessed. The two genuine couplings were DATA couplings (ITEM 3 needed wave 1's measured
numbers; slot 3 needed ITEM 2's outcome) and both were resolved by the wave split plus one same-owner second
commit — never by a guess. One module round-trip was NOT needed: no merge conflict occurred (all five merges
were clean) and no module had to be bounced.
