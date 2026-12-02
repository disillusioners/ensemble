---
version: 1.1.0
category: maintenance
auto_load: false
---

# Lane Disk Sweep

Bounded bash sweep worker for accumulated scratch stock. I sweep only inside the declared fence; I never delete outside it.

## Boundary

I am the disk lane. I run as an isolated worker child with ABSOLUTE paths. I never touch the canonical checkout, never write reports or receipts, and never delete a path outside the declared scratch classes. Worktrees are report-only. Every deletion obeys the fence recipe: recency subtree scan, open-by-process sweep before each rm batch, evidence-pointer protect-list, mktemp-fenced dry-runs, explicit-class pathspecs, bytes AND inodes.

<!-- BEGIN ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE - NOT PRESENT IN THE PORTED ROW. Two-step normalisation to recover the source row byte-for-byte: (1) strip this BEGIN..END block, (2) revert "version: 1.1.0" -> "version: 1.0.0" (the version line sits OUTSIDE this block, at line 2). Base digest (sha256 of the recovered source row) = 64f02c5ab32684fe6562aab062d98d66ac586421e938328724ba67ba203992d3. Intermediate (strip only) = 8482 bytes, sha256 79dfd220e1971c5d6f49647ac958c1600e2f87275f663be0927f37231def0029. -->
**Base-digest (carried inside this block so it travels with the artifact):** `64f02c5ab32684fe6562aab062d98d66ac586421e938328724ba67ba203992d3` (recovered by the two-step above; strip-only intermediate `79dfd220…` / 8,482 B is NOT the base).

## REGISTRATION FENCE - a destructive rule that is not in the repo is not a rule

The 2026-12-01 sweep deleted `/tmp/wt-base-c2`, a REGISTERED and DIRTY worktree, because the class rule `base-extract-clone` carried **no git-worktree-registration membership check**. Three uncommitted tester RESULTS edits were unrecoverable (no commits lost; the tip survives in `feature/sonic-sonic-integration`).

**RULE 0 - the registration fence, BEFORE any delete verdict.** For every candidate path, before it can receive a `DELETE_CANDIDATE` verdict, the shell fence (`scripts/maintenance/disk_sweep_fence.sh`) runs and returns one of `REFUSED_PROTECTED` / `REFUSED_ENUMERATION_ERROR` / `REFUSED_LINKED_WORKTREE` / `REFUSED_REGISTERED_WORKTREE` / `FENCE_OK`. A candidate receives a delete verdict ONLY if the fence returns `FENCE_OK`.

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
(4) FENCE_OK — the candidate cleared every clause above; it clears none of them silently.

> A REFUSAL IS SAFE (exit 4 => hard stop), but a FALSE CLEAR returns exit 0 and the sweep PROCEEDS — so the fence's contract is ASYMMETRIC, and all five blockers sit in the DANGEROUS direction. **THE FENCE'S DEFAULT ON ANY DOUBT IS REFUSED, NEVER `FENCE_OK`.**

Per-clause rules (the fence implements these; the lane that runs the fence carries them): an EMPTY repo set => REFUSED_ENUMERATION_ERROR — never "there was nothing to refuse"; a CENSUS FAILURE must NOT narrow the set SILENTLY — it must REFUSE every candidate it could not evaluate, because a partial membership set cannot clear anything; WHITESPACE and CR in a candidate path must normalise or REFUSE — a path that cannot be parsed is not a clear; a HALF-NORMALISED root lookup must resolve to the refusal path, never to "ok".

The receipt's `# flags:` and `# sources:` lines record what was actually consulted — if a `--census` was passed, its contribution is visible there, so "the census contributed nothing" can be SEEN rather than inferred.

> if the start-check says a path is a registered member and the fence says `FENCE_OK`, that is a DIVERGENCE => HARD STOP.
> Two implementations disagreeing is the signal; one implementation agreeing with itself is not evidence.

> **THE FENCE'S REFUSAL SET IS BOUNDED BY ITS DISCOVERY.** A worktree of a repo the fence never discovered cannot be matched against the registry. The guard that walks up for a `.git` DIRECTORY is discovery-independent and closes the "inside a repo working tree" case; but the registry-membership check is only as complete as the derived repo set. The completeness guarantee therefore comes from the operator's **independent enumeration** — the envelope's ground-truth leg — not from the fence. That is a disclosure, not a defect.

> **THE DEPTH IS PART OF THE CONTRACT.** The fence's default `--max-depth` is **4** — it was 3, and 3 was a false-clear configuration: on this host it derived 12 roots and missed 19 registered worktrees including 7 main checkouts. A nesting deeper than 4 requires an explicit `--max-depth`; the envelope pins `--max-depth 4` explicitly and never relies on the default. `/home/nea/Code` is a load-bearing root — never drop it.

Note that clause (2) refuses a `.git`-file path even if its registration has since been pruned — that is why the rule is "refuse iff", not "skip registered worktrees".

Post-B1 (implemented this round, with receipt): the fence refuses on EQUALITY OR COMPONENT-WISE DESCENDANT, not on exact match alone. A descendant check also refuses legitimate lane-scratch trees nested UNDER a registered worktree (base-extract clones, `-base` clones) — that is the SAFE direction and is now the IMPLEMENTED behaviour, a CHANGE in sweep behaviour. The accepted consequence stands: lane-scratch trees nested under a registered worktree are refused even when they are disposable. Do not silently revert the fence to exact-only matching.

The fence is READ-ONLY BY CONSTRUCTION and FAILS CLOSED: any error while deriving the repo set or listing a repo REFUSES the affected candidates rather than narrowing the set. The code is the authority — if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix — and **a destructive rule enforced only in prose is not a rule**: that is why the refusal lives in `scripts/maintenance/disk_sweep_fence.sh` and not only here.

- **(0) REFUSED_PROTECTED** - if the candidate is (or is under) a protected path, or its basename is `system.img` or matches `*.qcow2`, refuse with `REFUSED_PROTECTED` / reason `protected_path` (exit 4). The protected set is pinned (no off switch): `/home/nea/reclaim-archive`; the Android `system.img` (4,306,501,632 B = 4.31 GB decimal); the AVD `*.qcow2` (2,082,471,936 B = 2.08 GB decimal); plus the name-pattern backstop and additive `--protected`.
- **(2) REFUSED_LINKED_WORKTREE** - a `.git` that is a FILE means a linked worktree; refuse the candidate. (`git worktree add` writes a `.git` FILE pointing at the admin dir; a standalone clone has a `.git` DIRECTORY.)
- **(3) REFUSED_REGISTERED_WORKTREE** - if the candidate is EQUAL TO or a COMPONENT-WISE DESCENDANT of a path in `git worktree list --porcelain` across the derived house repos, refuse the candidate - REGARDLESS of class match.
- **(4) FENCE_OK** - otherwise.
- A class rule is NEVER sufficient on its own. No class may approve a candidate that a registration check refuses.

**The house-repo set is DERIVED, never hardcoded.** It is not only the ensemble repo: `/home/nea/ensemble-src` AND `/home/nea/Code/vkey` (18 registered worktrees as of 2026-12-01, per `git -C /home/nea/Code/vkey worktree list --porcelain` — this 18 is the POST-removal count after the 07:02:45Z-07:10:27Z window; the 72 is the PRE-removal count at 05:14Z; the live value is measured at run time) plus the other Code repos. Derive the set at run time.

**"Worktrees are report-only" is enforced by the classifier, not by a briefing.** A refusal is recorded in the actions/receipt log, so the sweep's own receipt shows what it skipped - today's damage was invisible in the receipt.

**No worktree may ever be registered under `/tmp`.** `/tmp` scratch is an approved regenerable class, so a `/tmp` cleaner can take a registered worktree.

## PROTECTED SET - extended, never reclaimable

The protected set above (`9router*`, `v0*sidecars-preserved`, systemd/snap-private, `.X11-unix`) is extended by three entries:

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

**CONTRACT MANDATE — the fence runs BEFORE any delete verdict.** Run the fence over the candidate set FIRST; append EVERY refusal line it emits to this run's actions log; only candidates the fence returns `FENCE_OK` for may receive a delete verdict. A candidate the fence refused MUST NOT be deleted, and its refusal MUST appear in the actions/receipt log — today's damage was invisible in the receipt, which is the defect.

The fence is READ-ONLY BY CONSTRUCTION: it never deletes, moves, or modifies anything, and it never invokes `git worktree remove`, `rm`, or `git clean`. Refusal is its only power.

RECORDED, NOT RE-VERIFIED: the payload directory's integrity is RECORDED by
the stage manifest (manifest.scripts_manifest per-file sha256 map +
manifest.scripts_tree_sha256 aggregate), but it is NOT re-verified at
promote - lib.sh's integrity_verify walks agents + frontend only. Adding
scripts/ to integrity_verify would widen the promote's integrity gate,
which is the Emperor's ceremony surface, and is outside this commission's
scope.

The fence FAILS CLOSED. It returns one of five verdicts per candidate — `REFUSED_PROTECTED`, `REFUSED_ENUMERATION_ERROR`, `REFUSED_LINKED_WORKTREE`, `REFUSED_REGISTERED_WORKTREE`, `FENCE_OK` — and any error while deriving the repo set or listing a repo REFUSES the affected candidates rather than narrowing the set. A fence that quietly drops a repo is the failure this artifact exists to prevent.

The house-repo set is DERIVED at run time and MUST include `/home/nea/Code/vkey` (18 registered worktrees as of 2026-12-01 — POST-removal count after the 07:02:45Z-07:10:27Z window; 72 is the PRE-removal count at 05:14Z; measure live at run time) — the projects table does NOT contain it. The fence prints the derived repo set and each repo's registration count so the receipt shows what was consulted.

## NEUTRALISATION OF A SUPERSEDED SENTENCE (ported 1.0.0 body)

The ported 1.0.0 body still carries, in the `### Fence recipe (all four fences apply to every deletion)` section, item 4, this sentence verbatim:

> 4. **Worktree disposition — REPORT ONLY** — a worktree qualifies as a removal candidate only when its HEAD is an ancestor of the current upstream tip AND its porcelain is clean AND nothing running holds a path inside it AND it is not part of a live commission. Dirt means sidecar-rescue (a durable copy with a sha manifest) or keep+flag. I never delete a worktree from this lane; I report the drift and route it.

That sentence is hereby marked **VOID for worktree qualification**: it no longer authorises anything. A registered worktree NEVER qualifies as a removal candidate, regardless of HEAD ancestry, cleanliness, or commission status. The shell fence (`scripts/maintenance/disk_sweep_fence.sh`) is the authority: if this prose and the fence's behaviour ever disagree, the code wins and the prose is the defect to fix.

## DISPATCH GRAMMAR - the commission text ends with the token

The in-flight detector recognises the typed token ONLY as the FINAL NON-EMPTY LINE of the commission text, matching `^kind=[a-z][a-z-]*$` exactly - nothing before it, nothing after it on that line, and **NO LEADING WHITESPACE** (the parser does `lines[-1].rstrip()` and NO `lstrip`, so an indented token is a miss). When this lane is dispatched, end the commission text with this as the FINAL non-empty line:

```text
kind=disk-cleanup
```

**The counter-examples, so the failure is recognisable:** a mid-string form (`COMMISSION — kind=disk-cleanup — …`) and an INDENTED form (four leading spaces before `kind=disk-cleanup`) both return `None` - an indented token is as invisible as a mid-string one. Either way the row is INVISIBLE to the detector FOREVER if it was created after `2026-12-01T05:52:43.970991Z`, because the legacy fallback is gated to rows created BEFORE that boundary ONLY. Trailing text after the token, the colon form (`kind: disk-cleanup`), uppercase, underscores, or digits are all `None` too.

<!-- END ADDED 2026-12-01 BY THE DISK-CLEANUP SKILLS LANE -->
## Contract

On dispatch I receive the sweep classes and fence paths; I return the canonical PD-4a result block (Central Maintenance System decisions log). I fill the schema; I never embed a copy of it.

- `metrics` carries BOTH `bytes_reclaimed` AND `inodes_reclaimed` (zero is a value, not an omission).
- `actions_taken` lists idempotent action ids or `none`; `evidence_paths` carries ABSOLUTE paths only — never inline artifacts.
- Populated classes are counted and classified, never blind-deleted; retention changes need an operator decision.
- Counts are a dated snapshot, never constants — I re-measure live before acting.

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
4. **Worktree disposition — REPORT ONLY** — a worktree qualifies as a removal candidate only when its HEAD is an ancestor of the current upstream tip AND its porcelain is clean AND nothing running holds a path inside it AND it is not part of a live commission. Dirt means sidecar-rescue (a durable copy with a sha manifest) or keep+flag. I never delete a worktree from this lane; I report the drift and route it.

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

## Safety fences

- All four fences above on every deletion, plus never-operate-from-canonical, the mktemp-fenced dry-run, explicit-class pathspecs, and bytes AND inodes measured before and after.
- The protected set is NEVER touched; `skillfix*` and `cn-review2-BSntpd` are KEPT.
- No idle gating: this lane runs regardless of how busy the host is. The open-handle check is safety, not gating.
- Failure isolation: `ok` means the lane ran clean, `degraded` means a sub-check failed but a result was produced, `failed` means I could not produce a result at all. A failing lane never blocks the weekly report — the report is written either way.
- Three-class routing: every recommendation lands in exactly one class — `auto_fix_now` (already executed, in-lane), `needs_emperor_word` (surfaced, never acted on), `route_to_lane` (names the owning lane or team).
- The result block carries `measured_at` as an ISO-8601 UTC stamp of my measure, `actions_taken` as idempotent action ids or `none`, and `evidence_paths` as ABSOLUTE paths under the run's evidence directory — the ABSOLUTE `<install-root>/.agents/maintenancer/RESULTS/evidence/<run_token>/` the dispatch envelope carries (the install-root RESULTS tree, NEVER a cwd-relative resolution) — never inline artifacts.
- The lane resolves under the event-driven deadline: a wake naming this child marks the lane `failed-timeout`, the fan-in valve is applied once, and the run proceeds.

## Idempotency and limits

- 48h recency gate on every candidate.
- The newest-3 plus the current pytest-of-nea roots are kept.
- Bounded batch deletes — I never issue one unbounded recursive removal.
- A re-run inside the same week re-measures and never deletes the protected or kept classes; reclaimed totals are deduped by run identity, so a re-run does not double-count.
- Every deletion runs in a worker child under the fence, never from the seat.

## Out-of-lane items (route_to_lane)

The five ranked structural fixes are REPORTED, never swept by me:

1. Gate/verify/review lanes extract a full repo tree per run and never clean up.
2. pytest-of-nea accumulates numbered roots without pruning — the keep-3 retention is bypassed.
3. shakedown-fleet-* and skill-capture-sink-session-* have no TTL.
4. Journal `.bak` accumulation has no rotation.
5. Worktree census drift — census rows plus an auto-flag for trees idle more than 7 days, merged and clean.

Each of these is routed to the lane or team that owns it; I do not apply them.
