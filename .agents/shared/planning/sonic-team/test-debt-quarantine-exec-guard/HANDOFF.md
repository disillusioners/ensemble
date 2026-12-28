# HANDOFF — test-debt-quarantine-exec-guard

FROZEN [sonic-handoff-v2] · task `test-debt-quarantine-exec-guard` · project agents-ensemble (83da04de)
route sonic · THREE modules in three merge-order slots · complexity: **medium**

- Integration branch (the lane worktree): `feature/test-debt-quarantine-exec-guard`
- Worktree: `/home/nea/ensemble-src-wt-test-debt`
- Base: `59c2771af57ab5ff30dfcab9aa58131864bb9ebc` (= `origin/latest`, RE-VERIFIED unchanged after the merges)
- Merged tip (before this handoff commit): `0e473ca3f`
- Diff range: `59c2771af..0e473ca3f` (3 files, +131 / -3)

| slot | module branch | module commit(s) | merge | files |
|---|---|---|---|---|
| 1 | `feature/test-debt-f2-nodeid` @ `2a9169f64` | `82fa603a6`, `2a9169f64` | `c21961eec` | `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` |
| 2 | `feature/test-debt-execguard` @ `e12e25005` | `e12e25005` | `38ea84c1b` | `tests/test_executor_family_payload.sh` |
| 3 | `feature/test-debt-quarantine-row` @ `605216699` | `605216699` | `0e473ca3f` | `.agents/tester/QUARANTINE.md`, `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` (comment only) |
| — | this handoff | the commit carrying this file | — | `.agents/shared/planning/sonic-team/test-debt-quarantine-exec-guard/HANDOFF.md` |

Three debts, three debts closed: DEBT 1 (quarantine row), DEBT 1b (F2 subtraction robust to the
untrimmed reprcrash form), DEBT 2 (the member -> exec-list direction as a NAMED lower bound).

## Files touched across modules

Module `m-f2` (slot 1):
- `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` — new `extract_failed_nodeids()`
  helper + `run_legs()` rewired through it + F2 both-forms and synthetic self-check legs

Module `m-execguard` (slot 2):
- `tests/test_executor_family_payload.sh` — new §1a "the EXEC-LIST LOWER BOUND — a NAMED set, never a
  count": `_exec_listed_state()` + six per-member `assert_eq` legs

Module `m-quarantine` (slot 3):
- `.agents/tester/QUARANTINE.md` — ONE new row in the `## Active` table (line 169, appended after the
  last active row)
- `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` — the `PREEXISTING_REDS`
  comment sentence refreshed (the reds are now recorded in QUARANTINE.md); NO code change

## What changed

**DEBT 1b — F2 subtraction (mutation pack).** The pre-existing-red subtraction was
`grep '^FAILED' | sed 's/^FAILED[[:space:]]*//' | grep -v -x -F "$PREEXISTING_REDS"`. Under the
untrimmed reprcrash representation (`FAILED <nodeid> - AssertionError: <msg>`) the whole-line
`-x -F` match misses, both quarantined reds leak into `.res_newreds`, and the PC leg goes RED
(a LOUD false red — the old code could never OVER-subtract). The extraction is now a shared helper:

    extract_failed_nodeids() {
        sed -n 's/^FAILED[[:space:]]\{1,\}//p' \
            | sed 's/ - [A-Za-z_][A-Za-z0-9_.]*:.*//' \
            | sed 's/[[:space:]]*$//'
    }

Node id first, then exact whole-value fixed-string subtraction against `PREEXISTING_REDS`. The
suffix strip fires ONLY when what follows " - " is a reason-shaped token (`<Ident>: ...`), so a
parametrized id that CONTAINS " - " survives verbatim. Three new legs: both-forms (same pytest run
with and without `--tb=no`; extracted set and post-subtraction newreds must be byte-identical and
empty), synthetic suffix-form (the 2 quarantined ids with ` - AssertionError: msg` are subtracted;
the near-miss `...::test_line_accounting_reconciles_v2` is NOT), and id-preserving (a real collected
parametrized id containing " - ", trimmed AND untrimmed, comes out verbatim).

**DEBT 2 — the member -> exec-list direction (payload pack).** The exec-bit legs were
one-directional: exec-list is a subset of family, plus one retired-name absent check. Deleting
`scripts/maintenance/create_stage_tree.sh` from `executor_family_exec_paths()` left the pack GREEN
(134/0). §1a adds a NAMED LOWER BOUND: each named member that EXISTS in the tree must appear in
`executor_family_exec_paths()` by exact whole-line match (`grep -Fxq`), one `assert_eq` per member so
a FAIL names the member. Six members named, each with its invocation evidence in the comment block:
`scripts/stop-ensemble.sh`, `scripts/install-dir-guard.sh`,
`scripts/maintenance/disk_sweep_fence.sh`, `scripts/maintenance/run_disk_inflight_detector.sh`,
`scripts/maintenance/retire_stage_trees.sh`, `scripts/maintenance/create_stage_tree.sh`. LOWER BOUND
only — an upstream ADDITION to the exec list does not red. NO file mode is read anywhere (a
mode-derived leg FALSE-REDS at base: 17 members are 0755 and deliberately not exec-listed).

**DEBT 1 — the quarantine row.** `.agents/tester/QUARANTINE.md` gained ONE `## Active` row (7 columns,
2 362 chars, single line) for the 2 retention-elements reds, written against the FINAL tree: the two
node ids verbatim, what is red and why (the payload pack grew; the accounting constants at :184 and
`EXPECTED_LABEL_COUNTS` at :100-176 were never re-derived), the verbatim failing messages, the
base-proof triple (59c2771af / 17a8b410ad / final), the reproduce command, "REMAIN RED ON PURPOSE —
quarantine, not a fix", the post-change numbers, and the mutation pack's exact-node-id subtraction.

BEFORE / AFTER NUMBERS (measured on this tree, quoted verbatim):

| measure | base 59c2771af | final 0e473ca3f | delta / attribution |
|---|---|---|---|
| payload pack (`bash tests/test_executor_family_payload.sh`) | `134 passed, 0 failed` rc 0 | `140 passed, 0 failed` rc 0 | **+6** = the six named-lower-bound `assert_eq` legs (one per named member); 0 failures both sides |
| mutation pack (`bash test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh`) | `PASS=14 FAIL=0` rc 0 | `PASS=23 FAIL=0` rc 0 | **+9** = 4 both-forms + 2 synthetic suffix-form + 3 id-preserving assertions; FAIL=0, PC green, `.res_newreds` empty, `.res_packfail` 0 both sides |
| retention-elements unit node | `2 failed, 22 passed` — `test_assertion_names_have_no_duplicates_or_losses`, `test_line_accounting_reconciles` | `2 failed, 22 passed` — SAME 2 node ids | red set IDENTICAL (the invariant), pass count identical |
| payload pack line count | 1066 | 1139 | +73 (the new §1a); vs the 968 pin => delta 98 -> **171** |
| assertion-label multiset | 82 labels (7 unlisted, 0 losses) | 88 labels (13 unlisted, 0 losses) | +6 labels = the six new legs; 7 unlisted pre-date this lane |
| declaration unit nodes (declarations + disk declaration) | 57 passed | 57 passed | unchanged |

The 2 retention-elements reds remain RED on purpose — `tests/unit/test_executor_family_retention_elements.py`
is UNTOUCHED (not its constants, not `EXPECTED_LABEL_COUNTS`). The `line accounting: 1139 != 590+114+264-0`
and `assertion-label multiset drifted from ours+theirs-base` messages are the intended end state.

## What is UNTESTED

- **The untrimmed pytest reprcrash form is proven SYNTHETICALLY, not live.** On this host pytest is
  9.0.2 and emits NO reason suffix on the FAILED line even without `--tb=no` (measured), so the
  both-forms leg is already green at base and cannot discriminate. The suffix handling is pinned only
  by the synthetic leg (real suffix shapes fed through the same helper). A pytest 8.x host is UNTESTED.
- **Only ONE of the six named members was mutation-proven live.** `create_stage_tree.sh` was removed
  from the exec list in a scratch copy -> payload pack `139 passed, 1 failed`, the single FAIL naming
  the member. The other five members are covered by the same leg shape but were NOT individually
  mutated; a typo confined to one of the other five labels would still be caught only by the label
  multiset pin, not by a mutant.
- **The vacuous branch of the bound was not exercised.** A named member deleted from BOTH the tree
  and the exec list makes `_exec_listed_state()` return `listed` (existence-conditioned bound) — the
  leg passes vacuously then. No anti-rot leg was added (see Known risks).
- **`scripts/install-dir-guard.sh`'s exec bit is CONSERVATIVE.** Its only invocation site found in
  this tree is the Makefile's `bash <path>`; the pin freezes the house classification, not a runtime
  `X_OK` requirement (unlike `scripts/stop-ensemble.sh`, whose arm gate does test `os.access(X_OK)`).
- **Nothing live was exercised:** no stage, no promote, no install dir, no daemon, no network, no
  prod DB, no payload assembly. Both packs are hermetic by construction.
- **The tester leg still has to re-prove on the merged tip:** the two before/after counts, the
  quarantine-row presence, and the mutation red->green demo (the developer ran all of them here).

## Known risks

- **STALE NAMED MEMBER (vacuous pass).** If a named member is deleted from the tree AND dropped from
  the exec list in the same commit, the bound is satisfied vacuously and nothing reds. The house
  pattern for this is the census anti-rot leg ("every NON_SHIPPED sibling still exists on disk").
  NOT added here (out of the brief's scope) — a reviewer decision.
- **Heuristic reason strip.** `extract_failed_nodeids()` strips only when the tail after " - " is
  `<Ident>: ...`. A reason without a colon (not observed in pytest 9.0.2 output) would not be
  stripped and would then fail to match the quarantined ids — a LOUD false red, never a hidden one.
- **Label-multiset drift deepens by design.** 88 labels now vs 75 in `EXPECTED_LABEL_COUNTS` (13
  unlisted, 0 losses). The owning re-pin of the accounting constants + label multiset is a SEPARATE
  commission; it must re-derive both at its own tree, not from these numbers.
- **M3 now has a second signal.** Removing the exec-list entry reds the payload pack as well as the
  `EXEC_NEW` node. The mutation pack asserts nothing about the pack's state under M3, so PASS=23
  FAIL=0 is unchanged — a future M4 could assert the pack-side signal naming the member.
- **`.agents/tester/PACKS.md` row 7217 still records `PASS=14 FAIL=0`** for the mutation pack at an
  older tip (`f4be64654…`). The pack now reports PASS=23 on this tip. The row is a dated,
  revision-relative measurement and was deliberately NOT edited by this lane (both modules would
  have wanted the shared file); the tester should re-stamp it.
- **A member rename needs the labels updated in the same commit** (each label carries the member
  path verbatim).
- Merge seams: three `merge --no-ff` merges, all CLEAN, zero conflicts (disjoint files per module;
  slot 3's comment edit to the mutation pack was made AFTER slots 1-2 were merged, so it could not
  collide). The only cross-module dependency was DATA (the quarantine row reads the merged tree's
  numbers) — it was dispatched in a second wave with the measured numbers, not guessed.

## How to verify

Run from the merged tree (`/home/nea/ensemble-src-wt-test-debt` OR any checkout at `0e473ca3f`):

    # 1. payload pack — expect "140 passed, 0 failed" / "ALL PASS" (rc 0); base was 134/0
    timeout 900 bash tests/test_executor_family_payload.sh

    # 2. mutation pack — expect "PASS=23 FAIL=0" (rc 0); base was PASS=14 FAIL=0
    timeout 1500 bash test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh

    # 3. the 2 quarantined reds must STILL be red, same node ids — expect "2 failed, 22 passed"
    PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_retention_elements.py -q -p no:cacheprovider --tb=no
    #   tests/unit/test_executor_family_retention_elements.py::test_assertion_names_have_no_duplicates_or_losses
    #   tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles

    # 4. declaration pins — expect 57 passed
    PYTHONDONTWRITEBYTECODE=1 /home/nea/ensemble-src/.venv/bin/python -m pytest \
        tests/unit/test_executor_family_declarations.py tests/unit/test_disk_executor_family_declaration.py \
        -q -p no:cacheprovider --tb=no

    # 5. the quarantine row exists and is ONE 7-column row
    grep -c 'test_line_accounting_reconciles' .agents/tester/QUARANTINE.md    # expect 1

    # 6. DEBT 2 mutation demo (scratch copy only — the tree under test stays READ ONLY)
    TIP=$(git rev-parse HEAD); SCRATCH="$(mktemp -d)"
    git archive "$TIP" | tar -x -C "$SCRATCH"
    ln -sfn /home/nea/ensemble-src/.venv "$SCRATCH/.venv"
    python3 - "$SCRATCH/scripts/upgrade/executor_family.sh" <<'PY'
    import sys
    p = sys.argv[1]; n = "scripts/maintenance/create_stage_tree.sh"
    L = open(p).readlines(); h = [i for i, l in enumerate(L) if l.rstrip("\n") == n]
    assert len(h) >= 2, "expected the name in BOTH lists"
    del L[h[-1]]                       # the exec-list entry only
    open(p, "w").writelines(L)
    PY
    ( cd "$SCRATCH" && timeout 900 bash tests/test_executor_family_payload.sh )   # expect 139 passed, 1 failed
    #   FAIL: the named exec-critical member scripts/maintenance/create_stage_tree.sh is exec-listed
    cp scripts/upgrade/executor_family.sh "$SCRATCH/scripts/upgrade/executor_family.sh"
    ( cd "$SCRATCH" && timeout 900 bash tests/test_executor_family_payload.sh )   # expect 140 passed, 0 failed / ALL PASS
    rm -rf "$SCRATCH"

    # 7. DEBT 1b suffix-form proof (synthetic; pytest 9.0.2 emits no suffix live)
    #    feed a real FAILED line with a reason suffix through the helper:
    printf '%s\n' 'FAILED tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles - AssertionError: msg' \
      | sed -n 's/^FAILED[[:space:]]\{1,\}//p' | sed 's/ - [A-Za-z_][A-Za-z0-9_.]*:.*//' | sed 's/[[:space:]]*$//'
    #    -> tests/unit/test_executor_family_retention_elements.py::test_line_accounting_reconciles  (subtracted)

## Bash-raises used

none — every command ran well inside the 600 s default. The three long pack runs (payload pack x3,
mutation pack x3) were run as background `proc` processes, never as a blocking call.

## Complexity self-assessment

**medium** — as estimated in the commission. Three modules, disjoint file sets, test-only surfaces:
two shell test packs plus one tester ledger row; zero runtime/source change, zero daemon/promote/
release surface. The only genuine coupling was a DATA dependency (the quarantine row must quote the
merged tree's numbers), resolved by a two-wave split: slots 1-2 parallel, slot 3 after their merge
with measured numbers. No DECISION GATE was hit: the F2 fix lives entirely inside the pack (no
`lib.sh` / `upgrade_tools.py` touch) and the named lower bound was maintainable honestly (six
members, each greppable from its invocation site). One module round-trip was spent on a defect the
developer caught in review of slot 1 (the first `sed 's/ - .*//'` truncated 9 real collected node
ids that contain " - "); it was bounced to the owning coder, not hand-edited.
