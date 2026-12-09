# Approver Tracking — portability-seam-map

Plan: Portability Seam Map — agents-ensemble
  .agents/shared/planning/portability-seam-map/seam-map.md (1620 L)
  .agents/shared/planning/portability-seam-map/inventories.md (837 L, evidence appendix)
Tree: /home/nea/ensemble-src-wt-portability-seam-map @ db0c61521dd5e889d5449f7710cd5fb3ff1adc0a (= origin/latest v0.32.39)
Mode: Plan Approval — 3 section-parallel workers, plan-approval each (large-plan exception; fan-in todo_graph w-classes-adapters / w-stability-deploy / w-decisions-evidence)
State: IN_PROGRESS — next iteration 002
Last Verdict: REJECTED (iteration 001, 2026-12-08) — 10 blocking, 20+ non-blocking notes

Pointer note: `active.md` was NOT overwritten. Its single slot currently carries an unrelated
ESCALATED commission (liveness-instrument-truth 003) and this worktree is read-only by
commission. This file is the iteration record for this slug; a second pass must read it here.

## Iteration 001 — REJECTED

Workers (fresh, cold context, one skill each):
  W1 ecfdac5b-60a0-434b-9ec1-28ed8780481b  §3 / §4 B1–B9 / §5   -> REJECTED (9 blocking)
  W2 7012bf65-3b66-41ab-b244-82e6886227bd  §2 / §6               -> REJECTED (1 blocking)
  W3 8f6b5e40-d893-445b-928c-285c1fdd6c25  §7 / §8 / §9 / §10    -> APPROVED (0 blocking; 3 receipt notes)

### Blocking issues (aggregated, deduped)
B1  §1 :108 vs §3.1 :368-394 — class-A headline (753/818 files, 507,124/628,405 LOC, 80.7%) contradicts
    §3.1's own published rule (50 files / 86,317 / 13.73% hit => 86.27% clean) and the true total 628,477.
B2  §3.1 :396-403 — three truncated/interleaved paragraphs (missing subjects; :403 ends mid-sentence);
    intact text exists only in inventories.md "Census method — PUBLISHED" :552-650.
B3  §3.2/§3.4 — five receipts name non-existent paths (content resolves at the corrected paths, same lines):
    daemon/services/doc_write.py:218 -> daemon/tools/doc_write.py:218;
    daemon/services/comment_edit.py:216 -> daemon/tools/comment_edit.py:216;
    daemon/services/sync_runner.py:1637,1652 -> daemon/plugin_subsystem/sync_runner.py;
    daemon/services/checkpoint_adapter.py:... -> daemon/checkpoint_adapter.py;
    daemon/models/pok.py:303-304,539-540 -> daemon/repositories/pok/models.py.
B4  §4 B7 "Other containment sites" — daemon/tools/filesystem.py:209-210 cited for os.path.commonpath;
    grep => 0 hits (:209-210 is a docstring JSON example). Real component-aware sites:
    daemon/tools/doc_write.py:147-149, daemon/tools/comment_edit.py:153.
B5  §4 B6 — scripts/protection/ensemble-prod does not exist; the file is ensemble-promote (:101, :129-130).
    (Same defect independently found by W3.)
B6  §4 B2 :551-553 + §0 front-door quote — branch receipts at fix/ram-guard-tool-level:70600d6ac off by 3-6
    lines: macOS RLIMIT_AS parent enforcement :61-62 (cited :55-59 = Linux bullet); Windows Job Object
    :63-64 (cited :60-62); no-Delegate/MemoryMax fence :58-60 (cited :53-56); deployment-privilege passage
    :49-52 + :66-68.
B7  §5 :984-986 + its own table :990-1015 + §1 — shebang census wrong in 3 of 4 buckets: stated
    18 bash / 2 env-bash / 1 sh / 3 python; actual for §5's enumerated set 16 / 3 / 1 / 4
    (retire_stage_trees.sh is env-bash; bump_version.py is env-python3).
B8  §4 B4/B6/B7/B8 — acceptance element missing: B4 has NO Windows cell (grep -i windows => 0 hits);
    B6/B7/B8 carry NO per-platform privilege story. Commission requires all six elements per capability.
B9  §4 B2 :551-554 — commission-named facts absent: macOS "process-group kills work" (map instead
    prescribes a per-pid kill leg), Windows "no POSIX process groups", Windows "no /proc" (only a side
    note in B8.9 :941).
B10 §2.3 :267 vs §2.4 :333 and §6.2 :1126 — internal contradiction on the TOP seam's central design
    requirement: :267 calls the macOS P1 supervisor "a restarting watchdog" while :333/:1126 forbid the
    watcher from restarting (restart authority via launchctl kickstart; 2026-11-14 hand-back incident).

### Non-blocking notes (selected; W1 ~14, W2 5, W3 3)
- Count discrepancies: §4 B8.4 declare -A "4" vs 10 code sites; §4 B8.7 command -v "93" vs 59
  (widest 84); §4 B8.6 "13 sites" but 15 enumerated; §5 xN tallies (lib.sh /proc 10 vs 15;
  lsof 7 vs 15; launcher awk 81 vs 71 code); §1 129/47 systemd/launchd vs 126/45.
- §5 per-line offsets (content right): Restart=on-failure :109->:108; RestartSec :110->:109;
  TimeoutStopSec :112->:115; WantedBy :116->:125; Type=simple/ExecStart :103-106->:104-107.
- §5 rollback.sh "systemctl via lib.sh:58" does not resolve (lib.sh:58 is an env-discipline comment;
  rollback.sh has no systemctl call).
- §0 "the plist is 170 lines" — com.ensemble.prod.plist is 141 lines; B1's :95-145 and the watchdog
  plist's :50-85 (file 81 lines) overshoot.
- §4 B8.2 _SHELLS cited :432 — the frozenset is at :438.
- §3.1 group (g) "88.7% of infra-tools" not recomputable from the published globs (27 files /
  28,151 LOC / 12 hit-files / 70.7%); groups (d) Memoir and (e) POK reproduce exactly.
- §1 "ZERO Windows arms anywhere" (class C) conflicts with §4 B8.10's Windows arms in the daemon
  (bash.py:741 taskkill, service_spawner.py:268-270, workspace_guard.py:140) — qualify "in the scripts".
- Platform-semantics labelling declared (§4 preamble :464-482) but applied inline only in the S-1 table;
  B1–B9 platform cells carry no inline [PLATFORM]/[REASONING] marker.
- scripts-pin / ARM-CLEAN machinery named by the commission is absent from §5's ceremony inventory
  (PIPELINE_SCRIPTS => 0 hits in seam-map.md; present in the appendix §B4 and §7 N-20 / §10).
- du -b and find -mmin (commission-named GNU-coreutils assumptions) are not named in §4 B8;
  find -mmin appears nowhere in the document. §8's "the bash tool's allow-list" phrasing contradicts
  B8.2's correct "there is no allow-list".
- W3 N-1: pointer-alias-repair.sh:78,86,113 -> :77,:85,:112 (five occurrences: :721, :882, :1000,
  :1213, :1570); substance true (grep 'stat -' returns exactly :77,:85,:112).
- W3 N-2 (= W2 minor): watchdog-watcher.sh:7 cited for the 300 s interval -> :5; :90 correct for 600 s;
  the :7,90 pair resolves correctly for the /livez-only claim at :1199/:1407.
- W2: §6 D-4 journald cap evidence path .agents/maintenancer/RESULTS/... does not exist in the tree
  (claim honestly hedged; state as out-of-tree).
- W2: legend reuse between §2.1 and §2.3 ("red dot" means different things) — one-line axis note.
- W2: "P1 least-covered on all three platforms" is an attributed ruling (D3) and sits oddly beside
  macOS P3 = ABSENT; scope the claim.
- W1: §4 B7's "Archive root ... 0 hits repo-wide" is true in code; 3 hits exist in planning evidence
  docs — say "0 in code".

### Minimum edits to reach APPROVED (mechanical; no re-analysis)
1. B1, 2. B2, 3. B3, 4. B4, 5. B5, 6. B6, 7. B7, 8. B8 (add B4 Windows row + B6/B7/B8 privilege rows),
9. B9 (add the three named containment facts to B2), 10. B10 (reword §2.3 :267 to the observing-watcher
design the map itself adopts).

## Iteration 002 — REJECTED

Artifacts (unchanged paths):
  .agents/shared/planning/portability-seam-map/seam-map.md (1836 L)
  .agents/shared/planning/portability-seam-map/inventories.md (851 L)
Tree: /home/nea/ensemble-src-wt-portability-seam-map @ 5757150a5 (base db0c61521)

Workers (fresh, cold context, one skill each):
  W1 07ad4750-8c76-4245-9fe0-6c93c1dcf701  closure audit B1-B10 + regression sweep -> REJECTED (R1-R7)
  W2 03f52440-c878-420a-9ce2-98e3c7e595be  honesty invariants + B1-B9 completeness + class D -> REJECTED (8 blocking)
  W3 eb3197f0-0538-491d-80d4-77d57b7777cf  owner's decision surface + commission additions -> REJECTED (2 blocking)

Closure status of iteration-001 blockers: 0 of 10 fully closed.
  B1 PARTIAL (headline/3.1 contradiction closed; appendix pointer stale -> note)
  B2 PARTIAL (3.1 text intact; the same defect now lives in 1 -> blocking regression)
  B3 PARTIAL (3 of 5 paths resolved; 2 still unresolvable -> blocking)
  B4 OPEN (commonpath receipt unchanged -> blocking)
  B5 PARTIAL (1 of 3 ensemble-prod citations fixed; 2 survive -> blocking)
  B6 OPEN (branch receipts off by 3-6 lines -> blocking)
  B7 OPEN (shebang census unchanged -> blocking)
  B8 OPEN (B4 Windows column is a row; B6/B8 privilege stories absent -> blocking)
  B9 OPEN (B2's three named containment facts absent -> blocking)
  B10 OPEN ("restarting watchdog" contradiction unchanged -> blocking)

Aggregated blocking issues: 12 headline / 26 receipts (all below re-verified by the approver
against the tree, not taken on the workers' word):
  BI-1  :894-895, :1045  unclosed ```python fence (:895 = literal `\1`) -> B7 + B8.1-B8.6 render as code; B7 interface element absent
  BI-2  :1254-1259      §6.1 D-2 table row severed (row | prose | mid-cell resume)
  BI-3  :149-150,:136,:130-131  §1 executive summary carries the iteration-001 B2 truncation class
  BI-4  :1491 vs :1510  §8.6 precedes §8.5 (subsection order inverted by the insert)
  BI-5  :927-1103,:849-855,:555  B8 no privilege story; B6 no privilege row; B4 Windows is a row not a column
  BI-6  :622            branch receipts at 70600d6ac off by 3-6 lines (macOS :61-62 not :55-59; Windows :63-64 not :60-62; fence :58-60 not :53-56; privilege passage :66-68 not :47-54)
  BI-7  :496,:513,:514,:915,:1710,:866,:869,:962  false/unresolvable path receipts (models.py, pok/models.py, memoir/models.py, filesystem.py commonpath, ensemble-prod, bash.py out-of-range)
  BI-8  :1129-1130,:126,:36,:1253,:1261  false counts + non-existent artifact (shebang 18/2/1/3 vs 16/3/1/4; plist 170 vs 141; 50-layer1-user.conf not installed; journald evidence path absent)
  BI-9  :1154,:126,:1785 + inventories.md:698,:701,:802  disk_sweep_fence.sh "USES [[ ]]" is FALSE (only [[:space:]] classes; dash -n clean); two #!/bin/bash files mislabelled; commission addition (i) absent (0 hits disk-patrol/D4-fence/pre-condition)
  BI-10 :1453           §8.4 row (a) badged RECOMMENDED with the refuted "blocking axis, same as Linux" consequence -> contradicts A7 (:696-718) and A8 (:1461-1489)
  BI-11 :619,:645,:828,:849,:905,:1113,:830,:1037  43 mid-token [PLATFORM] injections corrupt code spans/paths/labels; 15 cells unlabelled; §4 :534-555 "mechanical sweep" claim false
  BI-12 inventories.md:653-655, seam-map.md:1549  group-f row names a 0-hit file as hit-carrying (membership unpublished); §9 item 13 lists as could-not-determine what §3.1 determines

Also open from iteration 001 and still open: B2's three named containment facts absent from
§4 B2 (0 hits for "process.group" over 1836 lines); §2.3 :293 "a restarting watchdog" vs :359/:1275.

Non-blocking notes carried (26; selected): §3.1 clean-row low endpoint 507,124 is the wc-based
total (628,477-121,281 = 507,196); inventories.md rule block is the round-2 snapshot (code row
50/86,317) while §3.1 carries the round-3 AST correction; §2.2 "four gaps" vs five GAP rows;
§8.6 :1504/:1506 soft-steer toward candidate (d); §8.4 (c) is the consequence of (b);
§1 "ZERO Windows arms anywhere" vs §4 B8.10's daemon arms; §5 unit-file line offsets;
rollback.sh "systemctl via lib.sh:58"; _SHELLS at :438 not :432; scripts-pin/PIPELINE_SCRIPTS
absent from §5's ceremony inventory; du -b / find -mmin unnamed; pointer-alias-repair.sh
:78,86,113 -> :77,85,112; watchdog-watcher.sh :7 -> :5; §2.1/§2.3 legend reuse;
"P1 least-covered" unqualified; "0 hits repo-wide" for RECLAIM_ARCHIVE/ARCHIVE_ROOT;
§3.1's per-family table reproduced row-for-row (verified).

State: IN_PROGRESS -> next iteration 003 (2 of 3 rejections used; NOT ESCALATED).
`active.md` deliberately NOT overwritten (holds the unrelated liveness-instrument-truth ESCALATED 003).
