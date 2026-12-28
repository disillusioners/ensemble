# HANDOFF — fix-executor-census-create-stage-tree

FROZEN [sonic-handoff-v2] · task `fix-executor-census-create-stage-tree` · project agents-ensemble (83da04de)
front door 2293e729 · route STANDARD sonic · ONE module · complexity: **low**

Task worktree (ALIVE for the verification wave — reviewer + tester read it here):
`/home/nea/ensemble-src-wt-fix-executor-census`
Integration branch: `sonic/integrate-fix-executor-census`
Base: `17a8b410ada9f390741eb4c83d33efc920e0029a` (= `origin/latest` = tag v0.33.2 peeled, at commission time)

| commit | sha | scope |
|---|---|---|
| fix | `881bace5270edd2b4c453800e5f9470e3abb9184` | the declaration (3 files) |
| pair bump | `326a989b4b32588d5308fefa461205c379854b2f` | floor pair re-pin (2 files), written ONLY by `scripts/bump-pipeline-floor.sh` |
| merge | `8a19e3ab8bd5972bf4f8d80d51a3e9a3c1209d60` | `merge --no-ff`, clean, zero conflicts |
| handoff | `f4be646541cfc41b45da3b9f295958037033fb65` | HANDOFF-v2 (7 sections) — the tip the reviewer + tester reviewed |
| fix round 1 | the commit carrying this file (its parent is `f4be64654…`) | handoff corrections F1–F3 + the tester's mutation-sensitivity pack + its registry row (3 files, NO code change) |

## Files touched across modules

Module `fix-executor-census-declare` (the only module in this commission):

- `scripts/upgrade/executor_family.sh` — `executor_family_paths()` heredoc + `executor_family_exec_paths()` heredoc + a house-style rationale comment block
- `daemon/tools/upgrade_journal.py` — the `EXECUTOR_FAMILY_PATHS` mirror tuple + its header path-count comment
- `tests/unit/test_disk_executor_family_declaration.py` — `NEW_MEMBERS` + `EXEC_NEW` + the module docstring
- `scripts/upgrade/lib.sh` — `PIPELINE_SCRIPTS_REV` (rewritten by the house floor bumper, never by hand)
- `daemon/tools/upgrade_tools.py` — `PIPELINE_SCRIPTS_FLOOR_COMMIT` (rewritten by the same tool)

FIX ROUND 1 (docs truthfulness + artifact landing — NO code change; the family lists, the mirror, the two floor constants and the three declaration test files are UNTOUCHED):

- `.agents/shared/planning/sonic-team/fix-executor-census-create-stage-tree/HANDOFF.md` — this file (F1 mechanism correction, F2 mutant tallies, F3 disclosures, plus the UNTESTED bullet the tester superseded)
- `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh` — NEW, a byte-identical copy of the tester's pack (sha256 `383a5b03eaa0202562c6692d0569056fa99b9d92048e5a480402c48a17ca118a`), landed so the pack is gate-verifiable from `origin/latest` instead of orphaned in a dirty checkout
- `.agents/tester/PACKS.md` — ONE registry row appended, between `<!-- sonic-executor-family-census-mutation-sensitivity-20261228 -->` / `<!-- …-end -->` (the shared pack registry both teams honour: a registered pack is gate-verifiable)

## What changed

`scripts/maintenance/create_stage_tree.sh` (added by the house-reliability pack, commit `e830364bd`, never declared) was an UNDECLARED file under `scripts/maintenance/`. The build-time working-tree census (`executor_family_verify_working_tree_census`, invoked by `scripts/upgrade/stage.sh:804` before payload assembly) walks `scripts/maintenance/` STRICT — every regular file must be a declared family member — so the v0.33.2 stage refused (`STAGE_RC=1`).

The file is now declared by NAME in all three declaration places:

1. `executor_family_paths()` (the shell shipped set) — inserted immediately after `scripts/maintenance/stage_tree_retention.py`.
2. `EXECUTOR_FAMILY_PATHS` (the daemon mirror, `daemon/tools/upgrade_journal.py`) — inserted at the SAME anchor, so the two lists stay byte-identical (the §7b parity leg compares them byte-for-byte, in order). Both lists now hold 37 members.
3. `executor_family_exec_paths()` (the exec-bit list) — added last. The file is mode `100755` with a `#!/bin/sh` shebang at base and IS invoked as an executable (`create_stage_tree.sh --version <v> --owner-instance <id>`, per `docs/runbooks/stage-tree-lifecycle.md`), and `executor_family_install` post-conditions the exec bit on every exec-list member — a copy that dropped its bit would arrive unusable.

The floor pair was re-pinned with the HOUSE tool (`bash scripts/bump-pipeline-floor.sh 881bace5270edd2b4c453800e5f9470e3abb9184`), which rewrote BOTH constants to the declaration commit in ONE commit and re-verified afterwards. Both now read `881bace5270edd2b4c453800e5f9470e3abb9184` (previously `84d484c874bfdfe143a2f184d84772de81bb4fa6`). The stamp-coverage gate does NOT refuse at the old floor — measured there it is EMPTY (rc 0), because `create_stage_tree.sh` already existed at `84d484c87…` (its adding commit `e830364bd` is an ancestor of it). The re-pin is a D6-8 CADENCE move: the shipped-set MEANING changed, so the arm-time scripts ancestry floor must be raised past v0.33.2, whose `executor_family.sh` lacks the declaration.

Also fixed, in passing: the mirror's header comment said "35 payload-relative paths" while the tuple held 36 (it now says 37 — true), and the test module's docstring said "The six NEW maintenance artifacts" while `NEW_MEMBERS` held 10 (now count-free).

## What is UNTESTED

- **The release stage itself was NOT run.** No tag, no version bump, no stage, no promote — all forbidden by the commission. The census was exercised DIRECTLY as the same function `stage.sh:804` calls, not through `stage.sh`. The v0.33.3 re-cut is the release lane's job and is the real end-to-end proof.
- No live-install contact, no daemon contact, no prod DB, no network. Every leg ran against the worktree and `mktemp` fixtures.
- The wider unit suite beyond the three executor-family declaration files and the three packs was NOT run. The change is declaration-only and the byte-parity is proven by the payload pack's §7b leg, but a full-suite regression pass is the tester's to own.
- The two floor-pair CONSTANTS were not mutation-tested (no mutant moves `PIPELINE_SCRIPTS_REV` / `PIPELINE_SCRIPTS_FLOOR_COMMIT`); the pair's coupling is proven by the floor-stamp pack (`PASS=48 FAIL=0`) and by the house bumper's own pre-checks, not by a dedicated mutant. The shipped-set entry, the mirror entry and the exec-list entry ARE mutation-tested (PC / M1 / M2 / M3 below).
- The base floor-stamp pack was NOT run: it needs a real git tree at `REPO_ROOT` (a `git archive` has none) and its base semantics differ (the base floor `84d484c8…` is not an ancestor of the tip), so only the tip leg is meaningful.
- `create_stage_tree.sh` itself was NOT executed against a real stage tree (no live `git worktree add`, no claim row written). Its own behaviour is unchanged by this commit.

## Known risks

- **TWO PRE-EXISTING FAILURES remain RED in `tests/unit/test_executor_family_retention_elements.py`** — `test_line_accounting_reconciles` (`line accounting: 1066 != 590+114+264-0`) and `test_assertion_names_have_no_duplicates_or_losses`. These are RED AT BASE TOO (measured independently: base = `3 failed, 74 passed`; fix = `2 failed, 79 passed` — the only failure this change removes is the target `test_every_maintenance_file_declared`). Root cause: the house-reliability pack grew `tests/test_executor_family_payload.sh` (adding the §1b-ter census legs) without updating that file's accounting constants. **This change touches neither the pack nor that test file**, so those two reds are NOT caused by it and a reviewer must not attribute them to it. They are a separate follow-up.
- **Those two reds are UNQUARANTINED.** `.agents/tester/QUARANTINE.md` carries NO row for them (verified: no `retention_elements` row). They are formally unquarantined test debt — the payload pack's line-accounting constants were not updated when the house-reliability pack grew it — and belong to a separate follow-up, not to this change. The landed mutation-sensitivity pack subtracts both by node id, so they are never counted as a mutant signal.
- **THE EXEC-LIST MUTATION BLIND SPOT.** Dropping a member from `executor_family_exec_paths()` leaves the payload pack GREEN (`134 passed / 0 failed`): its exec-bit legs are ONE-DIRECTIONAL (exec-list → member), never member → exec-list. Only the `EXEC_NEW` named-declaration node (`test_new_exec_member_in_exec_list[…]`) catches it, and the install-time exec-bit post-condition is not a two-way guarantee either — it asserts that a LISTED member is executable at the destination, not that every executable member is LISTED. POK `executor-family-exec-list-mutation-blindspot`. Disclosed by the tester; the blind spot PREDATES this change, but it is why the M3 mutant is caught by the unit node alone.
- **The floor pair names the DECLARATION commit, not the merge commit** (`881bace5…`, not `8a19e3ab…`). That is the house bumper's contract (the floor names a commit that contains the whole family; the tool's own pre-checks enforce it) and it is what `stage.sh`'s stamp/floor equality gate consumes — both sides read the SAME sha, so D6-8 holds. Do not "correct" the pair to the merge sha by hand; that is exactly what the house tool exists to prevent.
- The declared member now SHIPS in the release payload. `create_stage_tree.sh` creates a stage worktree and PRINTS a `wt.claim.<slug>` row payload — it does not write the row itself, and it is invoked directly by the release lane on a BUILD HOST. Shipping it is correct (the strict census leaves no alternative), but it does widen the payload's surface by one executable helper.
- **Merge/integration seam: none to report.** One module, one base, `merge --no-ff` resolved with zero conflicts and no file touched by two branches — so there is no ordering hazard and no conflict resolution to review. The integration commit is a pure tree-union of the two module commits. The fix round touches three disjoint paths (this file, the new pack, the registry) and changes no code.
- **Environment note for the next lane (tool guard, not a repo defect):** the bash guard REFUSES a single command that pairs `git add` with `git commit` ("commit intent paired with an index-mutating verb") — stage and commit must be separate calls. The same guard also refused `git worktree add <new-path>` from the owning repo's cwd, with a misleading `git_root_unverified` naming the not-yet-existing target; running the identical command from a cwd that is already a worktree works.
- The commission named `tests/unit/test_pipeline_scripts_floor_stamp.py` as a surface — **that path does not exist**. The real floor-stamp test is `tests/test_pipeline_scripts_floor_stamp.sh` (a shell pack), which is what was run.
- OPEN ITEM (not fixed here, out of scope by leader ruling): `scripts/upgrade/lib.sh:99-107` and `daemon/tools/upgrade_tools.py:5418-5426` still carry a stale `(a21c6e2b0…)` reference in their comments although the value was already `84d484c87…` at base. The bumper rewrites constants only, by design; a comment-only edit there risks perturbing the scripts-tree / floor semantics, so it is left as separate ops debt.

## How to verify

Run from the task worktree root `/home/nea/ensemble-src-wt-fix-executor-census` (the tip):

```bash
# 1. the census the stage gate runs — expect rc=0 and EMPTY stderr
bash scripts/upgrade/executor_family.sh --working-tree-census "$PWD"; echo "rc=$?"

# 2. OLD-RED on the base tree — expect rc=1 and stderr naming the file
tmp="$(mktemp -d)"; git archive 17a8b410ad scripts/maintenance scripts/upgrade | tar -x -C "$tmp"
bash "$tmp/scripts/upgrade/executor_family.sh" --working-tree-census "$tmp"; echo "rc=$?"
rm -rf "$tmp"

# 3. the declaration, by name, in all three places
bash -c '. scripts/upgrade/executor_family.sh; executor_family_paths'   | grep -c '^scripts/maintenance/create_stage_tree\.sh$'   # 1
/home/nea/ensemble-src/.venv/bin/python -c 'from daemon.tools.upgrade_journal import EXECUTOR_FAMILY_PATHS; print("\n".join(EXECUTOR_FAMILY_PATHS))' \
  | grep -c '^scripts/maintenance/create_stage_tree\.sh$'                                                                          # 1
bash -c '. scripts/upgrade/executor_family.sh; executor_family_exec_paths' | grep -c '^scripts/maintenance/create_stage_tree\.sh$'   # 1

# 4. the byte-parity leg (shell list == daemon mirror, in order)
diff <(bash -c '. scripts/upgrade/executor_family.sh; executor_family_paths') \
     <(/home/nea/ensemble-src/.venv/bin/python -c 'from daemon.tools.upgrade_journal import EXECUTOR_FAMILY_PATHS; print("\n".join(EXECUTOR_FAMILY_PATHS))')
# expect: no output

# 5. the floor pair travels together (D6-8) and covers the whole family
grep '^PIPELINE_SCRIPTS_REV=' scripts/upgrade/lib.sh                        # PIPELINE_SCRIPTS_REV=881bace5270edd2b4c453800e5f9470e3abb9184
grep '^PIPELINE_SCRIPTS_FLOOR_COMMIT = ' daemon/tools/upgrade_tools.py        # same sha
bash scripts/upgrade/executor_family.sh --stamp-coverage "$PWD" 881bace5270edd2b4c453800e5f9470e3abb9184   # expect EMPTY, rc 0

# 6. the named-declaration unit tests (2 pre-existing reds are EXPECTED — see Known risks)
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_disk_executor_family_declaration.py \
  tests/unit/test_executor_family_declarations.py \
  tests/unit/test_executor_family_retention_elements.py -q
# expect: 2 failed (the two PRE-EXISTING retention-elements reds), 79 passed

# 7. the three packs
bash tests/test_executor_family_payload.sh          # expect: 134 passed, 0 failed
bash tests/test_pipeline_scripts_floor_stamp.sh      # expect: PASS=48 FAIL=0
timeout 900 bash test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh   # expect: PASS=14 FAIL=0
```

Measured results on the merged tree: census rc=0 with empty stdout AND stderr; old-RED rc=1 with stderr exactly `scripts/maintenance/create_stage_tree.sh`; all three lists contain the name exactly once; parity diff empty; stamp coverage EMPTY at `881bace5…`; declaration pytest `2 failed, 79 passed` (both failures pre-existing at base); payload pack `134 passed, 0 failed` (base was `131 passed, 3 failed`); floor-stamp pack `PASS=48 FAIL=0`; the landed mutation-sensitivity pack `PASS=14 FAIL=0`.

MUTATION SENSITIVITY (each mutant on its OWN fresh scratch copy of the tip; the tree under test is never written; the two pre-existing reds are subtracted from every mutant's signal). Measured by the tester and re-run from the landed pack:

- **PC — POSITIVE CONTROL** (an UNTOUCHED scratch copy, judged on the same legs every mutant is judged against — without it a "red" mutant proves nothing): census rc=0 · declaration pytest `2 failed, 79 passed` (the 2 pre-existing ONLY, 0 new reds) · payload pack `134 passed, 0 failed` ⇒ **GREEN**.
- **M1** (remove ONLY the `executor_family_paths()` entry): census **rc=1 NAMING `scripts/maintenance/create_stage_tree.sh`** · declaration pytest **6 failed / 75 passed** (FOUR new reds: `test_the_two_declaration_lists_agree`, `test_new_member_in_shell_family_list[scripts/maintenance/create_stage_tree.sh]`, `test_shell_family_list_equals_daemon_mirror`, `test_every_maintenance_file_declared`) · payload pack **128 passed / 6 failed**.
- **M2** (remove ONLY the `EXECUTOR_FAMILY_PATHS` mirror entry): census **rc=0 — GREEN BY DESIGN** (it reads the SHELL list only) · declaration pytest **5 failed / 76 passed** (3 NEW mirror reds) · payload pack **133 passed / 1 failed**, and the failing leg IS §7b `the python family mirror equals the shell list`.
- **M3** (remove ONLY the `executor_family_exec_paths()` entry): census **rc=0 — GREEN BY DESIGN** (same reason) · declaration pytest **3 failed / 78 passed**, the NEW red being `test_new_exec_member_in_exec_list[scripts/maintenance/create_stage_tree.sh]` · payload pack **134 passed / 0 failed — GREEN** (see the exec-list blind spot in Known risks).

## Bash-raises used

none — every command ran well inside the 600 s default; the long packs (`tests/test_executor_family_payload.sh`, `tests/test_pipeline_scripts_floor_stamp.sh`, `test/packs/sonic_executor_family_census_mutation_sensitivity_test.sh`) were run as background processes, not as a raised blocking call.

## Complexity self-assessment

**low** — unchanged from the pre-dispatch verdict; no override. The fix round added NO code: three disjoint paths (this handoff, the tester's pack copied in byte-identically, one registry row), three documentation corrections, and the landing of an artifact that was already authored and measured by the tester. The underlying commission was one module, five files, a by-name declaration plus a mechanical floor re-pin driven by the house tool — no behaviour change, no new interface.
