# HANDOFF — close-gate-occupancy-unknown-refuse

HANDOFF_PATH = .agents/shared/planning/sonic-team/close-gate-occupancy-unknown-refuse/HANDOFF.md

Commission: make the stage-tree Close Gate's PER-REMOVAL OCCUPANCY LEG uid-scoped and
fail-closed on UNKNOWN — then, by binding addenda: the cgroup ruling, the privileged lsof
completeness lever + the per-removal gate, the process-domain normaliser split, the M9 ruling
that DELETES the ancestor-cwd clause, the M10 base integration, the M11 leg-attribution
principle, and the M12/M13 re-opened three blockers.
Base (origin/latest at plan-open): f7149382f813725f63fcd339fa36940b70b636d9
Integration branch: feature/close-gate-occupancy-unknown-refuse
Integration tip: **53fdb1f65** — **NOT landed**. NO LANDING until a FRESH reviewer and a FRESH
tester pass this tip (front door's standing order).
No tag cut, no releases/ write, no stage, no bump, no promote, no registry/DB contact.

Merge order (dependency order, each `merge --no-ff`):
  slot 1  …-m1-core            7f18f1a30 -> b26c83261
  slot 2  …-m2-tests           53c64b6d7 -> 650ba028e
  slot 3  …-m3-fix             d4f0066e4 -> 00faa4a6a
  slot 4  …-m4-fix-tests       d0bc78c85 -> 20cf47d14
  slot 5  …-m5-fix             0904009fd -> 65cc1de03
  slot 6  …-m6-addendum        db4efabd0 -> 285559ddd
  slot 7  …-m7-domain-split    bf55c987c -> 151e1849b
  slot 8  …-m8-tests-pack      5be1d13a0 -> 157294168
  slot 9  …-m9-root-predicate  7fef39064 -> 1960869e1
  slot 10 merge(origin/latest) 704886d4b + 49d92c366 -> 9bc149115   (M10)
  slot 11 …-m11-leg-attribution 99d01a3e7+fdd2a531a -> 9dcddac14   (M11)
  slot 12 …-m12-blockers-source 769e33cdf -> 8cb437db9            (M12)
  slot 13 …-m13-blockers-tests  0753ac8ce -> 7c09d1f44             (M13)
  slot 14 merge(origin/latest) 7c09d1f44 + 92abbcae1 -> 53fdb1f65  (BLOCKER 3)
  plus: 38aa0112b / 821183d1f / 704886d4b / cc5a9f624 / c4f6d1461 / ae6ee07a6 (handoff
  records), 6c5b9b5fb + the round-2 evidence commit (tester evidence, Carried B).

## Files touched across modules

### Source (m1, m3, m5, m6, m7, m9, m12)
- scripts/maintenance/disk_reclaim_eligibility.py — the occupancy vocabulary/collector/
  `evaluate_occupancy`; the cgroup ruling; the lsof leg (`LsofScan`, `parse_lsof_fpn`,
  `evaluate_lsof_occupancy`, `merge_occupancy_legs`); `normalise_process_path` +
  `path_is_within_process` (registry `normalise_path` BYTE-IDENTICAL); the ancestor-cwd clause
  DELETED at both legs; ` (deleted)` CLEAR on the cwd/fd link legs; the maps guard REACHABLE;
  (M11) every leg prefixes its own reason; (M12) the `primary is None` unrecognised=>UNKNOWN
  mapping.
- scripts/maintenance/retire_stage_trees.sh — cached scans, `occupancy=` / detail-on-stderr /
  `--json` fields, the PER-REMOVAL GATE (`REFUSE(now-occupancy-unknown)`, rc=4), the lsof
  capture (cwd + ONE global, never `+D`), the F2 stand-ins + `_spacefree` at every token site,
  (M12) the `proc:`-prefixed owner-uid reason + the pointer-copy EXCEPTION comment +
  `_lsof_run`'s OSError ERROR-capture + the `ENSEMBLE_LSOF_FIXTURE` apply-mode HARD-REFUSE
  (rc=78, a shell-boundary guard before python starts).
- docs/runbooks/stage-tree-lifecycle.md — §S4b: the leg, the ruling, the two legs + strict merge
  + the gate, the +D ban, the rc=1 distinction, the hidepid trigger, the domain split, the M9
  ruled semantics, the M11 attribution, and (M12) the repaired F1 passage + the rewritten
  current-truth paragraph.

### Tests (m2, m4, m8, m9, m11, m13) + the pack
- tests/unit/test_retire_stage_trees.py (79) · tests/unit/test_disk_reclaim_eligibility.py (209)
  · tests/unit/test_stage_tree_lifecycle_docs.py (15 — REGISTERED in PACKS.md by M13).
- test/packs/disk_auto_mgmt_seam_probes.sh — N9 ONLY (re-pinned twice); N2/N6 untouched.

### Evidence
- .agents/tester/RESULTS/sonic-close-gate-occupancy-unknown-refuse-results.md — the tester's
  evidence (round 1 committed at 6c5b9b5fb; round 2 committed with this handoff — Carried B,
  never swept).

## What changed

1. **THE PREDICATE (M9 ruling).** HELD iff a process's cwd, open fd, exe or mapped file is AT or
   BELOW the tree's REAL root. A cwd strictly above never holds. The ancestor-cwd clause is
   DELETED (constant gone, `grep -c` = 0); realpath on both sides; ` (deleted)` on a cwd/fd LINK
   is a CLEAR; a realpath failure on a non-deleted source is a NAMED leg failure => UNKNOWN.
2. **THE LEGS.** The privileged **lsof** leg (PRIMARY, all-uid; cwd + ONE global open-files
   capture, never `+D`, cached per pass, rc=1+empty-stderr = complete vs rc=1+stderr / rc>=2 /
   timeout = ERROR) and the **uid-scoped /proc** leg (FALLBACK, five legs, under the cgroup
   ruling). MERGED STRICTLY: HELD if either, UNKNOWN if either, NOT_HELD only when both are
   complete + holder-free.
3. **NORMALISER SPLIT BY DOMAIN** (M7) and **PRINCIPLE (2) ATTRIBUTION** (M11): every leg
   prefixes its OWN reason (`proc:` / `lsof:`) and the merge adds none, so all four shapes are
   attributable — `held` proc-only `proc:pids:…`, lsof-only `lsof:pids:…`, both
   `lsof:pids:…;proc:pids:…`; `unknown` `proc:…`/`lsof:…`; `not-held`
   `lsof:no-all-uid-holder;proc:no-in-scope-holder`.
4. **THE GATE (FACT 2).** `evaluate_tree` records the verdict and REFUSES NOTHING on occupancy;
   the refusal is in --apply between the fresh re-decision and `git worktree remove`:
   `REFUSE(now-occupancy-unknown) <path> reason=held:<detail>|unknown:<detail>` on STDERR, rc=4,
   tree NEVER removed — unless that tree's per-removal occupancy is COMPLETE and HOLDER-FREE.
5. **THE THREE BLOCKERS (M12/M13, front door re-open).**
   - **BLOCKER 1 — FIXED:** the executor's owner-uid failure reason is `proc:`-prefixed
     (`retire_stage_trees.sh:886`), agreeing with the core's twin; the pointer-copy UNKNOWN
     (`:1338-1342`) is an **EXPLICIT EXCEPTION** (no leg ran — the tree's git identity is
     untrusted), stated in a code comment and here.
   - **BLOCKER 2 — FIXED:** the discriminating apply-mode UNKNOWN test
     (`test_blocker2_apply_mode_unknown_occupancy_refuses_and_tree_survives`) drives an UNKNOWN
     occupancy through `--apply` and asserts rc=4, `REFUSE(now-occupancy-unknown) … reason=unknown:`,
     no `removing:` line, and the tree SURVIVING — **proven RED against a gate rewritten to
     refuse only HELD (rc=0 vs 4), GREEN after restore.** A HELD-only gate passed all 277 before;
     it cannot pass now.
   - **BLOCKER 3 — FIXED:** merged the CURRENT `origin/latest` (`92abbcae1`, re-derived by
     `git ls-remote` at merge time) `--no-ff` into the branch; zero conflicts; `MERGE_HEAD`
     absent; **ANCESTRY PROOF: `git merge-base --is-ancestor 92abbcae1 53fdb1f65` = YES**, so
     the landing is a fast-forward.
   - **Residual (a) FIXED:** `_lsof_run` catches `OSError` (spawn failure) and returns the ERROR
     capture => UNKNOWN => REFUSE (verified end-to-end on a sudo-less PATH: rc=0, no traceback,
     `lsof:lsof-refused:rc=127:spawn-failed:FileNotFoundError`).
   - **Residual (b) FIXED:** the ENV-derived fixture seam HARD-REFUSES in apply mode
     (`REFUSE(lsof-fixture-env-in-apply-mode)`, rc=78) — a shell-boundary guard that fires BEFORE
     python starts, so no apply run can be env-influenced; the env value is honored only outside
     apply; the `--lsof-fixture` ARG keeps working.
   - **Residual (c) FIXED:** the runbook's garbled F1 passage is one coherent passage; the stale
     pre-M7/pre-M9 paragraph is rewritten to the current truth with F1-era figures labelled PAST
     MEASUREMENT.
   - **Residual (d) FIXED:** this handoff's per-tree table is regenerated from the CURRENT dry
     run, in the attributed form.
   - **Optional:** the `primary is None` unrecognised=>UNKNOWN mapping landed, plus 6 union-rule
     pins (unrecognised verdict, UNKNOWN-over-NOT_HELD, both-legs-HELD, etc.).

**FINAL DRY-RUN (tip 53fdb1f65, from /tmp, real repo, NEVER --apply, rc=0).** Host-state
dependent — two runs minutes apart:
- run 1: `candidates=18 keep=3 refuse=15 retire=0`, occupancy **17 unknown / 1 held** — a
  TRANSIENT same-uid `systemctl` (pid 1262389, cgroup `/system.slice/ensemble-main.service`,
  NON-init.scope => UNKNOWN per the cgroup ruling) made the /proc leg UNKNOWN for every
  candidate. The pid exited before run 2.
- run 2: **17 not-held / 1 held** — the hold is `wt-stage-v0.32.82`
  (`lsof:pids:1263827:fd;proc:pids:1263827:maps`, BOTH legs, a true transient holder).
lsof leg complete (`pids=294 cwd-names=293 open-names=15051 elapsed_ms=1593`); `/proc` leg
`scanned=284 excluded=3 vanished=3`; per-pass ~17 s.

### PER-TREE VERDICT TABLE (run 2 — the current dry run, attributed form)
```
/home/nea/ensemble-src-wt-stage-v0.32.76   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.82   | held     | lsof:pids:1263827:fd;proc:pids:1263827:maps
/home/nea/ensemble-src-wt-stage-v0.32.83   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-iqa-stage        | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-iqa2-stage       | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-g8         | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.39   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.57   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.66   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.73   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.74   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.77   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.81   | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v03247     | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0332      | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0333      | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0335      | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v3272      | not-held | lsof:no-all-uid-holder;proc:no-in-scope-holder
```
(The 15 REFUSE verdicts in the summary are the OTHER gates — with no `--census` the ownership
gate refuses every non-keep tree: `ownership-census=unavailable(no-census-source)`.)

## What is UNTESTED

- **Blocker 1's EXECUTOR-level reason is not driven end-to-end, and CANNOT be:** the sidecar leg
  (`retire_stage_trees.sh:1269-1282`) precedes the owner-uid stat (`:1318`), so a tree whose
  parent is chmod-000 is a NON-candidate with no `occupancy-detail:` line at all — a genuine
  candidate is always readable inside, hence always stat-able. The executor branch
  (`:886`, now `proc:`-prefixed) is therefore DEFENSIVE/unreachable; it is covered by a
  core-level `tree_owner_uid` pin and by code read. Stated as a known gap, not hidden.
- **Residual (a)'s test runs against the REAL `/proc`** (dry-run, no mutation) because the lsof
  leg only spawns sudo when `proc_root == /proc`.
- **The real-host apply path** (never `--apply`, by fence); the lsof leg under a REAL root-owned
  capture end-to-end; the ` (deleted)` clears on a LIVE deleted link; the `--json` field shape
  under a REAL import failure; the maps guard on a live NUL/CR/LF pathname.
- The pack's N2/N6 (pre-existing at BASE, untouched); the full repo suite / other packs.

## Known risks

1. **THE RESIDUAL UNKNOWN CLASS — measured with pid/comm/cgroup, exactly as the front door
   asked:** same-uid NON-DUMPABLE pids OUTSIDE `init.scope` — `sudo` earlier, now `systemctl`
   (pid 1262389, `/system.slice/ensemble-main.service`). TRANSIENT, host-state dependent (run 1
   was 17 unknown; run 2 was 17 not-held minutes later). The gate is fail-closed throughout, but
   a dry run during a release/promote burst will read UNKNOWN for every candidate. The
   front door's open question: accept, exclude the class by rule, or resolve those pids
   privileged.
2. **The lsof leg keeps a REALPATH FALLBACK** (raw captured name when realpath fails) — assessed
   correct by the front door (lsof's names are kernel-resolved); the `/proc` leg takes the strict
   M9 §5 rule. Asymmetry stated in code and runbook.
3. **The ` (deleted)` CLEAR is scoped to the `/proc` cwd/fd LINK legs**; `exe`, maps, cmdline and
   both lsof dimensions keep strip-and-compare (the fail-closed side). Stated and pinned.
4. **Pre-existing, NOT fixed (out of mandate):** a NONEXISTENT `--repo` crashes with a
   `CalledProcessError` traceback (`git worktree list` with `check=True`) instead of a clean
   refusal. Cosmetic: the sudo-less reason composes as `lsof:lsof-refused:…`.
5. **Scan cost** ~17 s per pass; in --apply the fresh per-removal re-decision re-scans per
   candidate => O(candidates x scan).
6. **chmod-000 fixtures require a non-root runner**; **the pack's N2/N6 are red at BASE** (census
   fixture lacks `scope: whole-table`).
7. **No `wt.claim`/`wt.active` census row was written** — deliberate, per the registry/DB fence.
8. **Lane/tooling incidents:** a dead-at-birth coder emitting raw tool-call markup (`ea50d6d8`);
   the fleet RAM guard saturating twice and blocking this lane's bash surface (`b57e8e15`).

## How to verify

On the merged tree (tip 53fdb1f65), from a cwd that is NOT an ancestor of any candidate tree:

```bash
# 1. the three registered pytest modules
cd /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py \
  tests/unit/test_stage_tree_lifecycle_docs.py -q -p no:cacheprovider
#    expected: 303 passed (79 + 209 + 15)

# 2. the registered seam pack
bash test/packs/disk_auto_mgmt_seam_probes.sh
#    expected: 7 passed / 2 failed (N2, N6 — pre-existing at BASE), N9 GREEN

# 3. dry-run against the REAL repo — NEVER --apply — from /tmp
cd /tmp && bash /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse/scripts/maintenance/retire_stage_trees.sh \
  --repo /home/nea/ensemble-src
#    expected: candidates=18 keep=3 refuse=15 retire=0; occupancy not-held (or unknown if a
#              transient same-uid sudo/systemctl is alive); the clearance reads
#              lsof:no-all-uid-holder;proc:no-in-scope-holder

# 4. the per-tree table
grep '^occupancy-detail:' <stderr> | sed 's/^occupancy-detail: //'

# 5. blocker 1 + the pointer-copy exception
grep -n 'proc:{owner_error' scripts/maintenance/retire_stage_trees.sh          # :886
grep -n 'EXPLICIT EXCEPTION' scripts/maintenance/retire_stage_trees.sh         # :1338

# 6. the env-fixture guard
ENSEMBLE_LSOF_FIXTURE=/dev/null bash scripts/maintenance/retire_stage_trees.sh --apply --repo <synthetic> ; echo rc=$?
#    expected: rc=78 + REFUSE(lsof-fixture-env-in-apply-mode) — NEVER run this against the real repo
```

## Bash-raises used

none — no bash raise was consumed. For the record: the fleet RAM guard refused ~15 short
commands across three saturation windows (anomaly `b57e8e15`); the bash tool's own guard refused
several commands (an unexpanded `$WT` in a git path; a commit paired with an index-mutating
verb), all re-issued in the compliant form. Long runs went to `proc`, never to a raise.

## Complexity self-assessment

**medium** — as assessed at §2.5, unchanged. The commission grew by six binding addenda and one
re-open (three blockers) but each was a contract-pinned change inside the same two
safety-critical files plus their tests; no DB/schema/release surface; every failure direction is
fail-closed. What kept it out of `high`: a pinned contract before every dispatch, a registered
suite that mutation-proves each change (M13 proved the blocker-2 test RED against a HELD-only
gate), and the fact that the remaining consequences (the transient non-dumpable class, the lsof
realpath asymmetry, the `(deleted)` scoping) are RULING questions the front door resolves — not
complexity. NOT landed by order: that is a gate decision, not a complexity verdict.
