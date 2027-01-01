# HANDOFF — stage-tree-compact-tag-version-parse

Branch: `fix/stage-tree-compact-tag-version-parse`  CODE TO VERIFY: the TREE AT THE BRANCH TIP.
Trunk merged in (trunk-into-branch, NEVER rebased — the house pattern the other lanes adopted too): `892cef08cb` (the disk6-repair-head-guard cut + the v0.33.13 release vehicle), `afea94c7c` (the op-instruments-cut DOCS landing), `d9985fb48` (the disk6-guard-fix-cut DOCS landing). ALL of those deltas touch NONE of this commission's four files, and EVERY one is visible in the branch history as a merge commit whose subject starts `merge(origin/latest):` — that enumeration, not a diff against a moving base, is the stable reference. This handoff's own docs commits ride on top; nothing is pushed and trunk is NOT modified. `git diff origin/latest..<branch-tip>` = EXACTLY this commission's 5 files: the 4 code/test files + this HANDOFF.md (if trunk advances again, diff against the trunk base named above, or use the enumeration).
History: the two module merges (`--no-ff`, slot 1 then slot 2) -> the HANDOFF commit -> the trunk-into-branch merges. The trunk merges exist ONLY so the leader's diff against `origin/latest` is this commission's delta and not a revert of unrelated upstream work; they are code-neutral for this commission (the upstream deltas touch none of its four files) and the gates were re-run on the final tip after each.
Base: `origin/latest` @ `b1d965075414f475a1add71f09b38c44954d815b` (docs-only move from the commissioned `e78dcf3cc`; all four in-scope files byte-identical between the two)
Worktree: `/home/nea/ensemble-src-wt-compact-tag-parse`   Module branches: `…-m1` @ `df3038f44ba829eef7830a676cb3ea3241f1e11c`, `…-m2` @ `b1006004fd19f49a3dcc598500907e3d1a50551a`
Merges: slot 1 `37c8b0509caea76abcd28746386c5036dca5ac52`, slot 2 `fdfe78fea1936fd86fd649763ea775ab47c1bd71` (both `--no-ff`, both clean — disjoint file sets)
Scope: BRANCH ONLY. No merge to trunk, no push, no tag, no stage, no promote, no arming, no release-lane action. No env/DB/KV write, no worktree closed, no tree touched.

## Files touched across modules

UNION across modules (4 files, 262 insertions, 6 deletions vs base; NO new file, NO file outside the commissioned scope):

- module `m1-python-site` (branch `fix/stage-tree-compact-tag-version-parse-m1`)
  - `scripts/maintenance/worktree_retire.py` (+27 / -2)
  - `tests/unit/test_worktree_retire.py` (+67)
- module `m2-shell-site` (branch `fix/stage-tree-compact-tag-version-parse-m2`)
  - `scripts/maintenance/retire_stage_trees.sh` (+28 / -4)
  - `tests/unit/test_retire_stage_trees.py` (+146)

## What changed

BEHAVIOUR: a COMPACT stage tag now DECIDES. `v032143` parses as `(0, 32, 143)` (major 1 digit + minor 2 digits + patch 3 digits) instead of `(32143,)`, so it compares as LOWER than the live current `(0, 33, 7)` instead of higher-than-everything.

THE SHARED PARSE — file:line, canonical implementation AND both call sites:

- CANONICAL IMPLEMENTATION (the one normalisation, in both files):
  - `scripts/maintenance/worktree_retire.py:281` — `def normalize_version_core(core: str) -> tuple[int, ...] | None:`
  - `scripts/maintenance/retire_stage_trees.sh:1133` — `def normalize_version_core(core):` (the shell's embedded python)
- CALL SITE 1 (the `.py` site): `scripts/maintenance/worktree_retire.py:311` `return normalize_version_core(match.group(1))` and `:313` `return normalize_version_core(text)`, inside `parse_version` (`:304`).
- CALL SITE 2 (the `.sh` embedded-Python site): `scripts/maintenance/retire_stage_trees.sh:1161` `return normalize_version_core(core)`, inside `parse_version` (`:1156`).
- The two bodies are EXECUTABLE-IDENTICAL. The only differences are the `.py`'s type annotation (`core: str) -> tuple[int, ...] | None`; the embedded block carries no annotations) and one vocabulary word in the docstring — "BLOCKED, never retired." (`.py`: a candidate is BLOCKED) vs "refused, never retired." (`.sh`: a tree is refused). Each speaks its own instrument's language; the RULE is one rule.
- The `.py` front-end (`VERSION_RE`/`BARE_VERSION_RE` search-anywhere + bare fallback) and the `.sh` front-end (`v`-prefix required, `-`/`+` suffixes stripped) are UNCHANGED — unifying them would have widened the shell's acceptance (a malformed tag would have become acceptable). What is unified is the NORMALISATION, which is where the defect lived.
- The `.py` sites that carry the fix downstream: `:983` (release-history blob), `:1124`/`:1535` (current/rollback), `:1419` (`stage_version_tag(base)` — the tree NAME), `:1504` (the candidate's own version).

BEFORE/AFTER OF THE FIVE COMPACT TAGS — measured by executing the real functions at base `b1d965075` and at the merged tip (not by hand):

live current = `v0.33.7` -> `(0, 33, 7)`  (from the LIVE census path `/home/nea/agents-ensemble/releases/state.json`; the checkout's own `releases/state.json` is untracked+stale and was NOT used)   rollback = `v0.33.6` -> `(0, 33, 6)`

| tag | `.py` before | `.py` after | `.sh` before | `.sh` after | keep-role before | keep-role after | `version_gt(current, tag)` before -> after |
|---|---|---|---|---|---|---|---|
| `v032143` | `(32143,)` | `(0, 32, 143)` | `(32143,)` | `(0, 32, 143)` | `in-pipeline` | `None` (falls through) | `False` -> `True` |
| `v032144` | `(32144,)` | `(0, 32, 144)` | `(32144,)` | `(0, 32, 144)` | `in-pipeline` | `None` (falls through) | `False` -> `True` |
| `v032145` | `(32145,)` | `(0, 32, 145)` | `(32145,)` | `(0, 32, 145)` | `in-pipeline` | `None` (falls through) | `False` -> `True` |
| `v032146` | `(32146,)` | `(0, 32, 146)` | `(32146,)` | `(0, 32, 146)` | `in-pipeline` | `None` (falls through) | `False` -> `True` |
| `v032147` | `(32147,)` | `(0, 32, 147)` | `(32147,)` | `(0, 32, 147)` | `in-pipeline` | `None` (falls through) | `False` -> `True` |

CLASSIFICATION CHANGE: `keep-role:in-pipeline` -> the tree FALLS THROUGH to the ordinary age/gate ladder (successor proof, D4, cleanliness, pushed-ness). The fix does NOT retire anything by itself. No-regression legs, measured: dotted `v0.32.143` still `(0, 32, 143)`; a genuinely newer dotted tag (`v0.33.8`) still reads newer AND is still kept `in-pipeline`; `v032143` == `v0.32.143`.

THE COMPACT-WIDTH FAIL-CLOSED RULE: a single numeric core is expanded ONLY at exactly SIX digits (`major`=d[0], `minor`=d[1:3], `patch`=d[3:6]). ANY other single-component width (1-5, 7+) is AMBIGUOUS — `0338` is `0.3.38` OR `0.33.8`; `03214` is `0.32.14` OR `0.3.214` — and is therefore INCOMPARABLE (`None`). An incomparable version NEVER compares as newer; in the `.py` an unparseable tree version is `V_BLOCK`/`stage-version-unparseable` (`:1504`), in the `.sh` it is refused. Fail-closed in the SAFE direction: such a tree is never retired.

THE "ONE SHARED PARSE" SHAPE CHOSEN — (c): identical normalisation implementations in both files, with the agreement ENFORCED BY TEST rather than by import. WHY:
1. `scripts/upgrade/executor_family.sh` keeps the SHIPPED set as an EXPLICIT hand-listed file array (lines 126-144) — and the repo ALREADY RECORDS this as a durable rule, twice, independently of this commission: POK `disk-safety-01-list-is-the-transport` ("a script ships only if declared in executor_family_paths + the daemon mirror + the exec-bit list. Undeclared means absent from the release, SILENTLY") and POK `executor-family-03-maintenance-census-strict` ("New file under scripts/maintenance/ HARD-FAILS the strict census in executor_family.sh: declare it in the executor family (and mirror it in Python), or put the spec in an inert home instead"). Shape (a)/(b) would have needed exactly those out-of-scope declarations. A new `scripts/maintenance/` helper would NOT ship: the staged payload (derived from that list by `tests/unit/scripts/maintenance/_staged_payload.py`) would lose the sibling, and the janitors that load `worktree_retire.py` hard-refuse (`SiblingUnavailable`); the INSTALLED copy under `/home/nea/agents-ensemble/current/scripts/maintenance/` would lack it too. Making (a)/(b) work would have required editing a FIFTH source file — outside the commissioned scope and a release-surface change.
2. The shell's embedded python is deliberately SELF-CONTAINED: the standalone-exec harness (`tests/unit/test_retire_stage_trees.py:~3508`) exec's extracted functions with only an explicit namespace. A runtime import seam would either break that contract or add a fail-closed DEGRADATION path to a gate whose job is to remove trees.
3. Drift is not left to discipline: `test_shell_and_python_instruments_normalize_identically` loads BOTH parsers (the `.py` via `importlib`, the `.sh` via AST-extract + exec) and asserts they agree on ONE 21-entry shared tag corpus. A future edit that forks the normalisation turns that test RED.
4. Each file keeps its OWN front-end (see above), so the fix does not widen what the shell accepts.

## What is UNTESTED

- The END-TO-END effect on the five real trees was NOT exercised: no retire/close pass was run against them (no `--apply`, no `--close`, no tree touched — commission fence). The before/after table above is a function-level measurement of the real code at base and at the merged tip, NOT an observed retire run.
- The fix was NOT run against the LIVE INSTALLED executor (`/home/nea/agents-ensemble/current/scripts/maintenance/retire_stage_trees.sh` -> `releases/v0.33.7`), which still carries the bug: the branch is not merged, not promoted, not installed. Nothing about the live tree set changed.
- `test_worktree_retire.py` was exercised only by pytest (no `--execute` path); the instrument's execute/remove path is untouched by the diff and was NOT run.
- No test exists for a COMPACT-NAMED git TAG (the `.sh` reads the tag via `git describe --tags --exact-match`; no such tag exists in this repo today), so the `.sh`'s compact branch is proven at the function level only.
- The `.sh` was not run in `--apply`/`--close` mode in any form, so no shell-level integration beyond the embedded-python unit surface was exercised.
- The 1 skipped test in the merged run is PRE-EXISTING and unrelated to this change: `tests/unit/test_worktree_retire.py:2392` — the opt-in read-only canary (`WORKTREE_RETIRE_REAL_CANARY=1`), deliberately NOT run here because it targets the LIVE repo. No new test skips.

## Known risks

- DOES THE FIX NEED THE STAGE-TREE CLOSE GATE RE-RUN ON THOSE FIVE? — YES, and it CANNOT HAPPEN YET. WHY: the five trees are pinned by the LIVE INSTALLED executor, which is `…/releases/v0.33.7/…/retire_stage_trees.sh` and still carries the buggy parse (verified at `:1133-1141` of that installed file). A parse fix on a branch changes nothing for the acting executor: the installed copy changes only when a RELEASE carrying the fix is promoted and installed. The required order is (1) merge this branch to the release base, (2) promote/install a release that carries it, (3) THEN re-run the retire/close pass over the five trees. WHO OWNS THAT RE-RUN: the disk-reclaim / worktree-reclaim lane that owns `scripts/maintenance/retire_stage_trees.sh` execution (the manual reclaim lane currently running the installed copy) — NOT this commission, and NOT the close-gate ceremony lane (which owns release-stage trees carrying provenance sidecars). THIS COMMISSION MUST NOT RUN IT, and did not.
- After the fix reaches the installed executor, the five trees DROP OUT of `in-pipeline` and become RETIRE CANDIDATES on the next pass — still gated by the successor proof, D4, cleanliness and pushed-ness. That is the intended effect, but it IS a live behaviour change at install time and should be announced to the reclaim lane.
- MEASURED NUANCE (both module reports agree, independently verified): the five trees' DIRECTORY NAMES are compact (`wt-stage-v032143`) while their GIT TAGS are dotted (`v0.32.143`..`v0.32.147`). The `.py` derives the stage tag from the tree NAME (`stage_version_tag`, `:308`/`:1419`) — so the `.py` is where the live mis-pinning is produced. The `.sh` reads the tag from `git describe --tags --exact-match` (dotted), so the `.sh`'s compact shape was LATENT. The `.sh` fix therefore closes a latent divergence and makes the two instruments agree on the same input; it retires nothing by itself. Anyone reading "five trees were pinned by the .sh" would be wrong.
- An ambiguous tag now yields `None` instead of a number: a tree tagged e.g. `v32` is REFUSED/BLOCKED rather than compared. No live tree is affected today (no tree carries a compact or ambiguous git tag).
- A compact tag that is genuinely NEWER than the current release (a future `v0338xx` shape) would still be kept `in-pipeline` — the fix does not make compact tags retirable when they are ahead of the current release.
- The two normalisation bodies are two COPIES (shape (c)). The agreement is enforced by one test, not by construction — a future edit that updates one file and not the other is caught by `test_shell_and_python_instruments_normalize_identically`, but only if that test is run.
- The `.py`'s bare-version path now expands a bare compact core (`"032143"` -> `(0, 32, 143)`) where it previously produced `(32143,)`; same rule, same direction.
- A DIFFERENT "compact-tag parse" exists in the CLAIM-ROW path (POK `diskwatch-claim-row-blocks-close`: the claim row's `release_version` / `head_sha` fields). It is NOT the version parse this commission fixed, it was NOT touched, and it must not be conflated with this fix.
- `…-wt-ram-guard-rederive-stage` (211.7 h) is DELIBERATELY UNTOUCHED. It is the BY-DESIGN name-glob divergence: the stage glob catches it but the close gate has no stage verdict for it. It was neither classified, nor retired, nor closed, nor touched by this commission — it is outside the parse and outside the five targets.
- No other commission's files were touched; the overlap with `sonic/disk6-repair-head-guard` was re-verified against the CURRENT `origin/latest` before branching (it touches `daemon/services/disk_watchdog/actuation.py`, `tests/unit/services/disk_watchdog/test_skill_head_guard.py` and its own HANDOFF) — no overlap.
- `wt-reclaim` POK family is at its 6/6 cap; NO `wt-reclaim` row was written. NO POK row was written AT ALL: the one attempt (the fix's branch + the shipped-list constraint) was REFUSED by the POK durability gate as an episode note and PARKED (`park:ea389ab06d7b5693be76aa4f`); the gate named the durable invariant that already carries the constraint (`disk-safety-01-list-is-the-transport`), so nothing needed writing.

## How to verify

On the merged tree `/home/nea/ensemble-src-wt-compact-tag-parse` @ `fdfe78fea1936fd86fd649763ea775ab47c1bd71`:

```
cd /home/nea/ensemble-src-wt-compact-tag-parse
export ENSEMBLE_BOOT_SWEEP_STALE_SUBPROCESSES=0 ENSEMBLE_RAM_GUARD=0
/home/nea/ensemble-src/.venv/bin/python -m pytest tests/unit/test_worktree_retire.py tests/unit/test_retire_stage_trees.py -q -rs -p no:cacheprovider
bash -n scripts/maintenance/retire_stage_trees.sh
```
Both pins are REQUIRED from a daemon-child shell: either sweep left at default kills live processes.

RESULT ON THE MERGED TREE: `203 passed, 1 skipped` (exit 0). Neighbouring suites on the same tree: `167 passed` (executor-family retention elements, truthful close receipt pins, stage-tree S2O3 leg, disk executor family declaration, stage-tree lifecycle docs, resource-threshold response revision) and `56 passed` (daemon-side consumers `test_stage_tree_leg.py`, `test_leg_parity_and_cap.py`, `test_drain_safe_census.py`, and `tests/unit/scripts/maintenance/test_staged_payload_janitors.py` — the last one proves the SHIPPED-PAYLOAD contract still holds).
GATES RE-RUN ON THE FINAL TIP `f0ffada26` (after the trunk merge): `259 passed, 1 skipped` (exit 0) over `test_worktree_retire.py` + `test_retire_stage_trees.py` + the three daemon-side consumers + `test_staged_payload_janitors.py`. The one skip is the pre-existing opt-in canary.

THE NEW TESTS (there were NO `parse_version` tests in either file before this change; these are the first):

`tests/unit/test_worktree_retire.py` (module m1):
- `test_compact_stage_tag_parses_to_its_dotted_tuple` (:2706) — the five real compact tags expand to `(0, 32, 143)`..`(0, 32, 147)`; `v032143` == `v0.32.143`.
- `test_dotted_and_bare_versions_parse_unchanged` (:2720) — dotted `v0.32.143`/`v0.33.7`/`v0.33` and bare `0.33.7` unchanged (no regression).
- `test_newer_dotted_tag_still_reads_newer` (:2728) — a genuinely newer dotted tag still reads newer; `(0, 32, 143)` is NOT newer than `(0, 33, 7)`.
- `test_unexpandable_compact_width_fails_closed` (:2735) — `v32`, `v0338`, `v03214`, `v0321434` -> `None`; the fail-closed DIRECTION (never newer).
- `test_compact_tag_is_no_longer_kept_as_in_pipeline` (:2745) — the acceptance surface: `stage_keep_decision` on `v032143` is no longer `in-pipeline`, while `v0.33.8` STILL is.
- `test_dotted_and_compact_equivalents_classify_identically` (:2756) — `v0.32.143` and `v032143` classify identically.

`tests/unit/test_retire_stage_trees.py` (module m2, all against the shell's embedded python extracted + exec'd STANDALONE by the file's existing AST harness):
- `test_shell_embedded_parse_expands_compact_tag` (:4220) — the five compact tags expand.
- `test_shell_embedded_parse_keeps_dotted_tags` (:4235) — dotted tags unchanged, `-dwr` / `+build5` suffixes stripped.
- `test_shell_embedded_parse_fails_closed_on_unexpandable_width` (:4246) — the ambiguous widths -> `None`.
- `test_shell_version_newer_reads_compact_as_older` (:4258) — `version_newer("v0.33.7","v032143") is True`; the reverse is `False`; `v0.33.8` vs `v0.33.7` still `True`.
- `test_shell_and_python_instruments_normalize_identically` (:4268) — THE SHARED AGREEMENT TEST: both instruments over the 21-entry corpus. RED BY CONSTRUCTION in module m2's branch (the `.py` counterpart was at base there); GREEN on the merged tree.

NOT A VERIFICATION STEP (the commission forbids it): do NOT run the retire/close pass over the five trees, and do NOT run `retire_stage_trees.sh --apply` / `--close` or `worktree_retire.py --execute` from this branch.

## Bash-raises used

none. No command exceeded the 600 s bash default. The two long test runs were executed as BACKGROUND processes, not blocking bash calls: `proc-73c2da3f` (the two test files, 277 s), `proc-2c5d37b8` (the same with `-rs`), `proc-649d915e` (daemon consumers + staged-payload janitors), `proc-e18d7b2d` (neighbouring suites). No `git stash`, no `git add -A`, no force-push, no tag, no push.

## Complexity self-assessment

`medium` — NOT softened. Reasons from the plan: the change is small in line count but lands in TWO instruments that gate tree removal, one of which is a shell script with an embedded python block whose self-containment is load-bearing for the standalone-exec harness; it required a cross-file contract (the shared corpus) that only goes green AFTER the integration merge; and the "one shared parse" shape had to be settled against a measured packaging constraint (the hand-listed shipped set) rather than on preference. It was NOT `high`: the diagnosis was pre-pinned by the leader, the blast radius is the version comparison only, no claim/close-gate semantics moved, no DB/KV/env write, no release-lane action, and the fail-closed direction is strictly safer than the status quo. No handover was raised; the commission proceeded at the `medium` band.
