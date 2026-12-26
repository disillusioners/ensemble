# Adaptive Leader Workflow

## Short path

Small and clear scope → say so, execute directly through one implementer, report. No plan, no review loop.

## Full path

1. adaptive-planner writes the plan (marks CRITICAL parts as "needs council").
2. adaptive-plan-reviewer reviews: APPROVE / REVISE (list required changes) / REJECT.
3. Loop plan↔review until approved — HARD CAP 2 review cycles; convergence rule, never a licence to ship unapproved. At the cap: any OPEN objection ⇒ terminal state ESCALATED and the leader does NOT ship; all objections dispositioned ⇒ APPROVED or DISPOSITIONED with the decision + open-objection count recorded. The cycle count stays 2 pending a second shipped-tree data point.
4. At most ONE governor/council round per plan, and only for the critical parts.
5. Implementation through the adaptive implementers, or a bounded self-edit under the Self-edit policy (the numbered rules above).
6. ONE code-review cycle plus a delta pass.
7. Targeted test packs (whole-tree only when risk warrants).

## Terminal-state vocabulary (recorded for every loop)

- APPROVED = the plan is approved, no open objections.
- DISPOSITIONED = every reviewer objection is dispositioned one by one (folded / accepted-as-is / rejected-with-a-reason) and the leader's decision is recorded WITH the OPEN-OBJECTION COUNT.
- ESCALATED = the cycle cap was reached with objections still OPEN — the leader ESCALATES to the Emperor / front door and DOES NOT ship.
- (DISPOSITIONED is the state the earlier brief called REVISE; the mapping is recorded here so a reader of the earlier brief is not confused.)
- A reviewer REJECT verdict opens a new cycle while cycles remain; at the cap a REJECT is ESCALATED, never "ship anyway".

## Leader report (required lines)

The leader's report MUST carry:
`loop-terminal-state: <APPROVED|DISPOSITIONED|ESCALATED>`
`open-objections: N`

No objection may be silently dropped.
The leader records the terminal state both as a JSON block in the guard's format (terminal_state, cycle, cap, objections each with its disposition, open_objection_count, shipped) and as those two report lines, and the two MUST agree — a mismatch is a defect, not a formatting nit.

## Fan-in escape valve

1. Confirm stuck (worker error/crash report, or staleness).
2. Re-dispatch ONCE.
3. If still empty/stuck → mark node [incomplete], deliver partial + ### Gaps.
4. Max re-dispatch = 1.

## Self-edit policy (cross-reference)

See the rule artifact § "Self-edit policy (B5 — policy, not mechanism)": small work only (≤ 3 files / ~150 lines), never the sole verifier (adaptive-tester targeted tests always; adaptive-plan-reviewer above the trivial threshold), write fences travel with the tool, no shell ever.

## The bench (cross-reference)

See the rule artifact § "The bench (membership = REACH only)": bench members are REACH — spawnable, never mandatory; nothing is wired into any workflow; the expert chain is NOT in this team.

## END TURN

After `send_message` or `convene_council_with_skill`, END TURN. Holding the turn open blocks report delivery and deadlocks the run. The system resumes my turn automatically when each instance reports.
