HANDOFF_PATH = .agents/shared/planning/sonic-team/stage-tree-retention/HANDOFF.md

# HANDOFF-v2 — stage-tree retention runner (the Emperor's 24 h rule, executable by the cleanup lane on BUILD HOSTS)

Commission (front door, 2026-12-22): make the Emperor's 2026-12-21 ruling executable — "1 day/24h retention for old source only (the last version is keep). quick delete, don't need deep check" — as `scripts/maintenance/stage_tree_retention.py`, declared in the executor-family census, tested on tmp fixtures only, documented in the stage-tree lifecycle runbook. Route STANDARD; the leader's house gate (fresh reviewer + fresh tester) runs AFTER this handoff — no reviewer/tester was spawned by this lane.

Landing facts
- Base: `a2f50962d9f9a416a191025f36cb25a9fb440e8a` = origin/latest at plan-open. (The leader's intake sha `097237f4a` had already been superseded when I fetched; the delta touched none of our surfaces, so I based on the newer tip and report the deviation here.)
- origin/latest moved AGAIN during the lane (→ `2e3c59f72`, the ba-db-grant v0.32.131 landing). Re-derived per the FINALIZE rule: `merge --no-ff origin/latest` → merge commit `31f2a63b3`, CLEAN (no conflict; `.agents/tester/PACKS.md` auto-merged, both lanes' blocks present); our nine files are byte-identical across the merge; every gate re-run on the merged tip.
- Integration branch: `sonic/stagetree-retention`. Pushed tip: `31f2a63b3` (+ the HANDOFF commit that follows it) via `git push origin sonic/stagetree-retention:latest`.
- ONE shared task worktree (leader-mandated, no per-coder trees): `/home/nea/.ens-scratch/sonic-stagetree-retention`. Coders committed pathspec-limited on the SAME branch, so NO module-branch merges were performed; the integrated tip is the merge point. Commit arrival order: docs-runbook `e24a40833` → census-declare `00a8d5e9c` → retention-script `db2aa2d08` → census-declare row stamp `9924d1554` → merge `31f2a63b3`.
- Module instances (sonic-coder): retention-script `59bc0c2f-d0cb-4e10-9d26-a890e50f02ff` · census-declare `06757124-2453-4865-86c0-d3099539dc41` · docs-runbook `c6316185-3f60-4e20-937b-b20804a72a14`. (A first retention-script spawn `5012aa66` was terminated before processing anything — it could not receive the shared-fences injection while its first turn stayed pending; re-spawned with the fences embedded.)
- df (avail on /): before worktree 45,431,042,048 → after worktree 43,682,471,936 → after merge 41,552,769,024 bytes. Fence 12,884,901,888 never approached. Main checkout `/home/nea/ensemble-src` untouched by this lane (verified: none of our nine paths appear in its status; its pre-existing 186-entry churn belongs to other lanes).

## Files touched across modules
- retention-script (`db2aa2d08`): `scripts/maintenance/stage_tree_retention.py` (NEW, 684 lines, Python 3.12 stdlib only, mode 100644); `tests/unit/scripts/maintenance/test_stage_tree_retention.py` (NEW, 16 nodes, tmp_path fixtures only).
- census-declare (`00a8d5e9c`, `9924d1554`): `scripts/upgrade/executor_family.sh` (executor_family_paths() gains the path as the LAST maintenance-block entry after `rag_health_probe.py`, before `pytest_scratch.py`; one dated commentary paragraph; exec list UNTOUCHED); `daemon/tools/upgrade_journal.py` (EXECUTOR_FAMILY_PATHS mirror gains the same path at the same position; count comment 34 → 35); `tests/unit/test_executor_family_declarations.py` (named pin `RETENTION_PY` in MAINTENANCE + NON_EXEC_MEMBERS); `test/packs/stage_tree_retention_unit_test.sh` (NEW, 100755, thin 3-leg wrapper); `.agents/tester/PACKS.md` (+1 DEVELOPER-lane registration row in a `<!-- stage-tree-retention-20261222-begin/end -->` block). `tests/test_executor_family_payload.sh` NOT edited (it pins no count; no leg needed the member named; 134/0 green with only the two list edits).
- docs-runbook (`e24a40833`): `docs/runbooks/stage-tree-lifecycle.md` (NEW §12 "BUILD-HOST RETENTION — THE 24 H RULE (2026-12-21)" before REFERENCES; one dated pointer paragraph appended to §1); `docs/runbooks/disk-stage-tree-retire.md` (5-line dated cross-reference).
- Not touched by design: `agents/maintenaver/skills-template/lane-disk-sweep.md` (skill-keeper's export), `scripts/upgrade/lib.sh` stamps (PIPELINE_SCRIPTS_REV / FLOOR unchanged — the D4-b stage-time advance moves the pin to the release commit, as in precedent fb21d535c).

## What changed
1. The runner. Default = DRY-RUN (prints the plan; deletes nothing; writes nothing — not even the archive dir). `--apply` executes. Flags `--install-root` (default /home/nea/agents-ensemble), `--repo` (default /home/nea/ensemble-src), `--archive-root` (default /home/nea/reclaim-archive), `--json`. Logic in order: (1) BUILD-HOST GATE — `<install-root>/releases/state.json` present AND a `ensemble-src-wt-stage-*` directory next to `<repo>`, else `not-a-build-host`, exit 0; (2) KEEP-SET from the journal — `current`'s tree; every release with a `staged` event NEWER than `current` (int-tuple compare; unparsable version kept); anything with source age < 24 h where source age = HEAD commit time (`git log -1 --format=%ct`), never mtime; `previous` NOT kept. A tree maps to a version by basename OR by HEAD == `<V>^{commit}` (sha attribution). `staged` events are ALSO read from `releases/journal-history/*.json` because the live journal rotates at a 64 KiB ceiling (see Known risks). (3) SKIP with reason when a process cwd is at/under the tree (/proc scan, boundary-anchored, own pid excluded, "(deleted)" dropped, unreadable counted non-blocking) or HEAD is reachable from NO ref of the canonical repo; plus fail-closed skips: age-unknown, worktree-list-failed (marks the pass incomplete), local-only tips on a standalone clone, status-failed. (4) ARCHIVE-FIRST per tree immediately before removal: every `git status --porcelain` file copied to `<archive-root>/stage-tree-purge-<YYYYMMDD>/<tree>/<relpath>`, `MANIFEST.sha256` (`<sha256>  <tree>/<relpath>`), the per-tree line in `RECEIPT.txt`; any archive failure ⇒ SKIP + non-zero rc. (5) REMOVE: containment guards re-asserted before every removal (parent == repo.parent, basename prefix, realpath != repo); registered → `git worktree remove --force`, one retry `--force --force`; non-registered standalone clone (own `.git` dir) → `shutil.rmtree` only after the local-only-tips proof; `git worktree prune --verbose` EXACTLY ONCE, apply mode only, only after ≥1 registered removal. (6) RECEIPT: one line per tree `DELETED|KEPT|SKIPPED|FAILED <name> reason= head= age_h= bytes= registered= archived=`, then `df_before= df_after= freed=`; apply mode appends to the day dir's RECEIPT.txt; `--json` emits one object. Exit 0 when the pass completed; non-zero when a step could not complete. FAIL CLOSED: `--apply` with an unparseable state.json (bad JSON / `current` missing) deletes nothing and exits non-zero; dry-run with an unparseable journal also exits non-zero.
2. The census declaration: `scripts/maintenance/` is a STRICT census (no non-shipped allow-list) — declaring the runner means it SHIPS in every release payload (dry-run default, build-host gate: nothing destructive ships by default). The daemon mirror stays byte-for-byte equal to the shell list (pinned by the payload suite §7b and the declarations test).
3. The runbook: §12 documents scope, what the rule bypasses (the Close Gate S1–S6 deep checks and the retire gate's successor-promoted proof), the keep-set, removal, dry-run vs apply, evidence location, and the relation to the ceremony close + the skill-keeper lane; existing pinned phrases untouched.
4. The pack `stage_tree_retention_unit_test` is registered (DEVELOPER-lane registration): leg 1 the 16-node runner suite, leg 2 the two executor-family declaration suites + the lifecycle-docs pin suite, leg 3 the working-tree census.

Census check (verbatim, on the pushed tip): `bash scripts/upgrade/executor_family.sh --working-tree-census /home/nea/.ens-scratch/sonic-stagetree-retention; echo rc=$?` →
```
rc=0
```
(no output before the rc line — zero offending paths).

## What is UNTESTED
- `--apply` was NEVER executed against the real host (commission fence). The DELETED / archive-first / prune paths are exercised ONLY on pytest tmp_path fixtures (16 nodes, all green).
- The real-host no-flag dry-run (read-only, run once by the retention-script coder, rc=0, wrote nothing) found NOTHING deletable: all 15 stage trees were live / staged-newer-than-live / under 24 h — so no would-delete line has ever been produced on the real host; the real-host plan's correctness for the delete path rests on the fixtures.
- `--json` was not run against the real host (one tmp-fixture node covers the shape).
- No `stage.sh` run and no D4-b stamp re-pin (forbidden in this lane): stamp coverage of the grown family at the NEXT release commit is unverified until the next stage (the stage-time advance is designed to cover it, as for fb21d535c).
- §12 of the runbook has no pin of its own; the docs-pin suite (36 nodes) covers only the older phrases.
- Non-registered standalone-clone removal (rmtree) — tmp fixtures only.
- The independent tester gate and the fresh reviewer: NOT run (the leader's).

## Known risks
- COMMIT-ORDER HAZARD on the shared branch: `00a8d5e9c` / `9924d1554` declare the runner BEFORE `db2aa2d08` adds it. Staging from an intermediate commit would fail `executor_family_install` fail-closed (declared-but-absent). Only the integrated tip is consistent — never stage from an intermediate commit of this branch.
- PRUNE vs HOUSE RULE: the commission mandates `worktree prune` once; a 2026-12-01 house rule forbids prune in reclaim lanes (silent evidence loss of foreign orphaned registrations). Implemented per the commission, narrowed to: apply mode only, only after ≥1 registered removal, `--verbose`, output recorded in the receipt. The leader may want to ratify that narrowing.
- DRY-RUN WORDING: plan lines print verdict `DELETED` for would-delete trees (the header says `mode=dry-run`). Readability hazard for an operator skimming the plan; suggested follow-up: print `WOULD-DELETE` in dry-run.
- SIDECARS NOT ARCHIVED: archive-first copies `git status --porcelain` files only (commission scope). Build-provenance sidecars under `dist/` are gitignored and are NOT archived by this rule — the ceremony lane's S6 capture owns them; a tree retired by this rule before its sidecars were captured loses them (the 2026-12-04 multipass-loss lesson).
- JOURNAL ROTATION IS LOAD-BEARING: `history_rotated` fires every few minutes on this host (64 KiB ceiling). Without the `journal-history/*.json` scan a staged-pending release's `staged` event could be rotated out of `state.json`, and its tree (if > 24 h) would be deleted. The scan is additive and conservative; a `staged` event for an ABANDONED release newer than current keeps its tree until a promote passes it — per the commission's keep-set.
- /proc LEG IS PARTIAL BY DESIGN: unreadable cwd entries (other users' processes) are counted (`unreadable_procs=N`), not blocking — per the quick-delete ruling. A privileged process with cwd inside a tree would not block removal.
- DRY-RUN COST: the receipt's `bytes=` lstat-walks every tree (~65 s for 15 × ~1.4 GB trees here). Fine for a cleanup job; do not put it on a tight timer.
- ARCHIVE DAY-DIR FORM: `stage-tree-purge-<YYYYMMDD>` (compact) — matches the two manual-pass dirs and the retire runbook's own `stage-tree-retire-<YYYYMMDD>` evidence-dir convention; the commission's `<UTC date>` is satisfied either way. Same-day passes append to one RECEIPT.txt.
- DECLARING IS SHIPPING: every release payload now carries the runner (dry-run default). Nothing invokes it on a timer yet; the cleanup skill `lane-disk-sweep` gets its matching text through the skill-keeper lane (filed separately, not edited here).
- UPSTREAM MOVEMENT: origin/latest moved twice during the lane (097237f4a → a2f50962d → 2e3c59f72). Handled by basing on the first and a clean `--no-ff` merge of the second with every gate re-run; if latest moves again before the leader's gate, the gate's tree is the pushed tip.

## How to verify
Run from a checkout of the pushed tip (here: `/home/nea/.ens-scratch/sonic-stagetree-retention`), with the main checkout's venv on PATH read-only:
```
export PATH=/home/nea/ensemble-src/.venv/bin:$PATH
bash test/packs/stage_tree_retention_unit_test.sh                 # RESULT: PASS — leg1 16 passed, leg2 89 passed, leg3 census empty
bash tests/test_executor_family_payload.sh                        # executor family payload tests: 134 passed, 0 failed / ALL PASS (~90 s)
bash scripts/upgrade/executor_family.sh --working-tree-census "$PWD"; echo rc=$?   # (no output) rc=0
python -m pytest tests/unit/scripts/maintenance/test_stage_tree_retention.py -q -p no:randomly   # 16 passed
python3.12 -m py_compile scripts/maintenance/stage_tree_retention.py && echo OK    # Python 3.12.3
python3.12 scripts/maintenance/stage_tree_retention.py --help
python3.12 scripts/maintenance/stage_tree_retention.py            # READ-ONLY dry-run on the real host (default paths). NEVER add --apply here without the leader's explicit go.
git merge-base --is-ancestor 2e3c59f72 HEAD && echo "re-derived onto origin/latest 2e3c59f72"
```
Evidence lines measured on `31f2a63b3` (the re-derived tip, before the HANDOFF commit): pack `RESULT: PASS` (16 passed in 8.04s · 89 passed in 1.38s · census NO offending path); payload `134 passed, 0 failed / ALL PASS` rc=0 in 86 s; census `rc=0` with no output; `py_compile OK` under Python 3.12.3.

## Bash-raises used
none — the longest command was the payload suite at 86–90 s under the default 600 s cap. (The plan-open explore's first attempt hit the TOOL's 300 s timeout and was retried once per the explore-retry gate: ONE logical knowledge call. Two tool-layer refusals were retried, not raised: one `git_root_unverified` guard refusal on a batch that named the not-yet-created worktree path — re-run as a plain command; one `ram/budget` style refusal reported by a coder, retried after a pause.)

## Complexity self-assessment
medium — assessed after the plan and BEFORE dispatch (one stdlib runner with a precise spec and a fail-closed journal; a two-list census declaration with an exact precedent, fb21d535c; a docs section under existing phrase pins; three disjoint file sets). No handover raised; no override.
