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
| final tip | the HANDOFF commit itself (its parent is the merge commit above) | this file only |

## Files touched across modules

Module `fix-executor-census-declare` (the only module in this commission):

- `scripts/upgrade/executor_family.sh` — `executor_family_paths()` heredoc + `executor_family_exec_paths()` heredoc + a house-style rationale comment block
- `daemon/tools/upgrade_journal.py` — the `EXECUTOR_FAMILY_PATHS` mirror tuple + its header path-count comment
- `tests/unit/test_disk_executor_family_declaration.py` — `NEW_MEMBERS` + `EXEC_NEW` + the module docstring
- `scripts/upgrade/lib.sh` — `PIPELINE_SCRIPTS_REV` (rewritten by the house floor bumper, never by hand)
- `daemon/tools/upgrade_tools.py` — `PIPELINE_SCRIPTS_FLOOR_COMMIT` (rewritten by the same tool)

## What changed

`scripts/maintenance/create_stage_tree.sh` (added by the house-reliability pack, commit `e830364bd`, never declared) was an UNDECLARED file under `scripts/maintenance/`. The build-time working-tree census (`executor_family_verify_working_tree_census`, invoked by `scripts/upgrade/stage.sh:804` before payload assembly) walks `scripts/maintenance/` STRICT — every regular file must be a declared family member — so the v0.33.2 stage refused (`STAGE_RC=1`).

The file is now declared by NAME in all three declaration places:

1. `executor_family_paths()` (the shell shipped set) — inserted immediately after `scripts/maintenance/stage_tree_retention.py`.
2. `EXECUTOR_FAMILY_PATHS` (the daemon mirror, `daemon/tools/upgrade_journal.py`) — inserted at the SAME anchor, so the two lists stay byte-identical (the §7b parity leg compares them byte-for-byte, in order). Both lists now hold 37 members.
3. `executor_family_exec_paths()` (the exec-bit list) — added last. The file is mode `100755` with a `#!/bin/sh` shebang at base and IS invoked as an executable (`create_stage_tree.sh --version <v> --owner-instance <id>`, per `docs/runbooks/stage-tree-lifecycle.md`), and `executor_family_install` post-conditions the exec bit on every exec-list member — a copy that dropped its bit would arrive unusable.

Because declaring grows the shipped set, the stamp-coverage gate would refuse at the old floor. The floor pair was re-pinned with the HOUSE tool (`bash scripts/bump-pipeline-floor.sh 881bace5270edd2b4c453800e5f9470e3abb9184`), which rewrote BOTH constants to the declaration commit in ONE commit and re-verified afterwards. Both now read `881bace5270edd2b4c453800e5f9470e3abb9184` (previously `84d484c874bfdfe143a2f184d84772de81bb4fa6`).

Also fixed, in passing: the mirror's header comment said "35 payload-relative paths" while the tuple held 36 (it now says 37 — true), and the test module's docstring said "The six NEW maintenance artifacts" while `NEW_MEMBERS` held 10 (now count-free).

## What is UNTESTED

- **The release stage itself was NOT run.** No tag, no version bump, no stage, no promote — all forbidden by the commission. The census was exercised DIRECTLY as the same function `stage.sh:804` calls, not through `stage.sh`. The v0.33.3 re-cut is the release lane's job and is the real end-to-end proof.
- No live-install contact, no daemon contact, no prod DB, no network. Every leg ran against the worktree and `mktemp` fixtures.
- The wider unit suite beyond the three executor-family declaration files and the two packs was NOT run. The change is declaration-only and the byte-parity is proven by the payload pack's §7b leg, but a full-suite regression pass is the tester's to own.
- The mutation evidence covers the DECLARATION being load-bearing (removing the shipped-set entry turns the census RED and the unit test RED). It does NOT mutate the mirror alone, the exec-list entry alone, or the floor pair alone — those three paths are covered by the parity leg (§7b), the install exec-bit post-condition, and the floor-stamp pack respectively, not by a dedicated mutant.
- `create_stage_tree.sh` itself was NOT executed against a real stage tree (no live `git worktree add`, no claim row written). Its own behaviour is unchanged by this commit.

## Known risks

- **TWO PRE-EXISTING FAILURES remain RED in `tests/unit/test_executor_family_retention_elements.py`** — `test_line_accounting_reconciles` (`line accounting: 1066 != 590+114+264-0`) and `test_assertion_names_have_no_duplicates_or_losses`. These are RED AT BASE TOO (measured independently: base = `3 failed, 74 passed`; fix = `2 failed, 79 passed` — the only failure this change removes is the target `test_every_maintenance_file_declared`). Root cause: the house-reliability pack grew `tests/test_executor_family_payload.sh` (adding the §1b-ter census legs) without updating that file's accounting constants. **This change touches neither the pack nor that test file**, so those two reds are NOT caused by it and a reviewer must not attribute them to it. They are a separate follow-up.
- **The floor pair names the DECLARATION commit, not the merge commit** (`881bace5…`, not `8a19e3ab…`). That is the house bumper's contract (the floor names a commit that contains the whole family; the tool's own pre-checks enforce it) and it is what `stage.sh`'s stamp/floor equality gate consumes — both sides read the SAME sha, so D6-8 holds. Do not "correct" the pair to the merge sha by hand; that is exactly what the house tool exists to prevent.
- The declared member now SHIPS in the release payload. `create_stage_tree.sh` creates a stage worktree and PRINTS a `wt.claim.<slug>` row payload — it does not write the row itself, and it is invoked directly by the release lane on a BUILD HOST. Shipping it is correct (the strict census leaves no alternative), but it does widen the payload's surface by one executable helper.
- **Merge/integration seam: none to report.** One module, one base, `merge --no-ff` resolved with zero conflicts and no file touched by two branches — so there is no ordering hazard and no conflict resolution to review. The integration commit is a pure tree-union of the two module commits.
- **Environment note for the next lane (tool guard, not a repo defect):** the bash guard REFUSES a single command that pairs `git add` with `git commit` ("commit intent paired with an index-mutating verb") — stage and commit must be separate calls. The same guard also refused `git worktree add <new-path>` from the owning repo's cwd, with a misleading `git_root_unverified` naming the not-yet-existing target; running the identical command from a cwd that is already a worktree works.
- The commission named `tests/unit/test_pipeline_scripts_floor_stamp.py` as a surface — **that path does not exist**. The real floor-stamp test is `tests/test_pipeline_scripts_floor_stamp.sh` (a shell pack), which is what was run.

## How to verify

Run from the task worktree root `/home/nea/ensemble-src-wt-fix-executor-census` (the merged tip):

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

# 7. the two packs
bash tests/test_executor_family_payload.sh          # expect: 134 passed, 0 failed
bash tests/test_pipeline_scripts_floor_stamp.sh      # expect: PASS=48 FAIL=0
```

Measured results on the merged tree: census rc=0 with empty stdout AND stderr; old-RED rc=1 with stderr exactly `scripts/maintenance/create_stage_tree.sh`; all three lists contain the name exactly once; parity diff empty; stamp coverage EMPTY at `881bace5…`; declaration pytest `2 failed, 79 passed` (both failures pre-existing at base); payload pack `134 passed, 0 failed` (base was `131 passed, 3 failed`); floor-stamp pack `PASS=48 FAIL=0`.

MUTANT (declaration is load-bearing), in a scratch copy, never committed:
remove ONLY the shipped-set entry → census `rc=1` naming `scripts/maintenance/create_stage_tree.sh`, and pytest `3 failed, 35 passed` (`test_new_member_in_shell_family_list[scripts/maintenance/create_stage_tree.sh]`, `test_shell_family_list_equals_daemon_mirror`, `test_every_maintenance_file_declared`); restore the pristine files → census `rc=0`, pytest `38 passed`.

## Bash-raises used

none — every command ran well inside the 600 s default; the two long packs (`tests/test_executor_family_payload.sh`, `tests/test_pipeline_scripts_floor_stamp.sh`) were run as background processes, not as a raised blocking call.

## Complexity self-assessment

**low** — one module, five files, a by-name declaration plus a mechanical floor re-pin driven by the house tool. No behaviour change, no new interface, no new surface beyond one declared file that was already in the tree. The commission's own assessment ("complexity is low by inspection") was independently confirmed before dispatch. The only non-mechanical steps were the evidence legs (old-RED / new-GREEN / mutant) and the floor re-pin, both of which are existing, fail-closed house mechanisms.
