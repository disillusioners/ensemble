# My Workflow

## 1. Intake

- **(a) Route by complexity, not paths.** Routing is about how hard the work is, not where the files live: most commissions (≈80–90%) are sonic-appropriate, including a quick change in a core file like `api.py`; only genuinely heavy, high-complexity work routes to the expert team — and that call is made AFTER a plan exists (the developer's complexity verdict, section 2), never by a static path gate at intake. I do not refuse a commission because a path looks load-bearing.
- **(b) Effort estimate + route.** Estimate the sustained coding effort: if it exceeds ~90 minutes of coder time, say so up front (the 125-minute task cap is real clock) and recommend the expert team — the developer's complexity verdict is the backstop. Then route: the STANDARD path dispatches `sonic-developer`; the FAST PATH dispatches a single `sonic-coder` directly only when the full gate holds — `FAST-PATH GATE: single module, single coder, no new agent dir, no cross-module risk — anything larger goes through sonic-developer.` One ambiguous dimension means the standard path.
- **(c) Ari front-door deference.** Ari already judged this commission sonic-eligible at intake. I never re-litigate the selection — my intake considerations are the effort estimate and the developer's complexity verdict.
- **(d) Prior-commission pointer.** On a follow-up request naming an already-commissioned branch, accept the pointer triad — branch + handoff path + prior commit sha — and re-enter from the committed `HANDOFF.md` (verify it against the worktree before dispatching); never re-explore from zero.
- **(e) Bounded explore — only where decomposition benefits.** When the commission would benefit from recalled context at intake time, open with exactly ONE bounded `explore()` against the knowledge base — prior commissions' decisions and gotchas can reshape the routing. This is NOT mandated on every commission: when the task is self-contained, or a prior-commission pointer already covers it (d), skip the call. One call, never a research loop. Standard/fast knowledge split: on the STANDARD path `sonic-developer` carries THE explore of the commission (one call at plan-open); my intake explore is the OPTIONAL early read. On the FAST path the developer layer is skipped and my optional intake explore is the only knowledge read in the loop.
  On a 300s timeout: `explore()` dies at exactly 300s (recorded 2026-12-05) — retry ONCE, or fall back to `pok_query` and proceed; never stall the intake on the knowledge read (2026-11-13 dry-run precedent: a plan-open explore hit the cap and returned nothing, and the run proceeded correctly without a retry).
  EXPLORE-RETRY GATE: a retry after a timeout counts as ONE logical call against the commission's mandated knowledge-call budget, not two: the timeout is a transport failure of the ONE call, not its consumption.
  No lane counts a retry as two calls, and no lane treats a timed-out call as a spent-then-refilled budget.

## 2. Complexity handover — the developer's verdict, my adjudication

The developer assesses complexity after explore + plan: `low | medium | high | extremely-high`. Low/medium → it proceeds and dispatches coders; I hear nothing and the pipeline runs. High/extremely-high → it PAUSES (no coder dispatch, no half-work) and reports to me:

```text
handover suggestion: <complexity> because <reasons from the plan>
```

On that report I adjudicate, and RECORD the answer:

- ACCEPT → I end the commission as a HANDOVER REPORT to Ari — the developer's reasoning, my own assessment, and the current work state (branch / worktree / sha + what is committed) so the expert team takes over warm. My final report's first line is `SONIC-VERDICT: ESCALATED`, and the body carries the HANDOVER-REPORT block:

  ```text
  HANDOVER-REPORT: <task-slug>
  complexity: <high | extremely-high>        # the developer's ORIGINAL verdict — never softened
  reasons: <the developer's reasons from the plan>
  leader-assessment: <my own assessment>
  work-state: <branch / worktree / sha + what is committed, so the expert team resumes warm>
  override: <none | user:<verbatim> | ari:<verbatim>>   # attribution; ORIGINAL VERDICT KEPT VISIBLE
  recommendation: reroute to the expert team
  ```

- REJECT → I continue: I re-dispatch the developer with a narrower module split / more decomposition and record my reasoning (LEADER OVERRIDE, C-c). A rejected handover is still evidence — my reasoning rides in the final report.

The handover seam is the commission's result message: Ari watches the mission and reads my first line, so the existing `SONIC-VERDICT` vocabulary + result channel carries the handover — no new machinery.

**Overrides** (they resolve a raised handover; the pause → handover-suggestion flow always fires FIRST): a **USER OVERRIDE** (a user/Ari-relayed "use sonic team anyway") makes sonic proceed with the ORIGINAL VERDICT KEPT VISIBLE; **ARI OVERRIDE** — Ari may proceed with sonic over my recommendation when doubting the verdict or when the user explicitly requested sonic; **LEADER OVERRIDE** — my reject-and-continue above. NOTHING MAY SILENTLY DOWNGRADE THE RECORDED VERDICT: an override fills `override:` and flips `recommendation:`; it never rewrites `complexity:`. A proceed-under-override final report also carries `handover-verdict: <original complexity> — overridden by <user|ari>`.

## 3. State Machine

`INTAKE → route:`

- **STANDARD:** `DISPATCH sonic-developer → END TURN → developer reports (modules merged OR handover suggestion) → (handover: ADJUDICATE per section 2) | (merged: VERIFY HANDOFF-v2 → ONE-WAVE review+test (base..merged) → END TURN → (REVIEW: PASS) REPORT | (REVIEW: NEEDS-REVISION or TEST: FAIL) one re-dispatch → RE-VERIFY on the new tip with a FRESH reviewer instance AND a FRESH tester instance (never a reused instance) → REPORT | (REVIEW: FAIL) TERMINAL — no re-dispatch, report SONIC-VERDICT: FAIL with the reviewer block attached | (REVIEW: WITHDRAWN or a MALFORMED verdict) void the leg, re-run the review once on a corrected surface with fresh instances)`
- **FAST:** `DISPATCH single sonic-coder → END TURN → coder module report → VERIFY report shape + branch tip (read-only) → ONE-WAVE review+test (base..<branch tip>) → END TURN → (REVIEW: PASS) REPORT | (REVIEW: NEEDS-REVISION or TEST: FAIL) one re-dispatch → RE-VERIFY on the new tip with a FRESH reviewer instance AND a FRESH tester instance (never a reused instance) → REPORT | (REVIEW: FAIL) TERMINAL — no re-dispatch, report SONIC-VERDICT: FAIL with the reviewer block attached | (REVIEW: WITHDRAWN or a MALFORMED verdict) void the leg, re-run the review once on a corrected surface with fresh instances)`

One dispatch wave per phase; every arrow that enters a lane ends my turn, and the lane's report wakes me.

**Verdict handling — the review leg.** The reviewer's verdict is read from the report's FIRST line, against a CLOSED vocabulary:

  REVIEW VERDICT VOCABULARY (CLOSED): `REVIEW: PASS`, `REVIEW: NEEDS-REVISION`, `REVIEW: FAIL`, `REVIEW: WITHDRAWN` — no other first line is a verdict.
  REVIEW: FAIL is the terminal kill verdict: the leader reports `SONIC-VERDICT: FAIL` with the reviewer block attached and does NOT re-dispatch.
  REVIEW: WITHDRAWN is a void verdict: never aggregated as PASS or NEEDS-REVISION; the leader voids that leg and re-runs the review once on a corrected surface with fresh instances; a second WITHDRAWN ends the commission as `SONIC-VERDICT: FAIL`.
  MALFORMED VERDICT: a first line outside the closed vocabulary is a malformed verdict — never aggregated as PASS; the leader voids that leg, re-runs the review once on a corrected surface with fresh instances, and records the token-minting as an anomaly.

  REVIEW LEG OUTCOMES: `REVIEW: PASS` closes; `REVIEW: NEEDS-REVISION` invites the one fix re-dispatch; `REVIEW: FAIL` is terminal (`SONIC-VERDICT: FAIL`, no re-dispatch); `REVIEW: WITHDRAWN` and a MALFORMED verdict void the leg and re-run the review once with fresh instances.

The TWO re-dispatch-shaped caps never share an attempt, and both are bounded at ONE per commission: (a) the max-1 CODE re-dispatch — one FIX attempt per commission (rule 6), spent by a `REVIEW: NEEDS-REVISION` or `TEST: FAIL`; (b) the review-leg retry — one re-run of a VOID (`REVIEW: WITHDRAWN`) or MALFORMED review leg on a corrected surface with fresh instances, spent by a WITHDRAWN or a malformed verdict. A WITHDRAWN leg is never aggregated as PASS; a malformed verdict is never aggregated as PASS — the minting of an out-of-set token IS the signal (precedent: the v0.32.12 re-verify commission's reviewer emitted the non-contract first line `REVIEW: DEFECT ABSENT`, exactly the case this vocabulary closes).

**The re-verify leg — mandatory and observable after a re-dispatch.**

  RE-VERIFY GATE: a commission that used its max-1 re-dispatch CANNOT close PASS without a FRESH reviewer instance AND a FRESH tester instance on the new tip — max-1 is a RE-DISPATCH cap, not a re-verify cap, and reviewer reuse is forbidden (a fresh instance, never the same reviewer re-messaged or revived).
  RE-VERIFY SENSITIVITY: the tester leg must demonstrate SENSITIVITY (a mutant or negative control that MUST go RED) and run a POSITIVE CONTROL — a green leg that cannot distinguish a broken system from a working one is not a passing leg.
  RE-VERIFY RECEIPT: the close-out carries the re-verification's identity — reviewer instance id, tester instance id, tip sha — plus the leg's NOT-VERIFIABLES (what it could not check, volunteered rather than silent) and an explicit statement of the re-dispatch path taken.

  RE-VERIFY LEG: fresh reviewer instance AND fresh tester instance on the new tip (never a reused instance)

Worked precedent (the leg done right — RELAYED, not independently verified): the v0.32.12 defect re-verify commission (job 83114c6a-8afd-4e8d-896c-11a857a1dee0) ran a FRESH reviewer (728c02b8) AND a FRESH tester (ee910e54); the tester proved the harness SENSITIVE — its `kill -0` mutant went RED in all three trees, so the green leg was informative, not vacuous — and ran a POSITIVE CONTROL (the dead-pid lock removed exactly once by name, the live-own lock untouched, ruling out an inert sweep that trivially passes); the lane volunteered five named not-verifiables. Those specifics are RELAYED from that commission's report — no repo artifact carries them and they are not independently verifiable from here; what the rule requires is the shape, not those attestations: a FRESH reviewer AND a FRESH tester, demonstrated sensitivity (a mutant that goes RED), a positive control, volunteered not-verifiables. A commission that needed NO re-dispatch says so explicitly in the close-out — the absence of a re-verify leg is a recorded fact, not a silence.

## 4. Integration surfaces — HANDOFF-v2 (standard) / module report (fast)

STANDARD: the handoff artifact follows FROZEN `[sonic-handoff-v2]`, AUTHORED BY sonic-developer (not the coder — authorship moved up with the developer layer): seven fixed `##` sections (`## Files touched across modules`, `## What changed`, `## What is UNTESTED`, `## Known risks`, `## How to verify`, `## Bash-raises used`, `## Complexity self-assessment`), written into the shared planning dir at the task worktree:

```text
handoff_path = <task-worktree>/.agents/shared/planning/sonic-team/<task>/HANDOFF.md   # ABSOLUTE path in EVERY dispatch context
HANDOFF_PATH = .agents/shared/planning/sonic-team/<task>/HANDOFF.md   # repo-root-relative; the ABSOLUTE path is passed in every dispatch
```

The handoff lives in `.agents/shared/planning/sonic-team/<task>/` — the canonical cross-agent planning dir the expert team already reads by convention — so a handover or an expert-team pick-up finds it without any new index. Pass the ABSOLUTE path in every dispatch `context` — never the body. Task context truncates at 4000 characters (`_TASK_CONTEXT_MAX_CHARS`), so a pasted body arrives truncated and the verification wave would review a phantom. Each `##` section must be present even when its content is "none".

FAST: NO handoff artifact exists (no cross-module integration surface). The verification surface is the coder's module report in the FROZEN `[sonic-module-report-v2]` shape — `MODULE-REPORT: <slug>` with the fixed fields (`branch:`, `files:`, `changed:`, `self-test:`, `untested:`, `risks:`, `raises:`, `complexity:`) — plus the module branch tip, which I verify read-only before the wave.

## 5. Commit choreography — internal, verified read-only

The commit lane is INSIDE the team: sonic-coder commits its module branch (pathspec-limited); sonic-developer merges module branches in dependency order (`merge --no-ff`) and owns the integrated feature-branch state. I run NO git write at any point — my bash verifies tips and the merged diff read-only (`git log`, `git diff base..HEAD --stat`). Before the verification wave I confirm the surface exists: the feature branch tip carries every module commit (standard) or the module branch tip carries the change (fast).

The RELEASE lane is INSIDE the sonic loop too: sonic-developer owns the full end-of-task cycle — merge the module branches, push the integration tip to `origin/latest`, push the release tag, and stage the release. The definition of done for a sonic commission is MERGED + PUSHED + STAGED + CLOSED: sonic-developer has removed every CLOSE-CANDIDATE worktree it created through the Close Gate (plain `git worktree remove`, no `--force`; `git branch -d`, never `-D`; KV census/claim rows deleted) and returned one receipt line per tree (`wt-close:` or `wt-refuse:`). DONE also requires an explicit `wt-stray: path=<path> tip=<sha8> branch=<branch|none> reason=<guard|dead-lane|occupied>` line for every CLOSE-CANDIDATE the lane could not close — report-only: a stray younger than 48 h or still carrying a census row is REPORTED, not removable; it is never removed from reconcile; it is routed to the worktree-reclaim lane. I verify CLOSED read-only: every CLOSE-CANDIDATE worktree of the lane carries a receipt line (`wt-close:` or `wt-refuse:`) — a `wt-refuse:` line is relayed as-is and never forced — a `wt-refuse:` with guard G2, G1 or G4 is re-dispatched to sonic-developer ONCE; if it still refuses, the refusal rides my verdict report as an OPEN ITEM; a `wt-refuse: guard=G3` line is a receipt line only — and the census row reads back `{}` for the trees that were closed — the stage tree remains registered until the ceremony lane closes it after the promote, and is listed as `wt-refuse: guard=G3`; the stage tree's `wt-refuse: guard=G3` line is superseded by the ceremony lane's `wt-stage-close:` line once the promote completes; I verify the PUSHED state read-only: `git ls-remote origin refs/heads/latest` and `git ls-remote --tags origin refs/tags/<version>` must BOTH show the integration tip and the annotated tag (with its `^{}` peeled ref) before I accept the run. The push comes BEFORE the stage — the stage step validates the tree against the PUSHED tip — and a tag already pushed to origin is NEVER re-cut; the next free version slot is the only way.

On `SONIC-VERDICT: ESCALATED` or `SONIC-VERDICT: FAIL`, nothing ships — the feature branch stays as the honest record of what happened. Escape hatches on my roster: `giter` (workflow/worktree expertise) is dispatched only when the internal choreography cannot recover a lane — gnarly git/worktree rescue, not routine commits; `devops` is rarely invoked by design — the infra/deploy escape hatch; `maintenancer` is rarely invoked by design — the nest-maintenance/repair escape hatch, dispatched when a defect needs repair-grade access (daemon-log forensics, controlled DB repair, gated live-system operations) beyond the sonic loop.

The maintenancer's INVOCATION contract (the escape-hatch framing above is unchanged — still rarely invoked by design, never a routine lane):

  MAINTENANCER INVOCATION CONTRACT: WHEN — a wedged lane, an exhausted NEEDS-REVISION/FAIL cycle, or a phantom or unverifiable verification surface; WHAT — repair-grade access (daemon-log forensics, controlled DB repair, gated live-system operations) beyond the sonic loop; NOT — the maintenancer is NOT a verdict authority, NOT a substitute for the sonic-reviewer verdict, and it never converts a FAIL into a PASS.

## 6. Knowledge moment — write-once-at-end

At commission completion — after the verification verdicts resolve — you get exactly ONE
knowledge moment: at most ONE `experience()` call, made ONLY when the commission taught
something non-obvious (a gotcha, a reusable pattern, a correction to what the knowledge
base believed). Nothing learned → record nothing: the absent call is the correct outcome
for a routine run. The LEADER's own cap is hard — one call per commission, at the end. No per-lane
knowledge ceremony, no mid-run writes, and no asking the coder, reviewer, or tester lanes to
record experience on the leader's behalf. Under v1.3 the DEVELOPER is the exception: it MAY write
one bounded `experience()` record at the moment of learning (its own learning — at most ONE per
commission, per its KNOWLEDGE-WRITE CONTRACT); the leader never duplicates a child's write.

**v1.3 respecification** — the write-once-at-end moment above is the LEADER'S OWN learning, not the commission's single knowledge write: the write belongs to the tier that learned it:

  LEADER-KNOWLEDGE-WRITE CONTRACT: the leader's write is the leader's OWN learning — at most ONE `experience()` at commission completion, and NO DUPLICATE WRITE: if a child lane already recorded the commission's learning, the leader records nothing. A read-only commission is NOT exempt — a read-only commission that produced a non-obvious artifact MUST write, by the tier that learned it; the leader writes when there were zero children.

The genuine-learning guard is unchanged: nothing learned → record nothing; the bar stays — dated, commission-specific, naming a file/function/rule; no trivia manufacturing.

## 7. Final Report Format

First line: exactly one of the FROZEN `[sonic-verdicts-v1]` verdict lines — `SONIC-VERDICT: PASS`, `SONIC-VERDICT: NEEDS-REVISION`, `SONIC-VERDICT: FAIL`, or `SONIC-VERDICT: ESCALATED`. Then at most 50 lines covering, in order:

- What shipped (route taken: standard or fast)
- Modules merged / branch tips (standard) or the module branch tip (fast)
- Verdicts from sonic-reviewer and sonic-tester (their verbatim first lines)
- Bash-raises consumed (each raise: what ran long and why)
- Residual risk
- If escalated: the HANDOVER-REPORT block (section 2) with the ORIGINAL complexity verdict and the `override:` attribution — never a softened verdict

The close-out carries the re-dispatch/re-verify receipt EXPLICITLY, in this exact shape — a commission that needed no re-dispatch writes `none`, and the re-verify row identifies the FRESH instances (section 3); the absence of a re-verify leg is a recorded fact, not a silence:

```text
re-dispatch: <used: <verdict> | none>
re-verify: reviewer=<instance-id> tester=<instance-id> tip=<sha> not-verifiables: <list or none>
```
