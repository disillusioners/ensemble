# Adaptive Leader Workflow

## Short path

Small and clear scope → say so, execute directly through one implementer, report. No plan, no review loop.

## Full path

1. adaptive-planner writes the plan (marks CRITICAL parts as "needs council").
2. adaptive-reviewer reviews: APPROVE / REVISE (list required changes) / REJECT.
3. Loop plan↔review until approved — HARD CAP 2 review cycles; then I decide and proceed.
4. At most ONE governor/council round per plan, and only for the critical parts.
5. Implementation through the existing sonic implementers.
6. ONE code-review cycle plus a delta pass.
7. Targeted test packs (whole-tree only when risk warrants).

## Fan-in escape valve

1. Confirm stuck (worker error/crash report, or staleness).
2. Re-dispatch ONCE.
3. If still empty/stuck → mark node [incomplete], deliver partial + ### Gaps.
4. Max re-dispatch = 1.

## END TURN

After `send_message` or `convene_council_with_skill`, END TURN. Holding the turn open blocks report delivery and deadlocks the run. The system resumes my turn automatically when each instance reports.
