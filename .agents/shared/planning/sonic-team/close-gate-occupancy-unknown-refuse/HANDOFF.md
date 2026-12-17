# HANDOFF — close-gate-occupancy-unknown-refuse

HANDOFF_PATH = .agents/shared/planning/sonic-team/close-gate-occupancy-unknown-refuse/HANDOFF.md

Commission: make the stage-tree Close Gate's PER-REMOVAL OCCUPANCY LEG uid-scoped and
fail-closed on UNKNOWN — then, by four binding addenda: the cgroup ruling, the privileged lsof
completeness lever + the per-removal gate, the process-domain normaliser split, and the M9
ruling that DELETES the ancestor-cwd clause.
Base (origin/latest at plan-open): f7149382f813725f63fcd339fa36940b70b636d9
Integration branch: feature/close-gate-occupancy-unknown-refuse
Integration tip: **9dcddac14** — the MERGED tip: `9bc149115` (M10: `merge --no-ff
origin/latest` 49d92c366, the qna-angular-spa landing — 52 files, +11773/-134, ZERO overlap
with this lane's 8 files, all byte-identical; MERGE_HEAD absent, tree clean, zero conflicts)
plus the M11 leg-attribution merge. Because the merge commit carries latest as a parent, the
landing remains a fast-forward. **NOT landed** — per the standing order: NO LANDING until a
FRESH reviewer and a FRESH tester pass THIS tip (9dcddac14).
No tag cut, no releases/ write, no stage, no bump, no promote, no registry/DB contact.

Merge order (dependency order, each `merge --no-ff`):
  slot 1  …-m1-core          7f18f1a30 -> b26c83261
  slot 2  …-m2-tests         53c64b6d7 -> 650ba028e
  slot 3  …-m3-fix           d4f0066e4 -> 00faa4a6a   (cgroup ruling + F1/F2/F3)
  slot 4  …-m4-fix-tests     d0bc78c85 -> 20cf47d14
  slot 5  …-m5-fix           0904009fd -> 65cc1de03   (space-free F2 token + pack capture hygiene)
  slot 6  …-m6-addendum      db4efabd0 -> 285559ddd   (per-removal gate + privileged lsof leg)
  slot 7  …-m7-domain-split  bf55c987c -> 151e1849b   (process-domain normaliser)
  slot 8  …-m8-tests-pack    5be1d13a0 -> 157294168
  slot 9  …-m9-root-predicate 7fef39064 -> 1960869e1  (ancestor-cwd clause DELETED + ruled semantics)
  slot 10 merge(origin/latest) 704886d4b + 49d92c366 -> 9bc149115 (M10: the moved base, --no-ff)
  slot 11 …-m11-leg-attribution 99d01a3e7+fdd2a531a -> 9dcddac14 (M11: principle (2) — every verdict names its legs)
  plus: 38aa0112b (handoff v1), 6c5b9b5fb (tester evidence — Carried B, committed deliberately).

## Files touched across modules

### Source (m1, m3, m5, m6, m7, m9)
- scripts/maintenance/disk_reclaim_eligibility.py — occupancy vocabulary/collector/
  `evaluate_occupancy`; the cgroup ruling; the lsof leg (`LsofScan`, `parse_lsof_fpn`,
  `evaluate_lsof_occupancy`, `merge_occupancy_legs`); `normalise_process_path` +
  `path_is_within_process` (registry `normalise_path` BYTE-IDENTICAL); and (m9) the ancestor-cwd
  clause DELETED at both legs, the tree realpath'd once per decision, every source realpath'd
  before comparison, ` (deleted)` = CLEAR on the cwd/fd link legs, realpath failure => a NAMED
  UNKNOWN leg, and the maps guard made REACHABLE.
- scripts/maintenance/retire_stage_trees.sh — cached scans, `occupancy=` / detail-on-stderr /
  `--json` fields, the PER-REMOVAL GATE (`REFUSE(now-occupancy-unknown)`, rc=4), the lsof
  capture (cwd + ONE global, never `+D`), the F2 stand-ins + `_spacefree` at BOTH token sites.
- docs/runbooks/stage-tree-lifecycle.md — §S4b: the leg, the ruling, the two legs + strict merge
  + the gate, the +D ban, the rc=1 distinction, the hidepid trigger, the domain split, the M9
  ruled semantics and both stated asymmetries.

### Tests (m2, m4, m8, m9) + the pack
- tests/unit/test_retire_stage_trees.py · tests/unit/test_disk_reclaim_eligibility.py
  (both registered packs) — 277 tests at the tip.
- test/packs/disk_auto_mgmt_seam_probes.sh — N9 ONLY (re-pinned twice); N2/N6 untouched.

### Evidence
- .agents/tester/RESULTS/sonic-close-gate-occupancy-unknown-refuse-results.md — the round-1
  TEST: PASS record for tip 38aa0112b (Carried B: committed deliberately, never swept).

## What changed

The removal decision is a **per-removal occupancy gate** over **two merged legs**, with the
**M9-ruled predicate**:

1. **THE PREDICATE (M9 ruling).** A tree is HELD iff (a) some process's cwd is AT or BELOW the
   tree's REAL root, or (b) some open fd / exe / mapped file resolves AT or BELOW it. A cwd
   STRICTLY ABOVE the tree root (`/`, `/home`, `/home/nea`, the worktrees' parent) NEVER holds
   it. **The ancestor-cwd clause is DELETED at BOTH legs** and `OCCUPANCY_ANCESTOR_CWD_HOLDS`
   is gone — the original commission's wording was degenerate and is not approximated by any
   special case. Realpath on BOTH sides (the tree once per decision, every source before
   comparison — a symlink into the tree holds). ` (deleted)` on a cwd/fd LINK is a CLEAR
   (neither a hold nor an UNKNOWN). A realpath failure on a non-deleted source is a NAMED leg
   failure => UNKNOWN => REFUSE.
2. **THE LEGS.** (i) The privileged **lsof** leg — PRIMARY, ALL-UID: cwd via
   `sudo -n lsof -a -d cwd -Fpn`, open files via ONE global `sudo -n lsof -Fpn` parsed in
   Python (**never `+D`**), ONE cached capture per pass, rc=1+EMPTY stderr = complete vs
   rc=1+stderr / rc>=2 / timeout = ERROR => UNKNOWN. (ii) The **uid-scoped /proc** leg —
   FALLBACK, owner-uid only, five legs, under the **cgroup ruling** (unreadable same-uid pid is
   OUT OF SCOPE only when EVERY hierarchy line resolves under
   `user.slice/user-<uid>.slice/user@<uid>.service/init.scope`).
3. **MERGE IS STRICT.** HELD if either leg finds a holder; UNKNOWN if either is incomplete;
   NOT_HELD only when both are COMPLETE and holder-free.
4. **NORMALISER SPLIT BY DOMAIN.** `normalise_path` (registry) byte-identical and still refuses
   interior whitespace; `normalise_process_path` refuses ONLY NUL/CR/newline and is used for
   every occupancy leg, the tree side. F1's fail-closed guard preserved, narrowed to real
   refusals — and the maps leg's guard is now REACHABLE (raw NUL/CR/LF pre-check before
   resolution, which also turns a latent `ValueError` crash into a named leg error).
5. **THE GATE (FACT 2).** `evaluate_tree` records the verdict and REFUSES NOTHING on occupancy
   (the census is permanently partial here). The refusal is in --apply between the fresh
   re-decision and `git worktree remove`: `REFUSE(now-occupancy-unknown) <path>
   reason=held:<detail>|unknown:<detail>` on STDERR, rc=4, tree NEVER removed — unless that
   tree's per-removal occupancy is COMPLETE and HOLDER-FREE.
6. **RECEIPTS ARE SPACE-FREE.** `ownership=unavailable(vocabulary-import-failed:…)` now
   sanitises `VOCAB_ERR` (the `VOCAB_ERR` VALUE itself is unchanged; `--json` keeps the
   human-readable shape).
7. **PRINCIPLE (2) — EVERY VERDICT NAMES ITS LEG(S)** (M11). Each leg prefixes its OWN reason at
   its construction site (`proc:` / `lsof:`) and the strict merge no longer adds one, so a
   single-leg verdict is attributable instead of averaged away:
   `held` proc-only `proc:pids:…` · lsof-only `lsof:pids:…` · both `lsof:pids:…;proc:pids:…`;
   `unknown` `proc:…` / `lsof:…`; `not-held` `lsof:no-all-uid-holder;proc:no-in-scope-holder`
   (verified on the real host). Every reason stays SPACE-FREE.
8. **NOTHING WEAKENED.** D7 `held=` leg, proc tri-state, every existing refusal, the pointer-copy
   guard, `git worktree remove`-only, the `--proc-root` seam, the cgroup ruling's narrowness, F2,
   F3 and stdout byte-identity all stand.

**FINAL DRY-RUN (tip 1960869e1, from /tmp, real repo, NEVER --apply, rc=0):**
`candidates=17 keep=2 refuse=15 retire=0` · occupancy **17 not-held / 0 held / 0 unknown**
(run 2) · run 1 (6 min earlier) was **16 not-held / 1 held** — the hold was a TRUE holder on
`wt-stage-v0.32.82` (`lsof:pids:1027512:fd;proc:pids:1027512:maps`), a transient process that
had exited by run 2. lsof leg **complete** (`pids=295 cwd-names=294 open-names=15703
elapsed_ms=1427`) · `/proc` leg `scanned=298 excluded=3 vanished=0` · per-pass ~17 s.
**The 249-pid ancestor-cwd class is GONE** (0 ancestor-cwd legs; the clause no longer exists).

### PER-TREE VERDICT TABLE (the front door's required deliverable — run 2)
```
/home/nea/ensemble-src-wt-stage-v0.32.76   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.82   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-iqa-stage        | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-iqa2-stage       | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-g8         | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.39   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.57   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.66   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.73   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.74   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.77   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0.32.81   | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v03247     | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0332      | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0333      | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v0335      | not-held | no-in-scope-holder
/home/nea/ensemble-src-wt-stage-v3272      | not-held | no-in-scope-holder
```
(The 15 REFUSE verdicts in the summary are the OTHER gates — with no `--census` the ownership
gate refuses every non-keep tree: `ownership-census=unavailable(no-census-source)`. Occupancy
refuses nothing in a dry run by design.)

## What is UNTESTED

- **The real-host apply path** (never `--apply`, by fence) — the per-removal gate is proven only
  on synthetic fixtures and the `--lsof-fixture` seam.
- **The lsof leg under a REAL root-owned capture, end-to-end** — asserted only via the fallback
  unit test, not on a root-owned name.
- **The ` (deleted)` cwd/fd clears on a LIVE deleted link** — proven on synthetic /proc fixtures.
- **The `--json` field shape under a REAL import failure** (the receipt token is proven).
- The maps leg's guard on a live NUL/CR/LF pathname (synthetic only).
- The pack's N2/N6 (pre-existing at BASE, untouched); the full repo suite / other packs; the
  real-install copy of the core.

## Known risks

1. **FLAGGED FOR THE FRONT DOOR — the lsof leg keeps a REALPATH FALLBACK, an ASYMMETRY vs M9 §5.**
   Applying §5 (realpath failure ⇒ UNKNOWN ⇒ REFUSE) to the ALL-UID lsof leg made the PRIMARY
   leg **17× unknown on this host** (3830 `lsof-fd:realpath-failed:PermissionError` — names the
   unprivileged process cannot realpath), which would refuse every retirement. M9 therefore kept
   the lsof leg comparing the RAW captured name when realpath fails, while the `/proc` leg takes
   the strict rule. Stated in code, runbook §S4b and the module report. **A ruling is needed**:
   accept the asymmetry, or make the lsof leg strict (and inert), or resolve those names
   privileged (e.g. via the same sudo channel).
2. **The ` (deleted)` CLEAR is scoped LITERALLY to the cwd/fd LINK legs**; `exe`, the maps
   pathname, cmdline tokens and BOTH lsof dimensions keep strip-and-compare (a deleted name
   whose stripped path lies in the tree still HOLDS — the fail-closed side). Pinned by
   `test_a_deleted_exe_keeps_the_strip_and_compare_behaviour`. The front door may want to rule.
3. **A dry run is host-state-dependent** — a genuine transient holder (a pytest interpreter, a
   lane shell) flips one candidate to `held` for that pass. That is CORRECT behaviour, not a
   defect, but it means a single dry run is not a stable snapshot.
4. **`_resolve_hold_path` is kept as a documented thin adapter with no in-repo caller** (M9).
5. **The runbook's historical "17× unknown" figures (§S4b) describe pre-M9 runs** and were left
   as provenance, not rewritten.
6. **Scan cost** ~17 s per pass (lsof ~1.4-1.8 s); in --apply the fresh per-removal re-decision
   re-scans per candidate ⇒ O(candidates × scan).
7. **chmod-000 fixtures require a non-root runner**; **the pack's N2/N6 are red at BASE**
   (census fixture lacks `scope: whole-table`).
8. **No `wt.claim`/`wt.active` census row was written** — deliberate, per the registry/DB fence.
9. **Lane/tooling incidents:** a dead-at-birth coder emitting raw tool-call markup (`ea50d6d8`);
   the fleet RAM guard saturating twice and blocking this lane's bash surface (`b57e8e15`).

## How to verify

On the merged tree (tip 1960869e1), from a cwd that is NOT an ancestor of any candidate tree:

```bash
# 1. both registered pytest modules
cd /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse
/home/nea/ensemble-src/.venv/bin/python -m pytest \
  tests/unit/test_retire_stage_trees.py tests/unit/test_disk_reclaim_eligibility.py \
  -q -p no:cacheprovider
#    expected: 277 passed (202 + 75)

# 2. the registered seam pack (sandbox-only)
bash test/packs/disk_auto_mgmt_seam_probes.sh
#    expected: 7 passed / 2 failed (N2, N6 — pre-existing at BASE), N9 GREEN

# 3. dry-run against the REAL repo — NEVER --apply — from /tmp
cd /tmp && bash /home/nea/ensemble-src-wt-close-gate-occupancy-unknown-refuse/scripts/maintenance/retire_stage_trees.sh \
  --repo /home/nea/ensemble-src
#    expected: candidates=17 keep=2 refuse=15 retire=0, occupancy=not-held x17,
#              stderr `lsof-census telemetry: state=complete(...)`

# 4. the per-tree table
grep '^occupancy-detail:' <stderr> | sed 's/^occupancy-detail: //'

# 5. the M9 predicate (AT holds, BELOW holds, ABOVE never holds, `/` never holds)
python3 -c "import sys; sys.path.insert(0,'scripts/maintenance'); import disk_reclaim_eligibility as d; \
t='/home/nea/ensemble-src-wt-x'; \
print(d.path_is_within_process(t,t), d.path_is_within_process(t+'/sub',t), d.path_is_within_process('/home/nea',t), d.path_is_within_process('/',t))"
#    expected: True True False False

# 6. the clause is gone
grep -c "OCCUPANCY_ANCESTOR_CWD_HOLDS" scripts/maintenance/disk_reclaim_eligibility.py   # 0
```

## Bash-raises used

none — no bash raise was consumed. For the record: the fleet RAM guard refused ~15 short
commands across three saturation windows (anomaly `b57e8e15`); the bash tool's own guard refused
two commands (an unexpanded `$WT` in a git path; a commit paired with an index-mutating verb),
both re-issued in the compliant form. Long runs went to `proc`, never to a raise.

## Complexity self-assessment

**medium** — as assessed at §2.5, unchanged. The commission grew by four binding addenda (cgroup
ruling, lsof lever + per-removal gate, normaliser domain split, M9 predicate deletion) but each
was a contract-pinned change inside the same two safety-critical files plus their tests; no
DB/schema/release surface; every failure direction is fail-closed. What kept it out of `high`: a
pinned contract before every dispatch, a registered suite that mutation-proves each change
(M9: 10 fail / 6 pass of the rule class against the pre-M9 source), and the fact that the
remaining consequences (the lsof realpath asymmetry, the `(deleted)` scoping) are RULING
questions the front door resolves — not complexity. NOT landed by order: that is a gate decision,
not a complexity verdict.
