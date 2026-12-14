# WORKTREE-CLEANUP AUDIT — v2/base parity commission (REPORT ONLY)

Commission: v2-parity-image-gen (sonic lane) · Audit date: 2026-12-14 · Auditor: sonic-developer (integrator)
State audited: the prompts AS THEY STAND AT THE COMMISSION BASE `e957d1c7e9d6da3737fd183f145cd420cb7743a3` (pre-change).
Hypothesis under test: the developer Line-42 row `| Branch / PR lifecycle (merge, Close Gate) | leader -> giter — never coder/worker |`
is a recent change whose purpose is worktree lifecycle ownership (giter cleans up worktrees / touches the worktree registry
so the system does not accumulate trees).

Method: each seat's OWN rule.md / workflow.md / tools_note.md read at the base sha; every claim cites file:line.
Seats with ZERO worktree mentions across all three artifacts are reported as silent (no instruction at all).

## Hypothesis check

CONFIRMED for the base team: worktree lifecycle ownership is giter's by prompt — creation (agents/giter/rule.md:89 "ALWAYS a
sibling worktree for ANY committing task"; agents/giter/workflow.md:77-79 Worktree Mode), cleanup (agents/giter/workflow.md:97-109
chained cleanup + Close Gate), and the abandon backstop (agents/giter/rule.md:91 and agents/giter/workflow.md:110 — reconcile is
REPORT-ONLY, strays become `wt-stray:` lines for the reclaim lane, never removed from reconcile). The leader feeds it
(agents/leader/workflow.md:53 "Create feature branch ... and its worktree" is a giter step; :94 "spawn giter FIRST") and gates DONE
on its receipt (agents/leader/rule.md:108). The `never coder/worker` exclusion matches the coder's handoff-only role
(agents/coder/workflow.md:22). The sonic team mirrors the shape with sonic-developer as the owner — see the sonic table.

## Base team

| seat | creates? | cleanup instruction present? | owner named? | abandon path? | GAP |
|---|---|---|---|---|---|
| leader | NO — giter creates on its behalf (workflow.md:53; :94 "spawn giter FIRST") | YES — rule.md:108 "Close every close-candidate worktree before DONE — after merge+push, giter runs the Close Gate and returns one receipt line per close-candidate worktree; I do not report DONE without it"; workflow.md:63-64 (Close Gate as ONE atomic sequence; task NOT DONE until the receipt) | YES — giter (rule.md:108; workflow.md:53,63,668) | PARTIAL — refusal path only: "a G2/G1/G4 refusal ... keeps the commission OPEN: one re-dispatch, then the refusal rides my report as an open item" (rule.md:108; workflow.md:64) | no `wt-stray:`/reclaim route in the leader's own prompt for a lane that died — the open item has no reclaim owner |
| developer | NO — works inside the leader-carried `wt_path` (workflow.md:46) | NO — delegated: workflow.md:48 "Merge + the chained cleanup (remove worktree → delete branch → delete KV rows) are giter's; when my executors finish I report completion so leader/giter can run them" | YES — giter (workflow.md:48) | NOT STATED | no abandon/failure path; relies on the leader/giter handoff |
| giter | YES — rule.md:89; workflow.md:77-79 (Worktree Mode: `../<repo>-wt-<slug>/`, pre-check, `-b` rules, fenced .env, census rows) | YES — workflow.md:97 (chained cleanup AFTER merge: merge --no-ff → push → Close Gate → remove worktree → delete branch → delete KV rows); :98-109 (Close Gate G2-G4, VERBS, RECEIPT, DONE) | ITSELF (own trees) + the worktree-reclaim skill for strays (rule.md:91) | YES — rule.md:91 and workflow.md:110: reconcile = REPORT-ONLY backstop; `wt-stray:` lines for the reclaim lane; <48h or census-row => reported, not removable; NEVER remove from reconcile | none — reference implementation |
| coder | NO — "When my dispatch context carries `wt_path`, ALL my work ... happens inside that worktree ... if a commit is required and no `wt_path` is present, I ask the dispatcher for the worktree" (workflow.md:22) | NO — "I never merge from the coder role — merge and the chained cleanup ... are giter's; when I am done I report completion so leader/giter can run them" (workflow.md:22) | YES — giter (workflow.md:22) | NOT STATED | no abandon path; handoff-only |
| worker | NO | NONE — zero worktree mentions in rule/workflow/tools_note | NOT NAMED | NOT STATED | silent — executes in a context-carried worktree with no lifecycle statement |
| reviewer | NO | NONE — zero mentions | NOT NAMED | NOT STATED | silent — not a tree owner |
| tester | NO — delegates all execution to workers (workflow.md:47-52) | NOT IN ITS OWN PROMPT — pointer only: "Worktree conventions: See giter's Worktree Mode" (workflow.md:85) | NOT NAMED (giter referenced) | NOT STATED | cleanup/abandon live only behind a pointer; nothing in the tester's own voice |
| tidier | NO | NONE — zero mentions (despite the name) | NOT NAMED | NOT STATED | silent — no lifecycle instruction at all |

**Base-team verdict: the cleanup mechanism is prompt-guided end-to-end** — the tree owner (giter) carries create
(workflow.md:77-79), close (workflow.md:97-109), and abandon (rule.md:91 / workflow.md:110 reconcile = report-only -> `wt-stray:`
-> reclaim lane); the leader's DONE rule (rule.md:108) and the developer/coder handoffs (workflow.md:48 / :22) feed it. Residual
gaps: the silent non-owner seats (worker, reviewer, tidier) and the leader's open-item-without-reclaim-route.

## Sonic team

| seat | creates? | cleanup instruction present? | owner named? | abandon path? | GAP |
|---|---|---|---|---|---|
| sonic-leader | NO — sonic-developer owns the end-of-task cycle (rule.md:27) | YES — rule.md:27 "every CLOSE-CANDIDATE worktree sonic-developer created is closed through the Close Gate ... before I accept the run"; workflow.md:89 (definition of done MERGED + PUSHED + STAGED + CLOSED; receipts verified read-only) | YES — sonic-developer (rule.md:27; workflow.md:89) | AT BASE: refusal path only — "a G2/G1/G4 refusal keeps the run OPEN: one re-dispatch, then an open item" (rule.md:27; workflow.md:89); NO route for a dead closer | no `wt-stray:` requirement — a commission could be reported DONE with unclosed trees if the closer died (CLOSED BY THIS COMMISSION: sites C/D) |
| sonic-developer | YES — module worktrees assigned in briefs (workflow.md:64 `WORKTREE: <repo>-wt-<slug>`), census rows registered before dispatch (workflow.md:70-71); a coder that died mid-module leaves its worktree isolated (workflow.md:79) | YES — workflow.md:108-120 (Close Gate G2-G4, VERBS, RECEIPT, DONE); rule.md:66 "CLOSE is also MINE: remove every CLOSE-CANDIDATE worktree I created ... a run is not done while any ... is still registered without a `wt-refuse:` line" | ITSELF (rule.md:66; workflow.md:108-120) | AT BASE: NOT STATED — refusals produce `wt-refuse:` lines but a tree that stays unclosable (dead lane, occupied, refusal after re-dispatch) has no prompt-stated route to a reclaim lane | no ABANDON clause at base (CLOSED BY THIS COMMISSION: sites A/B) |
| sonic-coder | NO — works in the module worktree it is given (rule.md:46; workflow.md:27 "Commit YOUR module branch in YOUR module worktree") | NO — tools_note.md:12-13 "I never remove my module worktree and never delete my module branch — sonic-developer, which merges my branch, closes it through the Close Gate afterwards" | YES — sonic-developer (tools_note.md:12-13) | NOT STATED (delegated to the owner) | none for a non-owner — the handoff is explicit |
| sonic-reviewer | NO | NONE — zero mentions | NOT NAMED | NOT STATED | silent — not a tree owner |
| sonic-tester | NO — writes results into the lane's tree: rule.md:39 `<worktree>/.agents/tester/RESULTS/sonic-<task-id>-results.md` | NOT STATED — the write discipline covers packs/PACKS.md/RESULTS//tmp and bounds git writes (rule.md:44-47); no lifecycle statement | NOT NAMED | NOT STATED | silent on lifecycle — writes into a tree it does not own |

**Sonic-team verdict (at base): these seats can leave trees behind** — the owner (sonic-developer) has create + Close Gate but
NO abandon route at base: a tree whose lane died, is occupied (G4), or still refuses after one re-dispatch has no prompt-stated
path to the reclaim lane, and the leader's DONE rule requires receipts but carries no `wt-stray:` line for the never-closed case.

## Lines altered by this commission (flag)

- agents/sonic-developer/rule.md:66ff — ABANDON = REPORT-ONLY paragraph added immediately after the CLOSE sentence (audited line).
- agents/sonic-developer/workflow.md:108-120 — the same ABANDON paragraph inserted in the Close Gate section, between the
  `wt-refuse:` line (:117) and RECEIPT (:119) (audited lines).
- agents/sonic-leader/rule.md:27 — DONE-requires-`wt-stray:` sentence added inside rule 7 (audited line).
- agents/sonic-leader/workflow.md:89 — `wt-stray:` requirement added to the RELEASE-lane paragraph (audited line).

The audited sonic gap ("no abandon path at base") is CLOSED by this same commit; the base team's prompts are untouched by it.
