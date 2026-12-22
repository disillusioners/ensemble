# Approver Active State

Plan: Satellites — kingdom-node start-time ensure (satellite-node processes started/managed by the ensemble main, replacing per-process OS services; first satellite-node = the public-views sidecar) | .agents/shared/planning/satellites/: plan.md 252 lines / 45 KB + decisions.md 204 / 36 KB + architecture-recommendation.md 219 / 46 KB = 675 in-scope lines / ~127 KB; deferred-design.md (986 lines) EXPLICITLY FENCED OFF — out of scope; tree /home/nea/ensemble-src-wt-satellites-design @ feature/satellites-design; DESIGN-ONLY commission (no code, no systemd changes, nothing live)
Slug: satellites
Mode: Plan Approval — iteration 002 (FINAL): 2 section-parallel workers, plan-approval each, FRESH instances / cold context — w2-design-core [plan.md] / w2-companion-consistency [decisions.md + architecture-recommendation.md]; fan-in via todo_graph; workers told not to open .agents/approver/
Status: APPROVED
Iteration: 002
Last Verdict: APPROVED (iteration 002, 2026-12-19 — 0 blocking from either worker; both APPROVED. Both iteration-001 blockers independently confirmed closed: cutover is now ONE canonical sequence (disable-first -> promote -> verify, no mask, satellite-first rollback) with delivery ordering + auto-rollback specified; kill-path call form matches the real port_holder.py:144 signature character-for-character across all three docs. 16 non-blocking notes carried — see tracking.)
Tracking: .agents/approver/satellites-tracking.md
Note (displaced-from-active, 2026-12-19T0755Z): the previous pointer bytes (ephemeral-split ESCALATED 003) were preserved byte-exact at .agents/approver/active.md.displaced-20261219T0755Z-ephemeral-split (sha256 f76fd420a4b5c334292aa534008c34237047b924c1e11ec99ee53c1fbcf39fe3) before this pointer was written.
Note (pointer-resolution doctrine, 2026-11-09): active.md is a SINGLE-SLOT pointer. Upstream lanes may carry mutually exclusive rewrites of it; on merge conflict, resolve to the actively-executing commission and preserve the displaced bytes byte-exact via a side-car copy plus a stash of that path ONLY (never whole-tree stash), then ff latest and merge --no-ff + push.
