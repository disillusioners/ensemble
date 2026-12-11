# Bash-Refusal Typed-Hint Survey

Commission: bash-refusal-typed-hint, module M3 (survey). Base fc1a077fc. Worktree sonic/bashref-survey. READ-ONLY on source; no fixes applied.

## Scope

Surfaces swept: daemon/tools/bash.py, daemon/services/ephemeral_leak_gate.py, daemon/tools/proc_tools.py, daemon/tools/service_tools.py, daemon/services/doc_commit_service.py, daemon/services/ephemeral_bash.py. Plus cross-tree grep for refusal emitters reaching an agent through the bash/proc/service surfaces (see METHOD).

## Method

All-forms sweep (functions, classes, AND assignment-form aliases) across the whole tree, not one file:

- `grep -rn "relocate with mv" daemon/` -> 2 hits (comment + code, both ephemeral_leak_gate.py).
- `grep -rn "reset --hard" daemon/` -> 2 (one is the mass-deletion fix line at ephemeral_leak_gate.py:1162; one comment).
- `grep -rn "rm --cached" daemon/` -> 6 (ephemeral_leak_gate.py + ephemeral_bash.py).
- `grep -rn "REFUSED:" daemon/` -> only ephemeral guard refusals reach bash/proc/service (guard-unavailable arms in bash/proc/service_tools are thin wrappers of the same gate).
- `grep -rn "relocate" daemon/` -> only ephemeral_leak_gate.py:952 (tail) and ephemeral_bash.py (reconciler arms).
- `grep -rn "def .*[Rr]efus" daemon/` -> 438 across many modules; none outside the ephemeral gate emit destructive advice that reaches an agent via bash/proc/service.
- `_git_commit_guard.py` and `_systemctl_guard.py` are consumed only by the ephemeral gate (grep import sites = 1); their refusal tokens carry no mv/reset/rm advice.
- doc_commit_service.py refusals are internal REPO_UNSAFE/BRANCH_UNSAFE status tuples with no destructive advice string.

Every refusal branch in ephemeral_leak_gate.py was re-derived from source (23 branches: 4 direct `refusal_text`, 19 `_refuse`), each checked for the unconditional tail at :952 and for an explicit `fix=` line.

## Hit table (refusal branches)

Verdict key: D = destructive-on-benign, C = correct-for-its-cause, I = informational.

| # | file:line | branch / cause | exact emitted advice | verdict | remedy | code name |
|---|-----------|----------------|----------------------|---------|--------|-----------|
| 1 | ephemeral_leak_gate.py:1079 | GIT_DIR redirect to a different repo | tail: "relocate with mv, do NOT rm/discard." | D | drop the redirect; run without GIT_DIR/GIT_WORK_TREE/... | git_repository_redirected |
| 2 | ephemeral_leak_gate.py:1098 | root-unverified (repo root could not be determined) | tail | D | run inside a verified repo; surface the probe failure | git_root_unverified |
| 3 | ephemeral_leak_gate.py:1117 | manifest could not be resolved (classifier crash) | tail | D | fix manifest resolution; fail closed without mv advice | git_manifest_unresolvable |
| 4 | ephemeral_leak_gate.py:1172 | env redirect (intent.env_redirect) | tail | D | drop the env redirect | git_repository_redirected |
| 5 | ephemeral_leak_gate.py:1294 | unreadable pathspec/patch/mbox operand | tail | D | make operand readable or name it explicitly | git_path_unexpanded |
| 6 | ephemeral_leak_gate.py:1330 | manifest unreadable, anchored .agents pathspec | tail | D | restore manifest readability | git_manifest_unresolvable |
| 7 | ephemeral_leak_gate.py:1361 | git am with stdin patch body | tail | D | write the patch to a file outside .ephemeral/ first | git_patch_uninspectable |
| 8 | ephemeral_leak_gate.py:1377 | git apply with stdin patch body | tail | D | same as #7 | git_patch_uninspectable |
| 9 | ephemeral_leak_gate.py:1493 | work tree redirected to a different directory | tail | D | run with the real work tree | git_work_tree_redirected |
| 10 | ephemeral_leak_gate.py:1504 | commit intent paired with an index-mutating verb | tail | D | stage in a separate call | git_commit_paired_index_mutation |
| 11 | ephemeral_leak_gate.py:1514 | git pull refused in a project checkout | tail + fix "git fetch origin latest && git merge --no-ff origin/latest" | D | use fetch+merge explicitly | git_pull_refused |
| 12 | ephemeral_leak_gate.py:1524 | plumbing verbs (fast-import/commit-tree) | tail | D | use porcelain commit path | git_plumbing_refused |
| 13 | ephemeral_leak_gate.py:1557 | generic delta error (cannot verify index) | tail | D | surface the underlying git error | git_index_unverifiable |
| 14 | ephemeral_leak_gate.py:1610 | manifest unreadable at delta classification | tail | D | restore manifest readability | git_manifest_unresolvable |
| 15 | ephemeral_leak_gate.py:1156 | mass deletion (entire .agents tree) | fix "restore the index (git reset --hard HEAD) before committing" + tail | C | reset --hard is justified for this genuine cause | git_mass_deletion |
| 16 | ephemeral_leak_gate.py:1340 | ephemeral-class file under .agents/ in pathspec | tail + default fix "mkdir -p ... && mv ..." | C | relocate the ephemeral-class file | git_ephemeral_path |
| 17 | ephemeral_leak_gate.py:1428 | stash would commit tracked .ephemeral path | fix "git rm --cached -- <path> && git stash" + tail | C | unstage the mirror first | git_stash_tracked_mirror |
| 18 | ephemeral_leak_gate.py:1444 | stash carries untracked/ignored .ephemeral content | fix "git stash" + tail | C | do not carry untracked .ephemeral into stash | git_stash_untracked_carry |
| 19 | ephemeral_leak_gate.py:1453 | stash pathspec names .ephemeral | fix "git stash" + tail | C | drop the .ephemeral pathspec | git_ephemeral_path |
| 20 | ephemeral_leak_gate.py:1468 | force-adding an .ephemeral path | tail + default fix | C | do not force-add the mirror | git_ephemeral_path |
| 21 | ephemeral_leak_gate.py:1480 | .ephemeral path in pathspec | tail + default fix | C | remove the .ephemeral pathspec | git_ephemeral_path |
| 22 | ephemeral_leak_gate.py:1579 | .ephemeral path in commit delta | tail + default fix (index_entry form) | C | unstage/relocate the mirror | git_ephemeral_path |
| 23 | ephemeral_leak_gate.py:1592 | ephemeral-class file under .agents/ in delta | tail + default fix (index_entry form) | C | relocate the ephemeral-class file | git_ephemeral_path |

Root defect: :952 appends "relocate with mv, do NOT rm/discard." to EVERY refusal (both direct and via _refuse), including the 14 benign-cause branches above. The correct home for "mv" is `_fix_for` (:894, fix lines :906, :912-915) for genuinely relocated paths.

## Reconciler post-call notes (ephemeral_bash.py)

| arm | file:line | emitted note | verdict |
|-----|-----------|--------------|---------|
| declined relocation | ephemeral_bash.py:394-400 | "[ephemeral-declined] <path> — <reason>; relocate manually" | I (report of a failed relocation; manual mv is appropriate) |
| staged-new manual | ephemeral_bash.py:409-413 | "[ephemeral-leak] ... relocate manually: git rm --cached -- <p> && mkdir -p ... && mv <p> <mirror>" | C (genuine staged leak) |
| tracked-modified | ephemeral_bash.py:418-422 | "[ephemeral-leak] ... relocate manually: cp <p> <mirror> && git checkout -- <p>" | C (genuine tracked leak; cp precedes checkout) |

The reconciler attaches relocate advice only to ephemeral-class paths in the delta, not to benign causes; the note is gated on checkout_is_adopting and on an ephemeral-class delta. No destructive-on-benign found in the reconciler.

## CHECKED AND FOUND CLEAN

- daemon/tools/bash.py: pkill overlay refusal (line ~1508) and guard-unavailable arm (~1534) — refusal text is a containment notice, no mv/reset/rm advice. Ephemeral guard is the only refusal surface invoked.
- daemon/tools/proc_tools.py: same guard at ~2865 + pkill overlay at ~2843; no destructive advice. Guard is invoked with workdir only.
- daemon/tools/service_tools.py: guard at ~272; no destructive advice.
- daemon/services/doc_commit_service.py: REPO_UNSAFE/BRANCH_UNSAFE status tuples; no destructive advice strings.
- daemon/tools/_systemctl_guard.py, daemon/tools/_git_commit_guard.py: no destructive advice in refusal tokens; consumed only by ephemeral_leak_gate (1 import site).
- Cross-tree `grep -rn "relocate with mv"` = 2 (comment + code), both in ephemeral_leak_gate.py.
- Cross-tree `grep -rn "do NOT rm/discard"` = 2.
- Cross-tree `grep -rn "reset --hard"` = 2 (mass-deletion fix line + comment).
- All 23 refusal branches re-derived from source; 14 benign-cause branches carry the unconditional tail.

## RAM-guard leak seam (fence verification)

Verified the v0.32.49 ledger-first claim. bash lane: `_ram_register_spawn` releases the grant in its own None/raise arms (bash.py:1084, :1087, :1117) AND the lane's finally calls `_ram_lane_release(tracking_id, reservation_id)` unconditionally (bash.py:2190, :2204), releasing by reservation_id first. proc lane: same pattern (proc_tools.py:407, :410, :439, plus cleanup/orphan paths at :2077, :2476). Residual caveat: `guard.register` returns None on the absent-leader path (guard.py ~:1150) without self-releasing; it relies on the lane's finally, which does release by reservation_id. No created-and-never-released path found beyond the documented shapes; the absent-leader path is covered by the lane finally. Not fixed (out of scope).

## Recommended follow-up (for the fix commission)

Make the tail conditional: append "relocate with mv, do NOT rm/discard." only on branches whose cause is a genuine relocated-path/leak condition (the `_fix_for` home at :894, fix lines :906 and :912-915), and remove it from the 14 benign-cause branches. Optionally give each branch a typed code name from the table above so callers can branch on cause.
