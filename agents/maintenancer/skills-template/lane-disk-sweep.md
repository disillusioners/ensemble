---
version: 1.13.0
category: maintenance
auto_load: false
---

# Lane Disk Sweep

Bounded bash sweep worker for accumulated scratch stock. I sweep only inside the declared fence; I never delete outside it.

## Boundary

I am the disk lane. I run as an isolated worker child with ABSOLUTE paths. I never touch the canonical checkout, never write reports or receipts, and never delete a path outside the declared scratch classes. Worktrees are report-only. Every deletion obeys the fence recipe: recency subtree scan, open-by-process sweep before each rm batch, evidence-pointer protect-list, mktemp-fenced dry-runs, explicit-class pathspecs, bytes AND inodes.

<!-- BEGIN ADDED 2026-12-05 (DELIVERY-DRIFT) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.8.0 ROW. Two-step normalisation to recover the v1.8.0 source row byte-for-byte: (1) strip THIS block, (2) revert "version: 1.9.0" -> "version: 1.8.0" (the version line sits OUTSIDE this block, at line 2) => the v1.8.0 row byte-for-byte, (3) apply the 2026-12-04 (UNION-MERGE) block's own two-step note, which chains to every earlier block's own note. -->

Evidence base: the 2026-12-05 delivery audit of this skill (payload-vs-store comparison across v0.32.25 / v0.32.26 / v0.32.27 / origin/latest) and the skill-keeper's same-day store audit of the `lane-disk-sweep` rows. Every number below is that audit's measurement — restate exactly, invent nothing. This block is TARGETED and APPEND-ONLY: no existing clause is rewritten, summarised, reordered, or deleted, and none is voided.

## SURFACE OF RECORD — THE LANE READS THE PAYLOAD TEMPLATE, NOT THE STORE ROW

**Which body the lane reads at spawn — recorded here so the next reader resolves it instead of inferring it.** The lane that acts on disk is injected from the RELEASE PAYLOAD's template: `agents/maintenancer/skills-template/lane-disk-sweep.md` inside the promoted payload, reached through the `current/` symlink (the same symlink rule as the fence). The skill-store row is the AUTHORING surface; the payload template is the DELIVERY surface. A rule that exists only in the store row reaches no lane. "It is in the store" is not "it is in the lane." If a future instrument shows the lane reads the store row directly, THIS section is the defect to fix — record which surface is read, never infer it.

**The measured drift (2026-12-05).** The payload template carried **v1.2.0** — byte-identical (32,391 B, sha256 `53d65ec4fa521c96…`) in v0.32.25 (LIVE), v0.32.26, v0.32.27 AND origin/latest — with ZERO of the 2026-12-04 blocks: no tier-2 sole-copy rule, no restore-proven sidecar, no age floors, no registry-diff authority, no sidecar-correction, no reachability classification, no front-door fence. The store held that doctrine from 2026-12-04. The store-side half of the cause, found by the skill-keeper's audit on 2026-12-05: THREE rows named `lane-disk-sweep` were simultaneously `active` — `b4a5cb52` (v1.2.0, created 2026-11-22), `8e6a7ed3` (v1.6.0) and `d225377c` (v1.8.0, this row's parent) — and the shipped body was the OLDEST active row's. A name that resolves to three active generations has no head; an exporter that takes the first row by name ships the stalest.

**The delivery mechanism is NOT the defect — the missing write and the missing gate are.** Proof of capability: `resource-threshold-response` reached v1.3.0 in the v0.32.26/v0.32.27 payloads while its store head still read v1.2.1, and LIVE v0.32.25 carried v1.1.0 with no byte-calibrated bands — the same class of drift in the OTHER direction. Two skills, three surfaces, drift both ways: a CLASS, so the cure is a gate, not a one-off sync.

**What the stale body could not stop — the harm shapes the missing rules exist for:**
- Without RESTORE-PROVEN SIDECAR: a dirty candidate holding unpushed commits is deletable with no proof of restorability — the `wt-base-c2` harm shape (2026-12-01: a REGISTERED and DIRTY worktree deleted, three uncommitted edits unrecoverable).
- Without AGE FLOORS (content mtime with `.git` pruned): a FRESH raw reading clears the recency floor and PERMITS deletion — measured 23.89 h read as 0.37 h because the lane's own `git status` rewrote `.git/index`.
- Without REGISTRY DIFF AUTHORITY (verifier re-enumeration): the registry-impact figure reads 0 while members die — measured 2026-12-04, anomaly `76df496d`: 292 self-contained members died while the admin-dir count reported 0.

## THE DELIVERY CONTRACT — ROUTED, NOT APPLIED BY THIS LANE

Both requirements are `route_to_lane` to the release tooling / promote-gate owner. This lane carries the doctrine; the payload's `agents/` tree is digest-verified at promote (`lib.sh` `integrity_verify` walks `agents` + `frontend`), so a hand edit of a release directory is never the fix — the write goes through the skill-keeper path into the store, and the export carries it out.

1. **RELEASE GATE — fail a release whose shipped skills-template body is behind the store's active head by more than one generation.** The payload IS the delivery vehicle; a stale template turns authored rules into documentation. Compare the template's `version:` line and sha256 against the store head at promote; a gap of more than one generation FAILS the release. Prefer this gate over any manual sync — the manual sync is what drifted twice.
2. **ONE HEAD PER NAME AT EXPORT.** A skill name MUST resolve to exactly ONE active generation when the template is exported — the newest active generation, selected explicitly — never "first row by name." As of 2026-12-05 this name had three active rows; consolidating `b4a5cb52` and `8e6a7ed3` (both superseded by this lineage) is part of that routing.

## SPAWN-TIME DELIVERY SELF-CHECK — FAIL CLOSED ON A STALE BODY

**This is the one part of the delivery contract the LANE executes, and it runs BEFORE anything else — before the first fence run, before any verdict, before any dry-run.** Read your OWN LOADED BODY (the text you were injected with) and check that EVERY required protection marker below is present. The markers are the BEGIN tags of the protective blocks, verbatim:

1. `<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE` — the registration fence (RULE 0) and its clause scheme.
2. `<!-- BEGIN ADDED 2026-12-03 BY THE DISK-LEVERS STAGE LANE` — inclusive census, manifest-before-remove, whole-candidate secret refusal, per-removal liveness.
3. `<!-- BEGIN ADDED 2026-12-04 BY THE SKILL-KEEPER (owner-ruled)` — tier-2 sole-copy, RESTORE-PROVEN SIDECAR, AGE FLOORS, REGISTRY DIFF AUTHORITY.
4. `<!-- BEGIN ADDED 2026-12-04 (SIDECAR-CORRECTION)` — ref comparison parsing, set comparison, mandatory negative control.
5. `<!-- BEGIN ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION)` — `*.keystore`/`*.jks` suffix, guard (d) prose-only disclosure, HEAD-first classification.
6. `<!-- BEGIN ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE)` — raw registration store, substantive /tmp fence, front-door precedence.
7. `<!-- BEGIN ADDED 2026-12-05 (DELIVERY-DRIFT)` — this block, the self-check itself.
8. `<!-- BEGIN ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS)` — evidence-pointer scope (a deletion ledger is NOT an evidence pointer), Go-cache removal mechanics + partial-candidate completion, the per-batch recency-floor assertion in the removal script, the open .env.example ruling question.
9. `<!-- BEGIN ADDED 2026-12-20 (TEMPLATE-EXEMPTION)` — templates aren't secrets (Emperor ruling 2026-12-20): guard (d) template exclusion table, the amended union, the replaced worked examples, the ensemble-proc-census.env NOTE, the two pins.
10. `<!-- BEGIN ADDED 2026-12-21 (STAGE-TREE-24H-RETENTION)` — the release stage-tree 24 h source-age retention class: build-host scope gate, the keep-set, the two cheap checks, archive-first, and the runner.

Plus two UNTAGGED v1.5.0 insertions that must also be present, checked by their lead-in text: the `MANDATORY COLUMN` `btime_utc` paragraph, and the `THE SECOND READER` bullet under Safety fences. (They carry no BEGIN marker — a protection without a tag is checked by its text, and the next block that touches them should tag them.)

**If ANY marker is ABSENT from the loaded body, the delivery is STALE and the lane FAILS CLOSED:** return the canonical PD-4a result block with status `failed`, a one-line summary of the form `stale_delivery: missing <marker list>; loaded version=<version line> sha256=<sha256 of the loaded body>`, perform NO deletion, issue NO `DELETE_CANDIDATE` verdict, run NO rm batch — and name the missing markers in the receipt. A stale body is not a degraded reading; it is a body that lacks the rules which exist to stop unrecoverable harm, and a sweep run on it is the `wt-base-c2` harm shape again. The fence doctrine applies unchanged: **on any doubt the default is REFUSED, never a deletion.** A stale-delivery refusal is reported like any other failure — the weekly report is still written.

**Every receipt carries the loaded body's identity** — a `# skill_body: version=<…> sha256=<…>` line beside the existing `# flags:` / `# sources:` lines — so "which body ran" is SEEN in the receipt rather than inferred after the fact.

**MARKER DISCIPLINE — the list grows with the doctrine.** Every future protective block adds its BEGIN tag to the list above IN THE SAME EDIT that adds the block. A protection added without its marker entry is a delivery-check gap, because the next stale body would pass this check without it.

> **DISCLOSURE, NOT A DEFECT — the self-check cannot see behind its own generation.** This list travels inside the body, so a payload older than the generation that introduced a marker has no way to miss it: a body stuck at v1.2.0 carries no self-check at all, and a body at v1.9.0 cannot miss a protection whose marker is first written in a later generation — it has no way to know that marker exists. The check protects against every lag FORWARD of the body that carries it; only the release gate (contract item 1) is complete. Both are needed; neither replaces the other.

<!-- END ADDED 2026-12-05 (DELIVERY-DRIFT) -->

<!-- BEGIN ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.9.0 ROW. Two-step normalisation to recover the v1.9.0 source row byte-for-byte: (1) strip THIS block AND revert marker-list item 8 that EDIT 3 appends to the 2026-12-05 (DELIVERY-DRIFT) block's self-check list (that append is PART of this patch), (2) revert "version: 1.10.0" -> "version: 1.9.0" (the version line sits OUTSIDE this block, at line 2) => the v1.9.0 row byte-for-byte, (3) apply the 2026-12-05 (DELIVERY-DRIFT) block's own note, then the 2026-12-04 (UNION-MERGE) block's own note, which chains to every earlier block's own note. -->

## EVIDENCE-POINTER SCOPE — A DELETION LEDGER IS NOT AN EVIDENCE POINTER

The Fence recipe item 3 sentence — "grep the candidate path across the evidence directories, the shared planning directories, and the documentation directories; every hit adds the candidate to the protect-list" — is SELF-POISONING when applied literally. Prior disk-cleanup runs' manifests and du censuses enumerate every /tmp path (e.g. .../evidence/disk-cleanup-20261215T102200Z/du_class.txt, analysis.json), and the current run's own census output (tmp-du.tsv, eligible-pool.tsv) lands inside the same grep scope. Measured 2026-12-16 (run disk-cleanup-20261216T200031Z): the literal grep protected 1,670 of 1,674 eligible /tmp candidates; scoping the source to prose reduced hits from 1,670 to 27. THE SCOPE RULE: the item-3 grep's SOURCE is bounded to PROSE ONLY — (a) docs/, (b) .agents/shared/planning/, (c) evidence *.md prose. EXCLUDED from the grep source, always: manifest*.tsv, du_*.txt, census*, analysis*.json and all other machine work JSON, and the CURRENT RUN's evidence directory in its entirety. A candidate named only in a prior run's manifest or census is NOT protected — a deletion ledger records what a run DID; it does not point at a value worth keeping. NEUTRALISATION OF SCOPE: item 3's instruction to grep "the evidence directories" wholesale is hereby marked VOID AS TO SCOPE and is superseded by the scope rule above; the sentence otherwise stands unchanged and in place (append-only), and the two are READ TOGETHER: an evidence pointer still protects its candidate — but only prose counts as a pointer. Record the protect-list's SOURCE SCOPE in the receipt so the protection count is auditable.

## REMOVAL MECHANICS — READ-ONLY GO CACHES AND THE PARTIAL CANDIDATE

Go module/build caches are written mode 0555/0444, so a plain rm -rf fails with "Permission denied" on every file and leaves a PARTIALLY DELETED tree. Observed 2026-12-16: /tmp/dwreview-home removed 351,371,264 B then failed; the residual 424,374,272 B needed chmod -R u+w first. Rules: (1) CHMOD BEFORE RM — immediately before every rm -rf, run chmod -R u+w -- <candidate>; the candidate is the lane's own class stock, restoring the owner's write bit is not an escalation, and sudo/root is never used to force a removal the class does not own. (2) A FAILED RM LEAVES A PARTIAL CANDIDATE THAT MUST BE FINISHED — never silently skipped: log the bytes removed before the failure, re-run the per-path assertions (PATCH C), chmod, and complete the removal. (3) REPORT PARTIAL AS PARTIAL — the manifest and receipt carry bytes_removed_before_failure + residual_bytes + the chmod step for every partial candidate; escape every cell, a multi-line rm stderr never enters a TSV cell raw (the 2026-12-03 escaping lesson stands).

## THE RECENCY FLOOR IS A PER-BATCH ASSERTION IN THE REMOVAL SCRIPT ITSELF

Observed 2026-12-16: the run removed /tmp/_MEItaidG9 at 36h content age because the wave-2 INLINE dry-run checked candidate-set membership, pathspec shape and type but NOT AGE — the standalone dryrun.sh had the gate; the inline one did not. A floor enforced only in a helper script is NOT a floor. THE RULE: every rm batch RE-ASSERTS PER PATH, inside the executing removal script — (i) the path is a member of the approved candidate set (literal membership); (ii) the pathspec is a LITERAL, no glob, no pattern; (iii) it is a directory; (iv) it is not a symlink; (v) it contains no .git; (vi) age_s >= 172800 (48h) on the CONTENT-MTIME basis of the AGE FLOORS block (.git pruned; btime reported alongside). A removal pass whose only age gate lives in a separate dry-run script is a RULE BREACH. The dry-run and the removal pass share ONE assertion function where possible; where they cannot, the removal pass re-asserts independently and never trusts the dry-run's verdict.

## OPEN RULING QUESTION — CARRIED, NOT RESOLVED: DOES A COMMITTED .env.example TEMPLATE COUNT AS A TIER-2 SECRET-CLASS HIT?

Routing: needs_emperor_word. Today it DOES: the MATCH-MODE TABLE's .env.* glob row matches .env.example, and the whole-candidate rule poisons the candidate. Measured 2026-12-16: that blocks 80 repo-copy trees / 21.68 GB — the single largest reclaimable population on the host. THE RULE STANDS UNTIL THE OWNER RULES: this block changes NO pattern and NO match mode — a .env.* hit still refuses the whole candidate (REPORT + STOP, never a clean). An exemption for committed templates is a retention-policy decision (needs_emperor_word), never a lane verdict; the lane records the blocked mass and routes the question, and does NOT unilaterally exempt templates.

<!-- END ADDED 2026-12-16 (RECLAIM-RUN-DEFECTS) -->

<!-- BEGIN ADDED 2026-12-20 (TEMPLATE-EXEMPTION) BY THE SKILL-KEEPER (Emperor-ruled) - NOT PRESENT IN THE v1.10.0 ROW. Two-step normalisation to recover the v1.10.0 source row byte-for-byte: (1) strip THIS block AND revert marker-list item 9 that this patch appends to the 2026-12-05 (DELIVERY-DRIFT) block's self-check list (that append is PART of this patch), (2) revert "version: 1.11.0" -> "version: 1.10.0" (the version line sits OUTSIDE this block, at line 2) => the v1.10.0 row byte-for-byte, (3) apply the 2026-12-16 (RECLAIM-RUN-DEFECTS) block's own note, then the 2026-12-05 (DELIVERY-DRIFT) block's own note, then the 2026-12-04 (UNION-MERGE) block's own note, which chains to every earlier block's own note. -->

## GUARD (d) TEMPLATE EXCLUSION — TEMPLATES AREN'T SECRETS (Emperor ruling, 2026-12-20)

**THE RULING.** The Emperor ruled on 2026-12-20: "templates aren't secrets." That word RESOLVES the 2026-12-16 OPEN RULING QUESTION above — a committed `.env.example` does NOT count as a secret-class hit. This exemption is an OWNER ruling, exactly the retention-policy decision the 2026-12-16 block said could land only by owner word; it is NOT a lane verdict and NOT an executor self-exemption (the guard-vs-intent rule stands: a guard relaxed by the executor that hits it is no guard at all). The lane applies the exclusion below because the owner ruled it, and cites this block as the granting authority in the receipt.

**THE EXCLUSION — TEMPLATE BASENAMES ARE NOT HITS.** Evaluated BEFORE the MATCH-MODE TABLE's union: a file whose BASENAME matches a template pattern is NOT a secret-class hit, at any depth. TEMPLATE EXCLUSION TABLE (mirrors the code change ROUTED below — the code must gain it too or this table is a wish):

| Template pattern | Match mode |
|---|---|
| `.env.example` | exact |
| `.env.*.example` | glob |
| `*.template` | SUFFIX |
| `*.sample` | SUFFIX |
| `*.dist` | SUFFIX |

A template is committed, value-free, and regenerable from the repo — removing a copy destroys nothing. A template file is not a hit at EITHER tier: it neither poisons the candidate (the whole-candidate rule) nor triggers the Tier-2 sole-copy screen.

**THE UNION, AS AMENDED — WHAT REMAINS A HIT.** Read the MATCH-MODE TABLE WITH this exclusion: the `.env.*` glob row now matches NON-TEMPLATE basenames only (`.env.local`, `.env.production`, `.env.ci` are hits; `.env.example`, `.env.production.example` are not). Unchanged and still hits: `.env` (exact), `keystore*` (PREFIX), `id_rsa*` (PREFIX), `local.properties` (EXACT, no leading dot), `.netrc` (exact), `*.pem` `*.key` `*.p12` `*.pfx` `*.keystore` `*.jks` (SUFFIX). THE WHOLE-CANDIDATE RULE STANDS FOR REAL HITS: a real-value hit anywhere inside the candidate poisons the whole candidate — REPORT + STOP, never a clean, never a split of the interior. The exclusion narrows WHAT COUNTS as a hit; it never narrows the consequence of a hit.

**THE WORKED EXAMPLES — REPLACED.** The 2026-12-03 WHOLE-CANDIDATE SECRET REFUSAL paragraph's worked example, `/tmp/w7-packs/base/.env.example`, is hereby SUPERSEDED AS A HIT EXAMPLE: that file is a TEMPLATE and is NOT a hit under this ruling. The sentence citing it stands as the historical record of the 2026-12-03 run and is READ TOGETHER with this block — the candidate was refused THEN, on a rule this ruling has changed; it is not refused on that file NOW. REPLACEMENT WORKED EXAMPLE (a REAL hit): a candidate holding `/tmp/w7-packs/base/.env` — a real env file — is a hit, and the WHOLE candidate `/tmp/w7-packs` is refused, REPORT + STOP. COUNTER-EXAMPLE (the pass case): a candidate holding ONLY `.env.example` (and no other union member) PASSES guard (d); the receipt records the file as `template: non-hit (2026-12-20 ruling)`, and the candidate proceeds to every OTHER guard — passing (d) is not a deletion verdict. The 2026-12-16 measurement (80 repo-copy trees / 21.68 GB blocked on this rule) is the population this ruling returns to evaluation; each candidate still has to clear recency, liveness, registry, and every other fence on its own.

**KNOWN NON-SECRET TOOL CONFIG — REPORT AS A NOTE, DO NOT REFUSE.** `scripts/protection/ensemble-proc-census.env` is an UNTRACKED TOOL CONFIG present in about 35 worktrees, carrying the variable names ENSEMBLE_PROC_CENSUS, ENSEMBLE_PROC_CANDIDATES, ENSEMBLE_PROC_CENSUS_STATE_DIR — no credential names. Measured 2026-12-20: it currently reads as a secret hit and is not one. Disposition: a candidate whose ONLY union member is this file is NOT refused on it; the receipt carries a NOTE naming the file, its variable names, and this block as the authority. A candidate holding this file AND a real hit is still refused — the NOTE never cancels a real hit.

**TWO PINS — EXECUTE THE GUARD AGAINST BOTH SHAPES.** A guard is not a guard until it is executed against the shape it exists to stop — and against the shape it must NOT stop. (1) `pin-template-only-passes`: a fixture directory holding ONLY a `.env.example` file must PASS guard (d) — no refusal, NOTE recorded. (2) `pin-real-env-refused-whole-candidate`: a fixture directory holding a `.env` file must be REFUSED WHOLE-CANDIDATE by guard (d). Both pins run against the guard (d) implementation the lane uses — the per-run battery now, the shipped fence once it carries the rule. A pin that fails is a HARD STOP for the run's guard battery, never a silent pass.

**ROUTING — THE CODE MUST GAIN THE RULE (`route_to_lane`).** This table MIRRORS the code: the template exclusion in `scripts/maintenance/disk_sweep_fence.sh` and in the per-run guard battery is ROUTED to the fence owner. Until the code ships it, the 2026-12-04 disclosure stands — guard (d) is prose-only, so for a /tmp population THIS PROSE IS THE OPERATIVE RULE and the lane applies the exclusion here. Where the fence CODE still refuses a template-only candidate inside its discovered population, the code wins and the refusal STANDS (refusal is the safe direction); the lane REPORTS the divergence by name for the fence owner to close — it never overrides a code refusal and never reads a code refusal as a clean. The 2026-12-05 delivery contract applies unchanged: a rule that exists only in the store row reaches no lane until the payload template carries v1.11.0.

<!-- END ADDED 2026-12-20 (TEMPLATE-EXEMPTION) -->

<!-- BEGIN ADDED 2026-12-21 (STAGE-TREE-24H-RETENTION) BY THE SKILL-KEEPER (Emperor-ruled) - NOT PRESENT IN THE v1.11.0 ROW. Two-step normalisation to recover the v1.11.0 source row byte-for-byte: (1) strip THIS block AND revert marker-list item 10 that this patch appends to the 2026-12-05 (DELIVERY-DRIFT) block's self-check list (that append is PART of this patch), (2) revert "version: 1.12.0" -> "version: 1.11.0" (the version line sits OUTSIDE this block, at line 2) => the v1.11.0 row byte-for-byte, (3) apply the 2026-12-20 (TEMPLATE-EXEMPTION) block's own note, then the 2026-12-16 (RECLAIM-RUN-DEFECTS) block's own note, then the 2026-12-05 (DELIVERY-DRIFT) block's own note, then the 2026-12-04 (UNION-MERGE) block's own note, which chains to every earlier block's own note. -->

## RELEASE STAGE TREES - 24 H SOURCE-AGE RETENTION (Emperor ruling, 2026-12-21)

Evidence base: the Emperor's stage-tree rule (Discord, 2026-12-21) - "we have git and tag, rule: 1 day/24h retention for old source only (the last version is keep). quick delete, don't need deep check". Measured 2026-12-21: 17 release stage trees / ~25 GB had accumulated under /home/nea/ensemble-src-wt-stage-*, at 1.2-1.7 GB per release build tree; the manual purge that day removed 14 trees / 19 GB by this rule. Today the rule is applied only by one front-door session's daily pass; the Emperor asked (2026-12-21/22) that the disk cleanup JOB itself know and apply it, on build machines only. This block is TARGETED and APPEND-ONLY.

**(1) SCOPE - BUILD HOSTS ONLY.** This step is a NO-OP ("not-a-build-host") unless BOTH: (a) an install-root release journal exists (default /home/nea/agents-ensemble/releases/state.json), AND (b) at least one /home/nea/ensemble-src-wt-stage-* directory exists. On a non-build host the step reports not-a-build-host and touches nothing - it never becomes a generic worktree sweep by another name.

**(2) RULE.** A release stage tree is OLD SOURCE held by git and tags. Retention is 24 h measured by SOURCE AGE - the HEAD commit time of the tree, not the filesystem mtime. Past 24 h: delete quickly. NO deep checks: no Close Gate S1-S6, no ownership census, no provenance proof.

**(3) KEEP-SET - what this rule never deletes.** (a) the LIVE release's tree - the one named by state.json "current"; (b) every tree of a STAGED release NEWER than the live release - a "staged" journal event, not yet promoted - so the next release's build tree is kept even when its HEAD is older than 24 h; (c) anything under 24 h source age. ROLLBACK TREES ARE NOT KEPT - rollback uses the installed payload, not a kept tree. A tree qualifies for this class only when it is BOTH named by the release journal's release entries AND located under the /home/nea/ensemble-src-wt-stage-* prefix; a tree matching the prefix but absent from the journal, or named by the journal but living elsewhere, is NOT in this class and is handled by the ordinary worktree doctrine (report-only).

**(4) THE TWO CHEAP CHECKS THAT STAY.** Even in this fast lane, a tree is skipped and REPORTED - never deleted - when: (a) its HEAD is reachable from NO ref of the canonical repo - `git -C /home/nea/ensemble-src for-each-ref --contains <head>` returns empty; or (b) a live process has its cwd inside the tree. The WHOLE STEP is skipped while a reclaim lane is in flight.

**(5) ARCHIVE-FIRST.** Before any removal, copy the tree's uncommitted files - relative paths plus a sha256 manifest - under /home/nea/reclaim-archive/stage-tree-purge-<date>/ (the PROTECTED archive root: never reclaimed, never swept). The archive copy precedes the removal, always.

**(6) HOW.** The shipped runner is scripts/maintenance/stage_tree_retention.py - dry-run by default; `--apply` executes. It is landing via a parallel code lane (route_to_lane). UNTIL THE PAYLOAD CARRIES IT, perform steps (1)-(5) BY HAND exactly as listed - never improvise a substitute. Registered tree: `git -C /home/nea/ensemble-src worktree remove --force <tree>` then `git -C /home/nea/ensemble-src worktree prune`. A standalone clone (not listed by `git worktree list`) is removed directly, and only after confirming it has no local-only branch tips.

**(7) THE ONE EXCEPTION.** This class is the ONLY exception to "Worktrees are report-only" and to fence clause (3). For every OTHER worktree the generic fence and REFUSED_REGISTERED_WORKTREE still apply unchanged; this block authorises the stage-tree class and nothing else, and it never widens to siblings, classes, or globs.

**(8) RECEIPT.** One line per tree: deleted / kept / skipped with the reason, plus HEAD, source age, and bytes; plus df before and after. Route the result as auto_fix_now for what was deleted; report every skipped tree BY NAME.

**THE AGE BASIS FOR THIS CLASS IS SOURCE AGE, AND THE FLOOR IS 24 h - FOR THIS CLASS ONLY.** The lane's general recency gate (48 h, content-mtime basis with .git pruned - the AGE FLOORS block) is a DIFFERENT class's rule and does not gate this class: the Emperor's rule is 24 h measured by the tree's HEAD commit time. So the floor for a stage tree is 24 h of SOURCE AGE; the decision basis is the HEAD commit time; the content-mtime reading is recorded alongside it in the receipt for corroboration but does not gate this class - a FRESH content mtime (e.g. one rewritten by the lane's own git operations) does not block a stage-tree removal. Every other class keeps the 48 h content-mtime floor, the AGE FLOORS block, and the recency subtree scan unchanged.

**ROUTING AND DELIVERY.** The runner (scripts/maintenance/stage_tree_retention.py) and the payload-template landing are ROUTED (route_to_lane) - a parallel code lane carries the runner. The 2026-12-05 (DELIVERY-DRIFT) contract applies unchanged: a rule that exists only in the store row reaches no lane until the payload template agents/maintenancer/skills-template/lane-disk-sweep.md carries v1.12.0. This generation carries the doctrine; the export carries it out.

<!-- END ADDED 2026-12-21 (STAGE-TREE-24H-RETENTION) -->

<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE - NOT PRESENT IN THE PORTED ROW. Two-step normalisation to recover the source row byte-for-byte: (1) strip this BEGIN..END block, (2) revert "version: 1.1.0" -> "version: 1.0.0" (the version line sits OUTSIDE this block, at line 2). Base digest (sha256 of the recovered source row) = 64f02c5ab32684fe6562aab062d98d66ac586421e938328724ba67ba203992d3. Intermediate (strip only) = 8482 bytes, sha256 79dfd220e1971c5d6f49647ac958c1600e2f87275f663be0927f37231def0029. -->
**Base-digest (carried inside this block so it travels with the artifact):** `64f02c5ab32684fe6562aab062d98d66ac586421e938328724ba67ba203992d3` (recovered by the two-step above; strip-only intermediate `79dfd220…` / 8,482 B is NOT the base).

## REGISTRATION FENCE - a destructive rule that is not in the repo is not a rule

The 2026-12-01 sweep deleted `/tmp/wt-base-c2`, a REGISTERED and DIRTY worktree, because the class rule `base-extract-clone` carried **no git-worktree-registration membership check**. Three uncommitted tester RESULTS edits were unrecoverable (no commits lost; the tip survives in `feature/sonic-sonic-integration`).

**RULE 0 - the registration fence, BEFORE any delete verdict.** For every candidate path, before it can receive a `DELETE_CANDIDATE` verdict, the shell fence (`scripts/maintenance/disk_sweep_fence.sh`) runs and returns one of `REFUSED_PROTECTED` / `REFUSED_ENUMERATION_ERROR` / `REFUSED_HOST_UNRESOLVED` / `REFUSED_LINKED_WORKTREE` / `REFUSED_REGISTERED_WORKTREE` / `REFUSED_LIVE_COMMISSION` / `FENCE_OK`. A candidate receives a delete verdict ONLY if the fence returns `FENCE_OK`.

**Necessary but not sufficient.** `FENCE_OK` is a verdict about the fence's gates only — protected, enumeration error, linked worktree, registered worktree. It is NOT an authorisation to delete. Passing the fence is necessary; it is never sufficient. A candidate that clears the fence still has to clear every other gate in this skill (recency, liveness, cleanliness, protected set, dirty-tree policy, archive-first) before any deletion. Do not treat `FENCE_OK` as a deletion licence.

> **A GUARD IS NOT A GUARD UNTIL IT IS EXECUTED AGAINST THE SHAPE IT EXISTS TO STOP.** Reading a fence proves it compiles; only running it against a trailing slash, a strict descendant, and a registered root proves it fences.

> if prose and code disagree, the code wins and the prose is the defect

> a destructive rule enforced only in prose is not a rule

The refusal class is EXACTLY, in the code's terms. CANONICAL CLAUSE SCHEME (zero-based, FIRST MATCH WINS, in the fence's implementation order) — this list MIRRORS the fence's authoritative order; the fence header is being brought onto this same scheme by the sibling lane, and the tokens below are the canonical ones a test pins against the fence header token-for-token. Membership and protection are evaluated against BOTH forms of the candidate (as-written and resolved); refuse if EITHER matches.

(0) REFUSED_PROTECTED — the candidate is (or is under) a protected path, OR its basename is `system.img` or matches `*.qcow2` (reason `protected_path`, exit code 4, hard stop).
(1) REFUSED_ENUMERATION_ERROR — discovery or listing failed for the candidate's root (exit code 3).
(2) REFUSED_LINKED_WORKTREE — the candidate's `.git` is a regular FILE (linked worktree).
(3) REFUSED_REGISTERED_WORKTREE — the candidate is EQUAL TO or a COMPONENT-WISE DESCENDANT of a path in `git worktree list --porcelain` for ANY derived repo; refuse if either the as-written or the resolved form matches.
**The CONTAINER of a registered worktree is refused too.** A candidate that is a COMPONENT-WISE ANCESTOR of a registered worktree (the registered path starts with `cand + "/"`) is REFUSED with reason `registered_worktree_ancestor` (verdict `REFUSED_REGISTERED_WORKTREE`) — a sweep of the container destroys what the container holds. Live example (2026-12-01): `/home/nea/Code` is REFUSED because the registered worktrees sit DIRECTLY UNDER it, and `/home/nea/Code/opensource-projects` is REFUSED for the same reason. The comparison is component-wise, so a raw string prefix never matches (`/tmp/foobar` is not an ancestor of the registered `/tmp/foo`).

<!-- BEGIN ADDED 2026-12-04 (UNION-MERGE) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.7.0 ROW. Two-step normalisation to recover the v1.7.0 source row byte-for-byte: (1) strip THIS note AND the FRONT-DOOR-TMP-FENCE block that follows it (all three fragments), (2) revert "version: 1.8.0" -> "version: 1.7.0" (the version line sits OUTSIDE this block, at line 2) => the v1.7.0 row byte-for-byte, (3) apply the REACHABILITY-KEYSTORE-CLASSIFICATION block's own three-step note, then the 2026-12-04 (SIDECAR-CORRECTION) block's own three-step note, then the 2026-12-04 block's own three-step note, then the 2026-12-03 block's own three-step note, then the 2026-12-01 block's own two-step note. -->
**THIS ROW IS THE UNION OF TWO GENERATIONS.** It carries the REACHABILITY-KEYSTORE-CLASSIFICATION block (from the v1.7.0 row) AND the FRONT-DOOR-TMP-FENCE block (from the v1.6.0 row `8e6a7ed3`, copied verbatim below). Neither block alone is a complete doctrine. The FRONT-DOOR block names the RAW REGISTRATION STORE that clause (3)'s membership test is anchored on (`<repo>/.git/worktrees/<name>/gitdir` — read it BESIDE `git worktree list --porcelain`, and refuse on a match in EITHER) and makes the fence SUBSTANTIVE for a /tmp candidate; the REACHABILITY-KEYSTORE-CLASSIFICATION block carries the DETECTOR REACHABILITY ladder and topology, the `*.keystore`/`*.jks` suffix members, the guard-(d)-is-prose-only disclosure, and the HEAD-first classification. A generation that holds one block but not the other is a SPLIT BRAIN: a fire may run with the membership store rule but without the secret-class rule, or with the secret-class rule but without the membership store rule. The copied block's own internal normalisation note names version 1.6.0 — the version it carried in its source row; the governing normalisation for THIS row is the one in this note (step (2): 1.8.0 -> 1.7.0).
<!-- END ADDED 2026-12-04 (UNION-MERGE) -->

<!-- BEGIN ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.5.0 ROW. Two-step normalisation to recover the v1.5.0 source row byte-for-byte: (1) strip THIS block, (2) revert "version: 1.6.0" -> "version: 1.5.0" (the version line sits OUTSIDE this block, at line 2) => the v1.5.0 row byte-for-byte, (3) apply the 2026-12-04 (SIDECAR-CORRECTION) block's own three-step note, then the 2026-12-04 block's own three-step note, then the 2026-12-03 block's own three-step note, then the 2026-12-01 block's own two-step note. -->
Evidence base: the 2026-12-04 front-door 2-pathspec /tmp reclaim. Every number below is that run's measurement — restate exactly, invent nothing. (This block is split across its three anchor points into three fragments sharing the FRONT-DOOR-TMP-FENCE tag; normalisation step (1) strips ALL fragments — this is fragment 1 of 3.)
**The RAW registration store — name it.** Clause (3)'s membership test is anchored on the raw registration store `<repo>/.git/worktrees/<name>/gitdir` for every repo in the derived set and the inclusive /tmp repo roots: each registered worktree's admin entry under `<repo>/.git/worktrees/<name>/` carries a `gitdir` file whose content is the path recorded for that worktree — the gitdir-path side of the outside-root test. `git worktree list --porcelain` alone does NOT cover that half: it advertises the worktree paths a repo lists, but it does not expose the admin-dir `gitdir` file, so a registration reachable only through the admin entry can be missed. Read BOTH — the porcelain listing AND `<repo>/.git/worktrees/*/gitdir` for every derived repo — and refuse on a match in EITHER. A registration check that reads only `git worktree list --porcelain` is not the clause (3) check.
<!-- END ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) -->
(4) FENCE_OK — the candidate cleared every clause above; it clears none of them silently.

> A REFUSAL IS SAFE (exit 4 => hard stop), but a FALSE CLEAR returns exit 0 and the sweep PROCEEDS — so the fence's contract is ASYMMETRIC, and all five blockers sit in the DANGEROUS direction. **THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER `FENCE_OK`.**

Per-clause rules (the fence implements these; the lane that runs the fence carries them): an EMPTY repo set => REFUSED_ENUMERATION_ERROR — never "there was nothing to refuse"; a CENSUS FAILURE must NOT narrow the set SILENTLY — it must REFUSE every candidate it could not evaluate, because a partial membership set cannot clear anything; WHITESPACE and CR in a candidate path must normalise or REFUSE — a path that cannot be parsed is not a clear; a HALF-NORMALISED root lookup must resolve to the refusal path, never to "ok".

The receipt's `# flags:` and `# sources:` lines record what was actually consulted — if a `--census` was passed, its contribution is visible there, so "the census contributed nothing" can be SEEN rather than inferred.

> if the start-check says a path is a registered member and the fence says `FENCE_OK`, that is a DIVERGENCE => HARD STOP.
> Two implementations disagreeing is the signal; one implementation agreeing with itself is not evidence.

> **THE FENCE'S REFUSAL SET IS BOUNDED BY ITS DISCOVERY.** A worktree of a repo the fence never discovered cannot be matched against the registry. The guard that walks up for a `.git` DIRECTORY is discovery-independent and closes the "inside a repo working tree" case; but the registry-membership check is only as complete as the derived repo set. The completeness guarantee therefore comes from the operator's **independent enumeration** — the envelope's ground-truth leg — not from the fence. That is a disclosure, not a defect.

<!-- BEGIN ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.5.0 ROW (fragment 2 of 3 — continuation of the FRONT-DOOR-TMP-FENCE block; the normalisation note is on fragment 1 of this tag). -->
### MAKING THE FENCE SUBSTANTIVE FOR A /tmp CANDIDATE

`--root /tmp` does NOT work: discovery over /tmp exceeds the fence's 30s bound (measured 33.2s wall on 2026-12-04) and BOTH candidates came back `REFUSED_ENUMERATION_ERROR` / reason `root_discovery_failed` — even though that same discovery had already enumerated 52 repos and 50 registered /tmp worktrees. The workable forms are: root the fence AT the candidate (`--root <candidate>`) so the candidate sits inside the discovered population, or pass `--census <file>` with a path field so membership is evaluated against a supplied registry. Record WHICH form was used — the receipt's `# flags:` / `# sources:` lines already carry it. The default-roots run that returns `not_root_attributed` is a VACUOUS refusal (the candidate is outside the fence's discovered population) and is NOT by itself a block; the membership authority for such a candidate is the raw registration store per the 2026-12-03 note (guard (a) over the INCLUSIVE registry). A vacuous refusal is REPLACED by a substantive evaluation, never by skipping the fence: the candidate still needs a real `FENCE_OK` from the rooted or census run, and a substantive refusal (`REFUSED_PROTECTED`, `REFUSED_LINKED_WORKTREE`, `REFUSED_REGISTERED_WORKTREE`, or an enumeration error on the rooted run) still blocks. Two failure modes this subsection exists to prevent: treating the vacuous refusal as a hard block and dropping a front-door-authorised reclaim; or ignoring the fence and removing the guard entirely.
<!-- END ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) -->

> **THE DEPTH IS PART OF THE CONTRACT.** The fence's default `--max-depth` is **4** — it was 3, and 3 was a false-clear configuration: on this host it derived 12 roots and missed 19 registered worktrees including 7 main checkouts. A nesting deeper than 4 requires an explicit `--max-depth`; the envelope pins `--max-depth 4` explicitly and never relies on the default. `/home/nea/Code` is a load-bearing root — never drop it.

Note that clause (2) refuses a `.git`-file path even if its registration has since been pruned — that is why the rule is "refuse iff", not "skip registered worktrees".

Post-B1 (implemented this round, with receipt): the fence refuses on EQUALITY OR COMPONENT-WISE DESCENDANT, not on exact match alone. A descendant check also refuses legitimate lane-scratch trees nested UNDER a registered worktree (base-extract clones, `-base` clones) — that is the SAFE direction and is now the IMPLEMENTED behaviour, a CHANGE in sweep behaviour. The accepted consequence stands: lane-scratch trees nested under a registered worktree are refused even when they are disposable. Do not silently revert the fence to exact-only matching.

The fence is READ-ONLY BY CONSTRUCTION and FAILS CLOSED: any error while deriving the repo set or listing a repo REFUSES the affected candidates rather than narrowing the set. The code is the authority — if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix — and **a destructive rule enforced only in prose is not a rule**: that is why the refusal lives in `scripts/maintenance/disk_sweep_fence.sh` and not only here.

- **(0) REFUSED_PROTECTED** - if the candidate is (or is under) a protected path, or its basename is `system.img` or matches `*.qcow2`, refuse with `REFUSED_PROTECTED` / reason `protected_path` (exit 4). The protected set is host-keyed via `scripts/maintenance/disk_sweep_host_facts` (no off switch): on the `nea` host it is `/home/nea/reclaim-archive`, the Android `system.img`, the AVD `*.qcow2`, and `/home/nea/opt/vkey-signing`; on this Mac host it is the live install/demo/cache/mod trees; plus the universal basename backstop (`system.img`, `*.qcow2`) and additive `--protected`. The sh fence and the daemon-side fence resolver resolve from the SAME source (one shared facts file).
- **(2) REFUSED_LINKED_WORKTREE** - a `.git` that is a FILE means a linked worktree; refuse the candidate. (`git worktree add` writes a `.git` FILE pointing at the admin dir; a standalone clone has a `.git` DIRECTORY.)
- **(3) REFUSED_REGISTERED_WORKTREE** - if the candidate is EQUAL TO or a COMPONENT-WISE DESCENDANT of a path in `git worktree list --porcelain` across the derived house repos, refuse the candidate - REGARDLESS of class match.
- **(4) FENCE_OK** - otherwise.
- A class rule is NEVER sufficient on its own. No class may approve a candidate that a registration check refuses.

**Name-mate stem rule (fence 4(b)):** the stem is the candidate basename with its LAST hyphen token removed (e.g. `cs-live-qa` -> `cs-live`); a candidate whose basename has no `-live-` token keeps its full basename as stem, so `cs-build` is NOT a name-mate of `cs-live-qa` by design (different stems). Family matching is substring-per-component and over-keeps (fail-safe): a window applies when the candidate path contains the declared family token, and declared families are matched as substrings of path components.

**The house-repo set is DERIVED, never hardcoded.** It is not only the ensemble repo: `/home/nea/ensemble-src` AND `/home/nea/Code/vkey` (18 registered worktrees as of 2026-12-01, per `git -C /home/nea/Code/vkey worktree list --porcelain` — this 18 is the POST-removal count after the 07:02:45Z-07:10:27Z window; the 72 is the PRE-removal count at 05:14Z; the live value is measured at run time) plus the other Code repos. Derive the set at run time.

**"Worktrees are report-only" is enforced by the classifier, not by a briefing.** A refusal is recorded in the actions/receipt log, so the sweep's own receipt shows what it skipped - today's damage was invisible in the receipt.

**No worktree may ever be registered under `/tmp`.** `/tmp` scratch is an approved regenerable class, so a `/tmp` cleaner can take a registered worktree.

## PROTECTED SET - extended, never reclaimable (host-keyed)

The protected set is resolved from `scripts/maintenance/disk_sweep_host_facts` (single source of truth shared by the sh fence and the daemon). On an unresolved host key, an empty protected list, or a malformed facts source the fence REFUSES EVERY candidate (fail-closed) and never falls through to an empty set. The protected set above (`9router*`, `v0*sidecars-preserved`, systemd/snap-private, `.X11-unix`) is extended by the host-keyed entries:

| Protected path | Size | Why |
|---|---|---|
| Android `system.img` | 4.31 GB decimal (4,306,501,632 B) | REQUIRED by the vkey project - the Android build environment |
| Android AVD `qcow2` | 2.08 GB decimal (2,082,471,936 B) | REQUIRED by the vkey project - the Android build environment |
| `/home/nea/reclaim-archive` | - | the archive root - reclaiming it destroys the recoverability of every archived removal |

No class rule, sweep class, threshold, or size heuristic may select these. They are excluded at the class level, BEFORE any matching. **The weekly sweep's protected set must include all three.**
## THE FENCE IS CODE, AND IT RUNS FIRST

The enforcement artifact is `scripts/maintenance/disk_sweep_fence.sh`, shipped in the release payload. In the install tree it lives at:

    /home/nea/agents-ensemble/current/scripts/maintenance/disk_sweep_fence.sh

`current/` is a symlink that moves on promote — the lane and the schedule must use the SYMLINK path, never a versioned one. The sibling in-flight detector ships beside it at `/home/nea/agents-ensemble/current/scripts/maintenance/disk_inflight_detector.py`; its fail-closed envelope is `/home/nea/agents-ensemble/current/scripts/maintenance/run_disk_inflight_detector.sh` (mode 100755).

<!-- BEGIN ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - fragment 2 of 3; NOT PRESENT IN THE v1.5.0 ROW. Normalisation: step (1) strips ALL THREE fragments of this block, then (2) revert "version: 1.7.0" -> "version: 1.5.0"; the block's full normalisation note sits on fragment 1 of 3. -->

## DETECTOR REACHABILITY — A BOUNDED READ-ONLY CENSUS IS NOT A BLAST

The rule that reads "never pass a live DB name" was aimed at the WRITE, not at the census. Its intent: it stops a WRITE or a BLAST against a live DB. It does NOT forbid a bounded READ-ONLY census. A prohibition that forbids the ONLY invocation that works is not a prohibition — it is an outage.

**THE SANCTIONED INVOCATION** is the detector with `--allow-db ensemble_prod`, the DB name taken from THE DAEMON'S OWN CONFIG (never from an unrelated checkout's `.env`). What makes it safe: SELECT only — no DDL, no DML; bounded rows; a bounded time window; a read-only transaction.

**THE TOPOLOGY — state it, because a wrong topology is what produced the contradiction:**
- the LOCAL SOCKET (localhost:5432) serves the DEV cluster — it holds dozens of scratch/dev DBs, including `ensemble_dev`, whose ledger is DIFFERENT from prod's;
- PROD is REMOTE — 10.44.0.2 (the daemon's own `POSTGRES_HOST`, per the daemon read-door lane) and 10.42.3.59 (per the registry);
- a census MAY read the PROD DB READ-ONLY. It may NEVER write to it.
So "no DB target" and "the class is on localhost" were NEVER in contradiction: no DB target and the class on localhost are two facts about DIFFERENT databases, and neither one is an obstacle to a read-only census.

**THE FALLBACK LADDER for a seat with no DB target (a cold seat: no `DATABASE_URL`, no `POSTGRES_*` in env):**
1. `--allow-db <db>` — the sanctioned invocation;
2. a bounded READ-ONLY query over the LOCAL SOCKET against the DEV cluster;
3. manual A0–A3 with the skip RECORDED as a skip + an anomaly filed.
A degraded leg is RECORDED as degraded, never silently substituted.

**A DETECTOR THAT CANNOT RUN IS A FINDING, NOT A NO-OP.** Measured 2026-12-04: the 13:07Z fire could not run the A-leg detector (cold seat — no `DATABASE_URL`, no `POSTGRES_*` in env), executed manual A0–A3 instead, and filed anomaly `938fd0a9`. The lane reports the missing detector as a GAP. It is never reported as a clean reading, never as "nothing in flight", never as a satisfied guard.

**SIBLING OWNERSHIP — routed, not applied here.** The source sentence ("`--allow-db`/DB-name is REQUIRED — wrapper passes DB name; detector refuses any DB not allowed; never pass a live DB name") and a "Live-only-host fallback" that runs the detector WITHOUT the DB argument live in the SIBLING skill `resource-threshold-response` (v1.2.2), NOT in this skill. That sibling needs the matching correction (replace the blanket prohibition with the intent, add the sanctioned invocation, add the topology, add the ladder). ROUTE IT: `route_to_lane` — this generation carries the doctrine; the sibling's own text is owned by its own lane.

<!-- END ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - fragment 2 of 3 -->

**CONTRACT MANDATE — the fence runs BEFORE any delete verdict.** Run the fence over the candidate set FIRST; append EVERY refusal line it emits to this run's actions log; only candidates the fence returns `FENCE_OK` for may receive a delete verdict. A candidate the fence refused MUST NOT be deleted, and its refusal MUST appear in the actions/receipt log — today's damage was invisible in the receipt, which is the defect.

The fence is READ-ONLY BY CONSTRUCTION: it never deletes, moves, or modifies anything, and it never invokes `git worktree remove`, `rm`, or `git clean`. Refusal is its only power.

RECORDED, NOT RE-VERIFIED: the payload directory's integrity is RECORDED by
the stage manifest (manifest.scripts_manifest per-file sha256 map +
manifest.scripts_tree_sha256 aggregate), but it is NOT re-verified at
promote - lib.sh's integrity_verify walks agents + frontend only. Adding
scripts/ to integrity_verify would widen the promote's integrity gate,
which is the Emperor's ceremony surface, and is outside this commission's
scope.

The fence FAILS CLOSED. It returns one of seven verdicts per candidate — `REFUSED_PROTECTED`, `REFUSED_ENUMERATION_ERROR`, `REFUSED_HOST_UNRESOLVED`, `REFUSED_LINKED_WORKTREE`, `REFUSED_REGISTERED_WORKTREE`, `REFUSED_LIVE_COMMISSION`, `FENCE_OK` — and any error while deriving the repo set or listing a repo REFUSES the affected candidates rather than narrowing the set. A fence that quietly drops a repo is the failure this artifact exists to prevent.

The house-repo set is DERIVED at run time and MUST include `/home/nea/Code/vkey` (18 registered worktrees as of 2026-12-01 — POST-removal count after the 07:02:45Z-07:10:27Z window; 72 is the PRE-removal count at 05:14Z; measure live at run time) — the projects table does NOT contain it. The fence prints the derived repo set and each repo's registration count so the receipt shows what was consulted.

## NEUTRALISATION OF A SUPERSEDED SENTENCE (ported 1.0.0 body)

The ported 1.0.0 body still carries, in the `### Fence recipe (all four fences apply to every deletion)` section, item 4, this sentence verbatim:

> 4. **Worktree disposition — REPORT ONLY** — a worktree qualifies as a removal candidate only when its HEAD is an ancestor of the current upstream tip AND its porcelain is clean AND nothing running holds a path inside it AND it is not part of a live commission. Dirt means sidecar-rescue (a durable copy with a sha manifest) or keep+flag. I never delete a worktree from this lane; I report the drift and route it.

That sentence's worktree-qualification claim is hereby marked **VOID**: a registered worktree NEVER qualifies as a removal candidate, regardless of HEAD ancestry, cleanliness, or commission status. The live-commission hard-keep above applies to EVERY deletion (worktree or not) — there is NO "no live-commission check for non-worktree paths". The shell fence (`scripts/maintenance/disk_sweep_fence.sh`) is the authority: if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix. On an unresolved host key, an empty protected list, or a malformed host-facts source the fence refuses EVERY candidate (fail-closed) and never falls through to an empty set.

## DISPATCH GRAMMAR - the commission text ends with the token

The in-flight detector recognises the typed token ONLY as the FINAL NON-EMPTY LINE of the commission text, matching `^kind=[a-z][a-z-]*$` exactly - nothing before it, nothing after it on that line, and **NO LEADING WHITESPACE** (the parser does `lines[-1].rstrip()` and NO `lstrip`, so an indented token is a miss). When this lane is dispatched, end the commission text with this as the FINAL non-empty line:

```text
kind=disk-cleanup
```

**The counter-examples, so the failure is recognisable:** a mid-string form (`COMMISSION — kind=disk-cleanup — …`) and an INDENTED form (four leading spaces before `kind=disk-cleanup`) both return `None` - an indented token is as invisible as a mid-string one. Either way the row is INVISIBLE to the detector FOREVER if it was created after `2026-12-01T05:52:43.970991Z`, because the legacy fallback is gated to rows created BEFORE that boundary ONLY. Trailing text after the token, the colon form (`kind: disk-cleanup`), uppercase, underscores, or digits are all `None` too.

<!-- END ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE -->

<!-- BEGIN ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - NOT PRESENT IN THE v1.5.0 ROW. Multi-anchor block delivered as THREE FRAGMENTS: this is fragment 1 of 3 (fragment 2 of 3 is anchored in THE FENCE IS CODE, AND IT RUNS FIRST; fragment 3 of 3 in WHOLE-CANDIDATE SECRET REFUSAL). Normalisation to recover the v1.5.0 source row byte-for-byte: (1) strip THIS block (all three fragments), (2) revert "version: 1.7.0" -> "version: 1.5.0" (the version line sits OUTSIDE this block, at line 2) => the v1.5.0 row byte-for-byte, (3) apply the 2026-12-04 (SIDECAR-CORRECTION) block's own three-step note, then the 2026-12-04 block's own three-step note, then the 2026-12-03 block's own three-step note, then the 2026-12-01 block's own two-step note. -->

## CLASSIFICATION — HEAD + agent_id + LOADED SKILL, NOT THE TAIL TOKEN

The `kind=` token on the commission's LAST line is NOT readable from a fire's seat. The only two instruments a fire holds show the FIRST 200 CHARACTERS of the commission (`job_messages`) or NO BODY AT ALL (`job_get`). The tail token is therefore STRUCTURALLY INVISIBLE to the classification leg — not merely untyped, not merely mis-formatted: unreadable by the only two instruments that exist. Measured 2026-12-04: two fires (13:07Z and 14:07Z) independently found the token structurally invisible, so the leg has only ever run on its keyword fallback — which calls ANY commission containing "worktree" or "reclaim" a cleanup lane.

**THE PRIMARY KEY IS THE HEAD.** Classify a commission by what a seat can actually READ:
1. the commission HEAD (its title / first line / opening clause) — readable through the SAME instrument that hides the tail, and it costs nothing;
2. the dispatching `agent_id` — a lane's own receipt names it;
3. the skill the receiving agent actually LOADED.
The HEAD names a lane's kind more honestly than a keyword scan: "RELEASE CUT + STAGE ONLY" is not a cleanup lane; "CROSS-TREE ARI ROOM" is not a cleanup lane; "FRESH WINDOW on the class your own receipt named" is a cleanup lane. A keyword scan cannot make those three distinctions — it matches "worktree" and calls all three the same thing.

**THE `kind=` TOKEN IS AN ADDITIONAL SIGNAL WHERE PRESENT — NEVER THE SOLE KEY.** Where a tail IS readable (an operator pasted the full body; a future instrument exposes the whole text), the token refines the class. It never carries the class alone.

**EVERY UNREADABLE TAIL IS IN FLIGHT (conservative).** A commission whose tail cannot be read is IN-FLIGHT unless the HEAD + agent_id + loaded skill positively place it elsewhere. An unreadable tail is never read as "not in flight" — same unknown-in-flight rule as the recency leg: UNKNOWN does not suppress.

**THE KEYWORD FALLBACK'S HAZARD IS NAMED, BOTH WAYS.** The fallback calls any commission containing "worktree" or "reclaim" a cleanup lane: a FALSE POSITIVE silences the alarm (a read-only commission counted in-flight suppresses a legitimate dispatch), and a FALSE NEGATIVE is the double-writer hazard (two lanes racing on ONE population is the `wt-base-c2` hazard). The fallback is a fallback, never the classifier.

**THE TOKEN-EMISSION GRAMMAR IS NOT VOIDED BY THIS SECTION.** The rule above that a DISPATCHER ends the commission with the token as the final non-empty line STANDS — the dispatcher still emits it, so any instrument that CAN read the tail sees it. What changes is the CLASSIFICATION side: how an EXISTING commission is identified when the tail cannot be read.

<!-- END ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - fragment 1 of 3 -->

## Contract

On dispatch I receive the sweep classes and fence paths; I return the canonical PD-4a result block (Central Maintenance System decisions log). I fill the schema; I never embed a copy of it.

- `metrics` carries BOTH `bytes_reclaimed` AND `inodes_reclaimed` (zero is a value, not an omission).
- `actions_taken` lists idempotent action ids or `none`; `evidence_paths` carries ABSOLUTE paths only — never inline artifacts.
- Populated classes are counted and classified, never blind-deleted; retention changes need an operator decision.
- Counts are a dated snapshot, never constants — I re-measure live before acting.

### Settle credit — what the watchdog's settle reads from my report

The disk watchdog's settle parses my result block and books the reclaimed bytes (runbook: `docs/runbooks/disk-watchdog-lane-settle.md`). Four facts bind the block I return:

- `metrics.bytes_reclaimed` is the ONLY byte field the settle's parser credits from my report — it MUST be present, even when it is zero (an absent field settles as a no-op).
- The split keys refine the credit: `bytes_deleted` wins outright; `bytes_reclaimed` reported together with `bytes_archived` credits `bytes_reclaimed - bytes_archived` (so my `bytes_reclaimed` is the INCLUSIVE sum, deleted + archived); `bytes_reclaimed` on its own is credited verbatim as legacy-uncorroborated; `bytes_archived` alone credits NOTHING — a same-filesystem move frees zero bytes and is never a reclaim.
- A NON-EMPTY `actions_taken` is mandatory for a productive settle: an empty action list forces a `no-op` settle whatever the byte figure says. Real action ids go here when bytes were actually deleted; `none` only when nothing was removed.
- The lane the settle credits is the lane whose dispatch is anchored (the watchdog's own rule-6 anchor row, or a dispatch-ledger lane whose commission's final line carries `kind=<token>`) — the supply path is the runbook's, not mine to invent.

## Focus areas

1. Empty scratch classes — sweepable within the fence.
2. Populated retention classes — classify, count, protect evidence pointers.
3. Open-by-process check — re-run before each rm batch.
4. Reclaim totals — bytes and inodes, both reported.

## Recommendation routing

- `auto_fix_now` — safe, bounded, in-lane deletions already executed.
- `needs_emperor_word` — retention-policy changes or populated-class deletions.
- `route_to_lane` — a fix owned by another lane or by the minting source.

## Mandatory output format

The canonical PD-4a result block with status `ok|degraded|failed` and a one-line summary.

## Weekly procedure

**Measure.** `df` for bytes and `df -i` for inodes, BEFORE anything is deleted. Enumerate the scratch classes under the sweep root, count each class, and count the hbk family members as EMPTY versus POPULATED. The before-totals for bytes AND inodes are both required — my `metrics` carries `bytes_reclaimed` AND `inodes_reclaimed`. Every number is re-measured live in this run; published counts are a dated snapshot, never constants.

**Act.** Fenced, inside a worker child — never from the seat. Build the protect-list, scan candidates for recency, run the open-by-process sweep immediately before each rm batch, and delete only explicit-class pathspecs that pass every fence. A mktemp-fenced DRY-RUN comes first. hbk members: delete EMPTY ones only, KEEP every populated diagnostic. Worktrees: report drift only, never delete.

**Report.** Bytes AND inodes reclaimed (before/after), the candidates I kept and why, the protected-set hits, and the worktree drift list — then the result block.

### Fence recipe (all four fences apply to every deletion)

1. **Recency subtree scan** — `find <p> -newermt <now-48h> -print -quit` over the candidate subtree; delete only zero-hit candidates. The top-level mtime is insufficient — the scan is per-ENTRY inside the subtree.
2. **Open-by-process sweep** — walk the running processes' open file descriptors plus their working-directory, executable, and root links; run it IMMEDIATELY BEFORE each rm batch, and skip any candidate a live process still holds open. A file held open by a live process is never deleted.
3. **Evidence-pointer protect-list** — grep the candidate path across the evidence directories, the shared planning directories, and the documentation directories; every hit adds the candidate to the protect-list and it is kept.
4. **Live-commission hard-keep (applies to EVERY deletion, not only worktrees)** — a candidate is KEPT (refused) when ANY of: (a) it belongs to a live commission's family (default name convention `*-live-*` on any path component/basename, always on, plus families declared via `--live-commission`/`--live-commissions-file`/`DISK_SWEEP_FENCE_LIVE_COMMISSIONS`); (b) a name-mate sibling under the same parent is held open by a running process (cwd, fd, executable, or root link) — the `cs-live-build` ↔ `cs-live-qa` shape; if process inspection (lsof) is unavailable or fails, (b) FAILS CLOSED (treat as held → keep) and the verdict says so; (c) any entry inside the candidate subtree was written/modified inside a live commission's active window [start, end=now or declared end] — per-ENTRY scan, top-level mtime is not sufficient. Malformed live-commission input is a usage error (exit 2): nothing is classified OK. The existing open-handle check still applies on top.

Always on top of the four: never operate from the canonical checkout (it is never a sweep target); a mktemp-fenced dry-run before any real deletion; explicit-class pathspecs only, never a glob-wide removal; bytes AND inodes measured before AND after.

### Sweep classes and the protected set

Consumer classes I enumerate, and sweep where the fences pass: lane scratch trees; full-repo base-extract clones; mktemp trees; shakedown-fleet-* trees; pytest-of-nea roots (the newest-3 plus the current root are KEPT); `_MEI*` PyInstaller extraction dirs (stale ones only); node compile-cache and editor log trees.

KEPT classes: `skillfix*` (paused skill-keeper incident family — the fix lane owns it) and `cn-review2-BSntpd` (live lane working directory).

NEVER touched — the protected set: `9router*` (user-owned), `v0*sidecars-preserved` (ceremony sidecars), `systemd`/`snap-private` trees, and the `.X11-unix` family.

### hbk class rules (pre-fix contract)

- `ensemble-hbk-err.*` — EMPTY members are swept.
- `ensemble-hbk-verify.*` — EMPTY members are swept; a POPULATED member carries diagnostics and is RETENTION, never a blind-delete. It is counted and classified, and a retention-policy change needs an operator decision.
- `ensemble-hbk-velapsed.*` — EMPTY members are swept.
- legacy `ensemble-hbk-verify.<pid>` — same treatment: empty is swept, populated is kept.

### Containment note (leader ruling, 2026-11-22)

> "Lane-1 sweep is designed for the PRE-fix contract (empty ensemble-hbk-* files exist and are swept); NO gating dependency on the sibling hbk fix (c4b322b03, not yet on origin/latest) landing. Containment re-checked at rebase/tag time per BR-20." (Authority: lane leader, 2026-11-22.)

I sweep empty members whether or not the sibling fix that stops minting them has landed.

<!-- BEGIN ADDED 2026-12-03 BY THE DISK-LEVERS STAGE LANE (sonic commission disk-levers-stage) - NOT PRESENT IN THE v1.1.0 ROW. Three-step normalisation to recover the v1.0.0 source row: (1) strip THIS block, (2) revert "version: 1.2.0" -> "version: 1.1.0" (the version line sits OUTSIDE this block, at line 2) => the v1.1.0 row byte-for-byte (sha256 b7a23d9415e693e4286f4d9f25d01b25ec2391ada701d25663ffca73d8521e72, 23,563 B), (3) apply the 2026-12-01 block's own two-step note. -->

Evidence base: the 2026-12-03 critical disk cleanup run token `disk-cleanup-20261203T005441Z` — real absolute path `/home/nea/ensemble-src/.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/` (this evidence tree lives ONLY in the SOURCE checkout `/home/nea/ensemble-src`; it does NOT exist under the install root — P5B F3 recurrence; never reference it as an install-root path). Every claim below cites the file it came from; numbers are the receipt's, measured live that run.

## INCLUSIVE CENSUS (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §CORRECTIONS; census-summary.txt)

The membership registry is counted INCLUSIVELY — house repo roots AND /tmp repo roots, deduped. Measured 2026-12-03: house_repo_roots=132, tmp_repo_roots=427, all_repo_roots=559; worktree_paths_all=506 unique (house 131 unique; delta_inclusive_minus_house=375 = tmp-homed registered worktrees); registry_blocking_failures=0; inclusive read 0.90 s vs house-only 0.31 s. A house-only census misses all 375 /tmp-homed registrations, so every membership verdict in this lane is evaluated against the INCLUSIVE registry, never the house-only set. ⚠ CONTRADICTION, FLAGGED NOT RECONCILED: the commissioning text said "~744 registered /tmp worktree paths"; the receipt's census says 375 /tmp-homed and 506 unique total. The receipt's numbers are authoritative here; a "~744" figure must never be restated as fact.

## THE FENCE'S SCOPE IS REGISTRY INTEGRITY, NOTHING MORE (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §FENCE; fence-sweep-summary.txt)

The house-registry fence leg was a REGISTRY-INTEGRITY proof, not a deletion licence: the fence refused 131/131 house candidates (112 `git_is_file` + 19 `registered_worktree`), `fence_ok=0`, repos=19 — integrity holds and NOTHING was authorised by it. A /tmp path is `REFUSED_ENUMERATION_ERROR` by construction (the fence classifies only paths attributable to its DISCOVERED house roots), so the fence authorises nothing in /tmp either way; no /tmp deletion is or was grounded in a fence verdict. The only authority for /tmp membership is guard (a) over the INCLUSIVE registry. Passing the fence remains necessary, never sufficient (see the registration fence above).

## NEUTRALISATION OF A SUPERSEDED SENTENCE (2026-12-03)

The preserved mandate above still carries, in the REGISTRATION FENCE section, this sentence verbatim:

> A candidate receives a delete verdict ONLY if the fence returns `FENCE_OK`. … A candidate the fence refused MUST NOT be deleted, and its refusal MUST appear in the actions/receipt log.

That sentence is hereby marked VOID for candidates OUTSIDE the fence's DISCOVERED (house) population. For /tmp paths the fence verdict is `REFUSED_ENUMERATION_ERROR` by construction, so it is vacuous there, and the authority is guard (a) over the INCLUSIVE registry — the 844 /tmp removals of the 2026-12-03 run are grounded in guard (a), NOT in a fence verdict. Inside the fence's population the sentence stands unchanged: only `FENCE_OK` may receive a delete verdict and a refused candidate is never deleted. This does not relax anything inside the fence's population; it only records that the fence's refusal set is bounded by its discovery (see THE FENCE'S SCOPE IS REGISTRY INTEGRITY, NOTHING MORE above).

## MANIFEST-BEFORE-REMOVE AND THE ESCAPING DEFECT (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §MANIFEST)

Write every candidate's manifest row (all guard verdicts) and fsync it BEFORE any `rm`; the removal pass only appends `removed_at_utc` + `df_used_bytes_after`. The 2026-12-03 run proved why: the first removal pass wrote a multi-line `rm` stderr (Go-cache Permission-denied lines) into the `reason` cell WITHOUT tab/newline escaping, and the next full-file rewrite re-parsed those lines as rows — inflating the manifest to 16,081 rows (9,644 garbage). The invariant check caught it (row count + NF histogram + unique-path count). Rebuilt from the authoritative sources — guard-log-class1.txt + guard-log-class2.txt (11 + 6,425 = 6,436 decision lines) plus removal-log.txt — with strict escaping: 6,436 data rows (REMOVE=844, EXCLUDE=187, REMOVE-NOT-REACHED=5,405), zero malformed. Lessons: escape every cell (a multi-line stderr never enters a TSV cell raw); write + fsync before any rm; re-verify invariants (row count, NF histogram, unique paths) after every rewrite.

**MANDATORY COLUMN `btime_utc`.** Every candidate row carries `btime_utc`, sourced from `stat -c %W` on the candidate; a `0` (birth time unavailable) is recorded as `unavailable`, NEVER as an epoch (never `1970-01-01T00:00:00Z`, never `0`). Rule: a manifest without btime can BOUND a remainder but cannot ATTRIBUTE it; mtime is the listing's last change, not the candidate's birth. Measured 2026-12-04 (reclaim-wave close-out, job 5942cb78): 5.679 GiB of the run's remainder stayed BOUNDED but UNATTRIBUTED because the manifest rows carried no btime — the AGE FLOORS rule already requires reporting content_mtime_age AND btime_age for the floor decision, but the manifest schema did not carry it, so the per-candidate birth evidence needed to attribute the remainder did not exist.

## CLASS EXHAUSTION IS NOT THE THRESHOLD (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §STATUS; receipt-exclusion-agg.txt)

The eligible class was EXHAUSTED before the threshold was reached: the remaining tail was 5,405 dirs / 1,921,230,967 B (1.79 GiB), largest single dir 1,851,392 B (1.766 MiB / 1.851 MB, read from the manifest's bytes column over REMOVE-NOT-REACHED rows; the receipt's "1.87 MB" is a rounded-up figure) — less than ~35 min of measured concurrent writer consumption. The lane stopped and reported (status degraded) instead of substituting another class. "Threshold not reached" and "class exhausted" are different findings; report which one actually happened.

## df CEILING vs TRUE RATIO (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §df, §STATUS)

`df` Use% is ceiling arithmetic, not the reclaim denominator: this run moved Use% 95→91 while the true ratio used/(used+avail) moved 94.46%→90.17%. The stop rule is on the TRUE ratio — ≥90% ⇒ degraded — so the run ended at 90.17% true (91% displayed) and was recorded degraded. Report both numbers; never let the friendlier ceiling percentage decide the status.

## WHOLE-CANDIDATE SECRET REFUSAL (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §EXCLUSIONS; receipt-exclusion-agg.txt)

Guard (d) — MATCH-MODE TABLE. This table MIRRORS the fence's code (`scripts/maintenance/disk_sweep_fence.sh`). If they differ, the code wins and this table is the defect to fix.

| Pattern | Match mode |
|---|---|
| `.env` | exact |
| `.env.*` | glob (any depth, per the 2026-12-04 D3 ruling) |
| `keystore*` | PREFIX |
| `id_rsa*` | PREFIX |
| `*.pem` `*.key` `*.p12` `*.pfx` | SUFFIX |
| `local.properties` | EXACT, no leading dot |
| `.netrc` | exact |
| `*.keystore` `*.jks` | SUFFIX |

<!-- BEGIN ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - fragment 3 of 3; NOT PRESENT IN THE v1.5.0 ROW. This fragment OPENS with the `*.keystore` `*.jks` | SUFFIX row it adds to the MATCH-MODE TABLE directly above these markers (PATCH (B): rows are ADDED; no existing row is altered or removed) — that row is PART of this fragment and is stripped with it. Normalisation: step (1) strips ALL THREE fragments of this block, then (2) revert "version: 1.7.0" -> "version: 1.5.0"; the block's full normalisation note sits on fragment 1 of 3. -->

Found 2026-12-04 by reading the fence code: no rule covered it in prose OR code — the suffix list was `.pem`/`.key`/`.p12`/`.pfx` only, and the `keystore*` PREFIX rule does NOT match `release.keystore` (a suffix). This table MIRRORS the code, so THE CODE MUST GAIN THE RULE TOO OR THIS ROW IS A WISH: the `scripts/maintenance/disk_sweep_fence.sh` change is ROUTED (`route_to_lane`), because a prose rule the code does not implement is not a rule. Until the code carries it, a `*.keystore` / `*.jks` hit is a REPORT and a STOP — never a clean.

**GUARD (d) IS PROSE-ONLY UNTIL IMPLEMENTED IN `disk_sweep_fence.sh`** — a secret-class hit in a /tmp candidate is a REPORT and a STOP, never a deletion verdict (front-door ruling, 2026-12-04). Guard (d) has NO shipped executable implementation: it lives in prose only, in per-run uncommitted evidence scripts, in no git ref and no release. And the fence has NO /tmp authority (`REFUSED_ENUMERATION_ERROR` by construction), so for a /tmp population the secret screen is prose in an agent's instructions — it is not a guard. A destructive rule enforced only in prose is not a rule; until the code ships it, the disposition for a secret-class hit in /tmp is REPORT + STOP, never deletion.

<!-- END ADDED 2026-12-04 (REACHABILITY-KEYSTORE-CLASSIFICATION) - fragment 3 of 3 -->

A credential census MUST use these match modes: an exact-basename sweep is blind to every suffix and prefix member, and a sweep that cannot see a pattern cannot clear it. Measured 2026-12-04: the earlier comma-union prose omitted `.p12`/`.pfx` and read as if every member were basename-exact, so an exact-basename census could not have seen `*.pem` at all — and it did not. The code matches `local.properties` EXACTLY with NO leading dot; the leading-dot `.local.properties` form (as written in the D3 ruling) is NOT matched by the code — the code is the authority. 113 dirs / 48,612,633,102 B (45.274 GiB) refused WHOLE-CANDIDATE, at ANY depth: a secret hit anywhere inside the candidate poisons the whole candidate — a benign first hit does not narrow the scan; the receipt's example is `/tmp/w7-packs/base/.env.example`, and the whole candidate was still enumerated before its verdict. Delta note: the receipt records the union and the whole-candidate rule with that example; it does NOT carry a "keystore.properties deeper in the same candidate" worked example — the `keystore*` pattern is in the union, the worked example is not. Secret-class subtrees need their own mandate; never split a poisoned candidate's interior (class granularity = top-level dirs only).

## PER-REMOVAL LIVENESS AND _MEI DIRS (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §FENCE, §CORRECTIONS; guard-log-class2.txt:6548; proc-references-class2.txt:28-30)

Fresh inclusive registry re-read immediately before EVERY single removal (0.86–1.02 s measured per read; parallel, `timeout 10` per repo), plus a /proc reference scan. That gate kept a MAPPED PyInstaller dir alive: `/tmp/_MEIkoruQe` is held by the running frozen daemon — guard-log-class2.txt:6548 verbatim:

    EXCLUDE /tmp/_MEIkoruQe bytes=158866907 newest=[2026-11-23+16:46:51.8936939250 /tmp/_MEIkoruQe/websockets-16.0.dist-info/top_level.txt] a=[pass] b=[EXCLUDE:live ref /tmp/_MEIkoruQe/base_library.zip] c=[pass] d=[EXCLUDE:secret-class file /tmp/_MEIkoruQe/certifi/cacert.pem] e=[pass]

and proc-references-class2.txt:28-30 lists `/tmp/_MEI9Yr4NA/base_library.zip`, `/tmp/_MEI9Yr4NA/libpython3.14.so.1.0`, `/tmp/_MEIkoruQe/base_library.zip` as live references. A `_MEI*` dir with a live ref is EXCLUDED by guard (b) regardless of class — "stale ones only" (Sweep classes, above) is enforced by the liveness gate, not by age arithmetic alone.

## 2026-12-03 RUN OUTCOME (.agents/maintenancer/RESULTS/evidence/disk-cleanup-20261203T005441Z/receipt.md §STATUS, §REMOVED, §POST-STATE)

844 paths removed; gross 11,325,969,114 B apparent (+301,844,716 B pre-authorization partial) = 10.829 GiB gross / 9.846 GiB net df delta; 75,916 inodes freed. Registry integrity: the 844 removed paths intersect the registry 0/0 before AND after. Final status: degraded (true ratio 90.17% ≥ 90% — see df CEILING vs TRUE RATIO above).

<!-- END ADDED 2026-12-03 -->
<!-- BEGIN ADDED 2026-12-04 BY THE SKILL-KEEPER (owner-ruled) - NOT PRESENT IN THE v1.2.0 ROW. Three-step normalisation to recover the v1.2.0 source row: (1) strip THIS block, (2) revert "version: 1.3.0" -> "version: 1.2.0" (the version line sits OUTSIDE this block, at line 2) => the v1.2.0 row byte-for-byte, (3) apply the 2026-12-03 block's own three-step note and then the 2026-12-01 block's own two-step note. -->

Evidence base: the 2026-12-04 disk-cleanup run token `disk-cleanup-selfcontained-20261204T072000Z`. Four gaps in v1.2.0 produced real divergence in that run, plus one performance defect in the Tier-2 sole-copy search. Every number below is measured from that run; the four rules are owner-ruled.

## TIER-2 SOLE-COPY — RELATIVE-PATH MATCH, BASENAME FALLBACK, AND THE SEARCH BOUND

A Tier-1 secret hit (any credential-pattern file anywhere inside a candidate) POISONS THE WHOLE CANDIDATE — see WHOLE-CANDIDATE SECRET REFUSAL above; that rule is unchanged. Tier 2 asks a narrower question of the credential file itself: does ANOTHER instance of that credential exist elsewhere on the host? If YES, the candidate is ADDRESSABLE (removing it does not destroy the credential). If NO, the candidate is LOCKED (it holds the SOLE COPY — keep it, flag it, never remove it).

**THE MATCH RULE — RELATIVE PATH FIRST.** A "same credential elsewhere" hit must match the SAME RELATIVE PATH: the credential file's path RELATIVE TO THE CANDIDATE ROOT (e.g. candidate `/tmp/w7-packs`, file `base/.env` => relative path `base/.env`). Two files match when their candidate-relative paths are IDENTICAL. Matching on the ABSOLUTE path is meaningless (every file has a distinct absolute path); matching on any other path string is a false-negative generator.

**THE BASENAME FALLBACK — ITS TRIGGER IS EXPLICIT.** Fall back to same-BASENAME matching ONLY when the relative path CANNOT BE ESTABLISHED, i.e. when the hit came from a source that carries no candidate-relative path at all: a bare file listing; a `find` without `-printf '%P'`; an archive member name; a path outside any candidate root; or a file whose containing candidate root is unknown. The fallback is NOT a convenience for "the relative path did not match" — that is the ONLY sanctioned trigger. When the relative path IS establishable and does not match, the verdict is NOT-A-COPY (no basename sweep). NEVER silently widen a failed relative-path match into a basename search: that widening is exactly what made one lane and an independent adjudicator disagree in the 2026-12-04 run, and that disagreement decided whether two candidates (4.22 GiB) were addressable or locked. The skill's silence is what let them diverge.

**THE SEARCH BOUND MUST BE STATED AND ITS SUFFICIENCY ARGUED.** The sole-copy search is NOT "search /". It is scoped, and the scope is stated in the receipt: the candidate's PARENT FILESYSTEM, plus the KNOWN REPO ROOTS (the derived house-repo set and the /tmp repo roots of the inclusive census), plus any additional root the operator names explicitly. The receipt MUST state: the exact roots searched, the bound applied (depth and any time/count cap), and WHY THAT BOUND IS SUFFICIENT for this candidate — i.e. the argument that a copy of this credential cannot exist outside the searched roots.

**AN INCOMPLETE SEARCH MAY ONLY LOCK; IT MAY NEVER CLEAR.** A bounded or capped walk that found nothing has NOT proven a sole copy — it has proven only that the copy is not within the bound. So the tier-2 verdict ADDRESSABLE (permissive) requires a COMPLETE search over the stated roots, or a stated completeness argument for those roots. An incomplete search yields LOCKED (keep+flag) and the receipt marks it `measurement: incomplete` — never a clean "sole copy" verdict. A capped search is a refusal waiting to happen.

**THE COST BOUND, STATED NOT HIDDEN.** A complete walk of / measured 264 s (6,435,276 files) in one implementation and ~8 min in another; the earlier 120 s CAPPED full-/ search produced TWO SPURIOUS REFUSALS that a complete walk then CLEARED. A cap may keep the lane inside its deadline ONLY with (i) the cap stated, (ii) the completeness argument stated, (iii) the conservative-only rule above, and (iv) the receipt marking the tier-2 result `measurement: incomplete`. Report the search cost; never hide it behind a cap.

## RESTORE-PROVEN SIDECAR (dirty candidates) — THE MANDATORY FORM

The Fence recipe item 4 sentence "Dirt means sidecar-rescue (a durable copy with a sha manifest) or keep+flag" is SUPERSEDED by the owner ruling of 2026-12-04: for a DIRTY candidate that is to be removed, the ONLY permitted rescue is a RESTORE-PROVEN SIDECAR as specified here. "Keep+flag" remains available ONLY when the sidecar cannot be built — and then the candidate is NOT removed. A sidecar that is merely a COPY is not a rescue; it is a rescue only if it is PROVEN RESTORABLE, and the proof PRECEDES the removal.

**THE SIDECAR CARRIES ALL NOVEL DATA.** For every repo inside the candidate that has ANY unpushed commit: `git -C <repo> bundle create <sidecar>/bundles/<repo-relpath>.bundle --all`. A repo with NO REMOTE has ALL of its commits unpushed — treat it as having unpushed commits and bundle it. A repo whose every commit is already pushed needs no bundle. Plus, for every dirty file in every repo in the candidate: the file CONTENT, at its RELATIVE PATH, under `<sidecar>/dirty/<repo-relpath>/<relative-path>`. Plus every stash: `git stash show -p --include-untracked` exported to `<sidecar>/stashes/<repo-relpath>/<stash-ref>.patch`, with the stash list recorded. Untracked-and-ignored files are NOVEL DATA too when they are not regenerable — carry them, or list them in the RECEIPT as NOT CARRIED with the reason.

**THE PROTECTED ARCHIVE ROOT AND ITS NAMING.** The sidecar lives under the PROTECTED archive root (`/home/nea/reclaim-archive` — PROTECTED, never reclaimable, never swept) at `/home/nea/reclaim-archive/<tree-path>-<timestamp>-<sha256>/`, where <tree-path> is the candidate's path with `/` replaced by `-`, <timestamp> is the UTC run stamp, and <sha256> is the sha256 of the sidecar's own content digest (the MANIFEST.sha256 digest). The sidecar directory is NEVER RECLAIMED — it is the archive's permanent record and is excluded from every sweep class by construction.

**THE CONTENTS.** `MANIFEST.sha256` — one `<sha256>  <relative-path>` line per carried file and per bundle, covering EVERY novel datum; this is the integrity contract the restore proof is checked against. `RECEIPT.md` — NAMES WHERE EACH OWNER'S DATA NOW LIVES: for every repo in the candidate, the bundle path and the dirty-delta path, plus the stash paths, plus the sha256 of each artefact. A RECEIPT that does not name the destination of a datum is an INCOMPLETE receipt and the candidate is NOT removed. `bundles/`, `dirty/`, `stashes/` — the payload.

**BROKEN SYMLINKS INSIDE A DIRTY DELTA — HASH THE TARGET, NOT A FILE.** A broken symlink cannot be opened, so hashing it as a file fails or hashes the wrong file. For a symlink the recorded sha256 is the sha256 OF THE READLINK TARGET STRING (`readlink <p>` -> sha256 of those bytes), and the manifest line records it as a symlink with its target — never a file digest. Hashing an opened file for a broken symlink silently records the WRONG digest, and the restore proof then proves nothing.

**THE RESTORE PROOF PRECEDES THE REMOVAL.** Order is mandatory: build the sidecar -> fsync -> write the manifest -> PROVE -> REMOVE. (1) EXTRACT the sidecar into a SCRATCH DIRECTORY OUTSIDE THE CANDIDATE — never inside it; extracting into the candidate proves nothing about the candidate's own removal. (2) VERIFY every MANIFEST.sha256 line against the extracted copy (`sha256sum -c`). (3) VERIFY the ref set (below). (4) ONLY THEN remove the candidate, and only then record the removal. A candidate whose restore proof fails or is skipped is NOT removed.

**REF COMPARISON — FILTERED SUBSET, NOT RAW EQUALITY, NOT INTERSECTION.** RAW `for-each-ref` equality FAILS SPURIOUSLY: `git clone` ADDS `refs/remotes/origin/*` to the restored repo, so a restored repo legitimately holds MORE refs than the original. Comparing only the INTERSECTION of original and restored refs SILENTLY PASSES WHEN AN ORIGINAL REF IS MISSING — the exact loss the proof exists to catch. The correct test is a FILTERED SUBSET: EVERY ref in the ORIGINAL must be present in the RESTORE with an IDENTICAL sha, and clone-generated refs are EXCLUDED BY NAME (`refs/remotes/origin/*`). Formally, for each ref R in the original: R is present in the restore AND sha(original, R) == sha(restore, R). Extra refs in the restore are ignored ONLY if clone-generated (`refs/remotes/origin/*`); any other extra ref is REPORTED, never silently ignored.

## AGE FLOORS — CONTENT MTIME WITH .git PRUNED, PLUS BTIME; REPORT BOTH READINGS

The recency gate (Fence recipe item 1, `find <p> -newermt <now-48h> -print -quit`, and the 48h recency gate under Idempotency and limits) decides on RAW mtime. That basis is CONTAMINATED: the lane's own `git status` scan REWRITES `.git/index`, and `.git/index` is a descendant of the candidate. Measured: a 23.89 h old pytest root read as 0.37 h old on raw max-descendant mtime — the floor was DEFEATED by the lane's own housekeeping.

**THE MEASUREMENT BASIS.** An age floor is measured on (a) CONTENT mtime — the MAX mtime over the candidate's descendants with `.git` PRUNED at every level — and (b) BTIME where the filesystem exposes it (`stat -c %W`; 0 or unavailable => say so). BOTH READINGS ARE REPORTED, e.g. `content_mtime_age=23.89h btime_age=24.10h` — never a single number with an unstated basis. The CONTENT-mtime reading is the one the floor decision uses; the btime reading is reported alongside it as corroboration, and as the fallback where content mtime is unavailable or suspect.

**WHAT THE CONTAMINATION LOOKS LIKE.** Raw max-descendant mtime with no `.git` prune, taken after the lane's own `git status`, gave 0.37 h on a 23.89 h root. Any age figure that includes `.git/index` (or any other lane-written file under `.git`) is INVALID for the floor. Do not use a raw figure to argue a candidate is FRESH — that is the dangerous direction, since a fresh reading clears the floor and permits deletion — and do not use it to argue a candidate is STALE either. Recompute on the content basis and report both.

## REGISTRY DIFF AUTHORITY — THE VERIFIER'S RE-ENUMERATION IS THE COUNT; AN ADMIN-DIR COUNT IS NOT A DIFF

A registry diff is NOT proven by counting the members of an admin dir. The AUTHORITATIVE leg is the VERIFIER'S MEMBER RE-ENUMERATION: the independent re-read of the membership registry (`git worktree list --porcelain` across the inclusive repo set) enumerating MEMBERS and comparing them against the manifest's removed set.

Anomaly `76df496d` (2026-12-04): the executor's diff read "0 members killed" while 292 SELF-CONTAINED members had died. The admin-dir count cannot see a member whose gitdir was self-contained inside the removed tree, because that member's admin entry lived INSIDE the tree that was removed — the count and the tree died together. An admin-dir count is NOT a diff and must never be reported as one.

RULE: a removal pass reports its registry impact ONLY from a verifier re-enumeration run AFTER the removal, and reports all three numbers — `registry_members_before`, `registry_members_after`, and `removed_registry_members` computed as the set difference of those two re-enumerations. If the re-enumeration cannot be run, the impact is UNKNOWN — never "0 killed".

<!-- END ADDED 2026-12-04 -->
<!-- BEGIN ADDED 2026-12-04 (SIDECAR-CORRECTION) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.3.0 ROW. Three-step normalisation to recover the v1.3.0 source row: (1) strip THIS block, (2) revert "version: 1.4.0" -> "version: 1.3.0" (the version line sits OUTSIDE this block, at line 2) => the v1.3.0 row byte-for-byte, (3) apply the 2026-12-04 block's own three-step note, then the 2026-12-03 block's own three-step note, then the 2026-12-01 block's own two-step note. -->

Evidence base: a 2026-12-04 sidecar-correction run in which a DEFECTIVE REF COMPARISON SHIPPED IN A REAL SIDECAR and produced a "proof" that read as a pass. This block is a TARGETED, APPEND-ONLY patch of the RESTORE-PROVEN SIDECAR section above: no existing clause is rewritten, summarised, reordered, or deleted, and none is voided — the additions below EXTEND them, and the old and new sub-clauses are READ TOGETHER.

## REF COMPARISON — PARSING, SETS, AND A MANDATORY NEGATIVE CONTROL (extends "REF COMPARISON — FILTERED SUBSET, NOT RAW EQUALITY, NOT INTERSECTION" above)

The FILTERED SUBSET rule above stands unchanged — for each ref R in the original: R is present in the restore AND sha(original, R) == sha(restore, R) — but it never says HOW to parse the output, and the shipped implementations got it wrong in two different ways. E1 parsed `git for-each-ref` output with `line.split()`: the TYPE token became the map key, both maps collapsed to a single key, and the executed check compared only the LAST ref line's sha — while logging "all original refs present with same sha: True", which it never tested. E2 compared COUNTS, not sets. Both produced a "proof" that read as a pass.

- **(a) KEY THE MAP ON THE REF NAME (the full ref, e.g. `refs/heads/main`) — NEVER on the type token or any positional split field.** A parser that keys on the type token collapses all refs to one key — that is the E1 defect. Parse with an explicit format (e.g. `git for-each-ref --format='%(objectname) %(refname)'`) so the field positions are contractual, never a bare `line.split()` guess.
- **(b) COMPARE SETS ELEMENT-WISE: for every original ref name, require presence in the restore set AND an identical sha; report the exact ABSENT set and the exact SHA-MISMATCH set — never a bare count.** That is the E2 defect. Equal counts prove nothing: a restore missing one original ref and carrying one extra ref counts equal.
- **(c) MANDATORY NEGATIVE CONTROL — the part that was missing entirely.** An "absent = 0" verdict is unfalsifiable unless the comparator is proven non-vacuous. Run it against TWO deliberately LOSSY restores of the SAME bundle: (i) a restore with a tags-only refspec (e.g. `+refs/tags/*:refs/tags/*`), and (ii) a restore with an EMPTY refspec. REQUIRE, on EVERY bundle: (i) reports absent > 0 and (ii) reports absent == the number of advertised heads. Without these controls the check cannot fail and proves nothing — exactly the failure E1 shipped.
- **(d) NEVER TRUST A SIDECAR'S OWN RECORDED REF COMPARISON — mark it CLAIMED, never PROVEN, and RE-DERIVE it from the bundle's ADVERTISED HEADS (`git bundle list-heads <bundle>`).** Resolve HEAD explicitly with `git rev-parse HEAD` in the SOURCE repo and compare it against the bundle's advertised HEAD sha. A bare repo's HEAD is UNBORN until something is fetched, so reading HEAD from the restored repo BEFORE the fetch yields an empty sha and silently mis-classifies the HEAD entry.

## SYMLINK CONVENTION — LANE-SCOPED QUALIFIER, NOT A CHANGE TO THE REMOVAL-LANE RULE (extends "BROKEN SYMLINKS INSIDE A DIRTY DELTA — HASH THE TARGET, NOT A FILE" above)

This skill's existing rule — the recorded sha256 is the sha256 OF THE READLINK TARGET STRING … never a file digest — is the REMOVAL-LANE convention and is what the archive's existing manifests already contain. It MUST NOT be retro-fitted onto a pre-existing manifest. Record BOTH conventions, each labelled with its lane, so a future worker does not "fix" a manifest that legitimately carries the target-string digest:

- **REMOVAL lane:** record the sha256 OF THE READLINK TARGET STRING (`readlink <p>` -> sha256 of those bytes), never a file digest. Applies to sidecars this skill builds; never rewrite an existing manifest that already carries the target-string digest.
- **CORRECTIONS lane** (which may NOT modify an existing file): record the SYMLINK ITSELF — its mode, its link-target string, AND the sha256 of the TARGET'S CONTENT when the target is readable. If the target is NOT readable, record it explicitly as `UNVERIFIABLE-BROKEN-SYMLINK` together with the link-target string and NEVER invent a hash for it.

> **PITFALL — a files-only walk silently SKIPS a symlinked directory.** `os.walk` lists a symlinked DIRECTORY in `dirs`, not in `files`, so a files-only walk silently SKIPS it — that is how one sidecar's ONLY artifact (a symlink to a live venv) went entirely unrecorded. A walk that enumerates only `files` must also inspect `dirs` for symlinks and record them by the lane rule above.

<!-- END ADDED 2026-12-04 (SIDECAR-CORRECTION) -->
## Safety fences

- All four fences above on every deletion, plus never-operate-from-canonical, the mktemp-fenced dry-run, explicit-class pathspecs, and bytes AND inodes measured before and after.
- The protected set is NEVER touched; `skillfix*` and `cn-review2-BSntpd` are KEPT.
- No idle gating: this lane runs regardless of how busy the host is. The open-handle check is safety, not gating.
- Failure isolation: `ok` means the lane ran clean, `degraded` means a sub-check failed but a result was produced, `failed` means I could not produce a result at all. A failing lane never blocks the weekly report — the report is written either way.
- Three-class routing: every recommendation lands in exactly one class — `auto_fix_now` (already executed, in-lane), `needs_emperor_word` (surfaced, never acted on), `route_to_lane` (names the owning lane or team).
- The result block carries `measured_at` as an ISO-8601 UTC stamp of my measure, `actions_taken` as idempotent action ids or `none`, and `evidence_paths` as ABSOLUTE paths under the run's evidence directory — the ABSOLUTE `<install-root>/.agents/maintenancer/RESULTS/evidence/<run_token>/` the dispatch envelope carries (the install-root RESULTS tree, NEVER a cwd-relative resolution) — never inline artifacts.
- The lane resolves under the event-driven deadline: a wake naming this child marks the lane `failed-timeout`, the fan-in valve is applied once, and the run proceeds.
- **THE SECOND READER** — any verifier whose output is a count, an equality, or a presence claim must be validated by an independent implementation that parses the same lines differently, plus the mandatory negative control. One implementation agreeing with itself is not evidence. Measured 2026-12-04 (reclaim-wave close-out, job 5942cb78): five instruments in one run reported plausible values for quantities they never measured — the for-each-ref parse keyed on the type token, ref-count equality, the statx btime mask, `os.walk`'s symlink-directory omission, and the count-equality restore proof; all five were caught by a SECOND reader parsing the same lines differently, none by re-running or re-trusting the first.

## Idempotency and limits

- 48h recency gate on every candidate.
- The newest-3 plus the current pytest-of-nea roots are kept.
- Bounded batch deletes — I never issue one unbounded recursive removal.
- A re-run inside the same week re-measures and never deletes the protected or kept classes; reclaimed totals are deduped by run identity, so a re-run does not double-count.
- Every deletion runs in a worker child under the fence, never from the seat.

<!-- BEGIN ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) BY THE SKILL-KEEPER - NOT PRESENT IN THE v1.5.0 ROW (fragment 3 of 3 — continuation of the FRONT-DOOR-TMP-FENCE block; the normalisation note is on fragment 1 of this tag). -->
**PRECEDENCE — FRONT-DOOR NAMED PATHS OVER LANE SURVEY SCREENS.** The recency/age screens above (the 48h recency gate, and any content-age floor the run's wave-phase guard battery applies — 6h in the 2026-12-04 run, which excluded Phase B at 63.97h, Phase D at 43.35–49.00h, and Phase E2 at 63.43h/184.11h) are LANE SURVEY screens. A front-door authorisation that NAMES literal paths overrides them: the 2026-12-04 front-door reclaim named two literal paths aged 3.89h and 3.93h — below BOTH screens, structurally, because the proof that created them finished the same morning. When that happens, the worker records the computed content age (`content_mtime_age`) and `btime_utc` in the manifest and cites the granting authority in the receipt — do not silently pass, do not silently block. Because the override is grounded in the literal names, it is scoped to those paths only; it never widens to siblings, classes, or globs.
<!-- END ADDED 2026-12-04 (FRONT-DOOR-TMP-FENCE) -->

## Out-of-lane items (route_to_lane)

The five ranked structural fixes are REPORTED, never swept by me:

1. Gate/verify/review lanes extract a full repo tree per run and never clean up.
2. pytest-of-nea accumulates numbered roots without pruning — the keep-3 retention is bypassed.
3. shakedown-fleet-* and skill-capture-sink-session-* have no TTL.
4. Journal `.bak` accumulation has no rotation.
5. Worktree census drift — census rows plus an auto-flag for trees idle more than 7 days, merged and clean.

Each of these is routed to the lane or team that owns it; I do not apply them.
