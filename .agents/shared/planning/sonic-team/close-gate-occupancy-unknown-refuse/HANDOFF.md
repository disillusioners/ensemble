# HANDOFF — close-gate-occupancy-unknown-refuse

HANDOFF_PATH = .agents/shared/planning/sonic-team/close-gate-occupancy-unknown-refuse/HANDOFF.md

Commission: make the stage-tree Close Gate's PER-REMOVAL OCCUPANCY LEG uid-scoped and
fail-closed on UNKNOWN (a tree must never be removed behind an incomplete holder scan).
Base (origin/latest at plan-open): f7149382f813725f63fcd339fa36940b70b636d9
Integration branch: feature/close-gate-occupancy-unknown-refuse
Integration tip: 650ba028e — **NOT landed** (origin/latest is still f7149382f). See
"Known risks" #1 and the report: the house gate had not run when this handoff was authored,
and the change carries a ruling-level operational finding.
No tag cut, no releases/ write, no stage, no bump, no promote, no registry/DB contact.

Merge order (dependency order, each `merge --no-ff`):
  slot 1  feature/close-gate-occupancy-unknown-refuse-m1-core   @ 7f18f1a30 -> b26c83261
  slot 2  feature/close-gate-occupancy-unknown-refuse-m2-tests  @ 53c64b6d7 -> 650ba028e

## Files touched across modules

### m1-core — feature/close-gate-occupancy-unknown-refuse-m1-core @ 7f18f1a30
- scripts/maintenance/disk_reclaim_eligibility.py (+661) — the canonical core: a NEW
  owner-uid-scoped occupancy vocabulary and collector (`OCCUPANCY_HELD/NOT_HELD/UNKNOWN`,
  `OCCUPANCY_ANCESTOR_CWD_HOLDS`, `tree_owner_uid`, `collect_occupancy_scan`,
  `evaluate_occupancy`, `OccupancyPidRow/Scan/Decision`). `read_process_table()` is UNCHANGED
  (other callers keep their semantics).
- scripts/maintenance/retire_stage_trees.sh (+153 / -2) — the executor: one cached
  uid-scoped scan per decision pass, `occupancy=`/`occupancy_reason=`/`occupancy_pids` on the
  record (text + --json), `occupancy-held(...)`/`occupancy-unknown(...)` refusal tokens,
  apply-mode `REFUSE(occupancy-unknown) <path> reason=...` on STDERR, volatile counters on
  STDERR only (stdout byte-identity preserved).
- docs/runbooks/stage-tree-lifecycle.md (+63) — new §S4b: the leg in full, the other-uid rule,
  and the measured host state.

### m2-tests — feature/close-gate-occupancy-unknown-refuse-m2-tests @ 53c64b6d7
- tests/unit/test_retire_stage_trees.py (+414 / -10) — the registered pack
  `retire_stage_trees`; 10 executor-seam cases + the re-pinned ruling test; the fixture
  builder `write_proc_entry` now models `status`/`fd/`/`maps`/cmdline tokens.
- tests/unit/test_disk_reclaim_eligibility.py (+247) — the registered pack
  `disk_reclaim_eligibility`; 12 core-level cases.

### integration (this lane)
- .agents/shared/planning/sonic-team/close-gate-occupancy-unknown-refuse/HANDOFF.md (this file)
- M1-BRIEF.md / M2-BRIEF.md — UNTRACKED dispatch briefs, deleted at close (not committed).

## What changed

The per-removal occupancy question ("is a live process standing in this tree?") is now asked
**uid-scoped** and **fails closed**:

1. **Scope** is the TREE OWNER's uid (`os.stat(tree).st_uid`; a failed stat is UNKNOWN). A pid
   is in scope only when its uid equals the owner's. A pid's uid is read from
   `/proc/<pid>/status` `Uid:` (real uid); the pid-dir owner is a fallback ONLY when `status`
   is absent; an unreadable `status` (or neither source) makes the pid's scope UNKNOWN.
   **Other-uid processes are out of scope by construction** — stated in a code comment in both
   files and in the runbook §S4b.
2. **Legs** per in-scope pid: `cwd`, `exe`, EVERY `/proc/<pid>/fd/*` link, the `maps` file
   (6th field, `maxsplit=5`) and `cmdline` (absolute-path tokens only). Paths are resolved with
   `realpath` AFTER stripping a trailing `" (deleted)"`. The `exe`/`fd`/`maps`/`cmdline` legs
   close the ENSEMBLE-49 blind spot (a tree-local interpreter is nobody's cwd).
3. **HELD** iff a resolved hold source lies within the tree, OR (the **ancestor-cwd clause**,
   the named constant `OCCUPANCY_ANCESTOR_CWD_HOLDS`) the tree lies within a process's cwd.
   The scanner's own process tree (self, direct children, ancestors) is excluded.
4. **UNKNOWN** iff any in-scope leg cannot be read for a reason other than "the entry is gone"
   (ENOENT is a mid-scan race: counted as vanished, telemetry only), or a uid is
   undeterminable, or the owner stat fails, or the scan itself errors.
5. **UNKNOWN ⇒ REFUSE** — in dry-run AND in apply. Dry-run prints the per-tree verdict and the
   reason (`occupancy=<verdict> occupancy_reason=<detail>`); in apply the fresh per-removal
   re-decision prints `REFUSE(occupancy-unknown) <path> reason=<detail>` on STDERR and the tree
   is NEVER removed. An unrecognised verdict value is refused as
   `occupancy-unknown(unrecognised-verdict:...)` — fail-closed against future drift.

**Nothing was weakened.** The D7 unscoped `held=` leg, the proc tri-state
(complete/partial/unavailable), every existing refusal reason, the D4/unpushed/dirty/ownership/
successor legs, the pointer-copy guard, `git worktree remove`-only, and the `--proc-root` test
seam are unchanged. The new leg is ADDITIONAL and the stricter of the two decides a removal.

**Measured on this host (dry-run from `/tmp`, real repo, NO `--apply`, merged tree):**
`candidates=17 keep=2 refuse=15 retire=0`; `occupancy=unknown` on ALL 17; the scan costs
~17 s per pass. The same dry-run at BASE also prints `retire=0` — but for a DIFFERENT reason:
with no `--census` the ownership gate refuses every non-keep tree
(`ownership-census=unavailable(no-census-source)`), so a no-census run CANNOT isolate the new
leg's marginal effect. What is certain: the occupancy verdict is `unknown` for every candidate,
so any tree whose other axes would permit retirement is refused while the two non-dumpable pids
live (Known risks #1).

## What is UNTESTED

- **The real-host HOLD paths.** `occupancy=held` was never observed on the real host (0 of 17);
  the cwd/fd/maps/cmdline/ancestor-cwd HOLD paths are proven only on synthetic fixtures.
- **The real-host apply path.** Never exercised — by fence, `--apply` was never run against the
  real repo/host. The apply-mode refusal is proven only against a synthetic fixture repo
  (`test_apply_refuses_an_unknown_occupancy_and_the_tree_survives`).
- **The occupancy leg's marginal effect under a real census.** Not measured: a no-census dry-run
  refuses everything at base too. Measuring it needs a whole-table census file (a read of the
  remote registry), which this lane did not touch.
- **The registered seam pack `test/packs/disk_auto_mgmt_seam_probes.sh`.** N2/N6/N9 are RED at
  BASE and at the merged tip — identical (6 passed / 3 failed both sides, per the M2 module's
  read-only run from a sibling worktree). Pre-existing, NOT caused by this work; not fixed here
  (out of scope). N9 in particular expects an unreadable `/proc` entry to REFUSE with the
  literal token `unknown-held`; the D7 partial ruling stopped it refusing at base, and this
  change restores the REFUSAL but names it `occupancy-unknown(...)` — the node needs a one-line
  re-pin by the pack's owner.
- **The full repo suite and other packs** were not run (only the two registered pytest modules).
- **A privileged read of non-dumpable pids** — the remedy for Known risks #1 — is neither
  implemented nor tested (it is a ruling, not an implementation change).
- **The real-install copy of the core** (release payload) is not exercised here.

## Known risks

1. **OPERATIONAL (ruling needed): the leg is INERT on this host.** uid-scoping collapses the
   blind set from 253 unscoped unreadable entries to **2 in-scope** ones — `2327019`
   (`systemd --user`) and `2327020` (`(sd-pam)`), both uid 1000 but **non-dumpable**, so their
   `cwd`/`exe`/`fd`/`maps` are `PermissionError` even though their `status` is readable. Under
   §4 that makes EVERY candidate `occupancy=unknown` ⇒ REFUSE ⇒ `retire=0` while those two
   processes live — the reclaim lane is blocked on a host at 91% disk. The brief's premise
   ("uid-scoping makes the scan COMPLETE") is falsified by non-dumpable processes. The
   house-consistent remedy is the EXISTING two-role split — run the **read** leg privileged so
   non-dumpable pids are inspectable — rather than weakening UNKNOWN⇒refuse. A narrower named
   exclusion, or accepting the inertness, are the alternatives. **This is a ruling, not a code
   defect: the leg is implemented literally and the refusal is the safe direction.** The
   ancestor-cwd clause did NOT fire on this host (no in-scope cwd covers a candidate tree).
2. **`occupancy_reason` is up to 1551 chars** on the text line (one entry per failing fd of the
   two blind pids). It is space-free by construction (the receipt parser splits on whitespace),
   but the evidence should collapse to the distinct pids + a leg count. Not fixed.
3. **Scan cost.** ~17 s per dry-run pass (fd+maps over ~68 in-scope pids). In `--apply` the
   fresh per-removal re-decision re-scans PER CANDIDATE ⇒ O(candidates × scan) — 17 candidates
   ≈ 5 min, which can exceed the house 600 s bash rule and needs `proc`/an explicit raise.
4. **A dead-at-birth coder on m2-tests.** The first `m2-tests` instance emitted raw tool-call
   markup as text and completed with ZERO work (no branch, files untouched); replaced once with
   a clean context. Anomaly `ea50d6d8` (cluster `8e49e029`). Lesson: a turn like that looks like
   progress on the report channel — the repo state is the only trustworthy witness.
5. **chmod-000 fixtures require a non-root runner** (root ignores the mode); no root-guard skip
   was added, matching the file's existing idiom.
6. **The apply-mode test's mechanism** relies on git listing worktrees by path (the carrier is
   removed before the survivor, which is what makes the fresh scan fail). The order is asserted
   in-test, so a git ordering change fails loudly rather than silently.
7. **The m2-tests fixture boundary:** the OLDER uid-unscoped D7 cwd census still names an
   other-uid pid in a fake `/proc` fixture (`held=pids:42407`). Not a live defect (on a real
   host another uid's cwd is unreadable, so the old leg degrades to a loud
   `held=unknown(census-partial)`), but the new leg's uid scope is only visible where the old
   leg is blind. Reported by the coder as anomaly `6a9f07c8`.
8. **No `wt.claim`/`wt.active` census row was written for this lane's worktree** — the
   commission's hard fence forbids registry/DB contact, so this deviates deliberately from the
   usual census-row duty. The tree's lifecycle is reported here instead.

## How to verify

On the merged tree (tip 650ba028e), from a cwd that is NOT an ancestor of any candidate tree:

```bash
# 1. the two registered pytest modules (gate-verifiable packs)
cd /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py \
  -q -p no:cacheprovider
#    expected: 174 passed (56 + 118)

# 2. dry-run against the REAL repo — NEVER --apply — from /tmp
cd /tmp && bash /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse/scripts/maintenance/retire_stage_trees.sh \
  --repo /home/nea/ensemble-src
#    expected: candidates=17 keep=2 refuse=15 retire=0, occupancy=unknown on all 17,
#              stderr `occupancy-census telemetry: uid=1000:scanned=...;excluded=...`

# 3. the leg's tokens are on the record
#    grep -o 'occupancy=[a-z-]*' <dry-run stdout> | sort | uniq -c
#    grep -o 'occupancy_reason=[^ ]*' <dry-run stdout> | head -1

# 4. mutation check (the tests are load-bearing): restore the two source files to base and
#    re-run step 1 — expected 23 failed / 151 passed; then restore with
#    git checkout HEAD -- scripts/maintenance/retire_stage_trees.sh scripts/maintenance/disk_reclaim_eligibility.py
```

## Bash-raises used

none — no bash raise was consumed. Notes for the record: the fleet RAM guard refused ~10 short
commands transiently (`budget-reservation-saturated`) and every retry succeeded; one command
was refused by the bash tool's own guard for an unexpanded `$WT` variable in a git path
(re-issued with a literal path); the 50 s pytest run went to `proc` (`proc-14efc271`), not to a
blocking bash call and not to a raise.

## Complexity self-assessment

**medium** — as assessed at §2.5 (explore → plan → verdict → dispatch), and unchanged by the
implementation. No handover was raised and no override applies. The band came from the plan:
two coupled safety-critical files (a 1113-line executor and a 2210-line decision core), a
fail-open→fail-closed flip on a destructive operation, 46 pre-existing pinned tests plus a
registered seam pack, and a semantic that interacts with the 2026-12-15 D7 partial-census
ruling. What kept it OUT of `high`: no DB/schema/release surface, a contract pinned before
dispatch, a failure direction that is fail-closed, and a test module that mutation-proves the
change. The operational consequence in "Known risks" #1 is a RULING question, not complexity —
but it is the reason this tip is not landed.
