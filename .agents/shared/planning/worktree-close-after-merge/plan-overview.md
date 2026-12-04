# ENSEMBLE-49 — Worktree Close-After-Merge (Phase 2 implementation)

STAGE ONLY — no promote.

## Objectives

- A task worktree is a scoped resource with a stated end: the lane that created it closes it in the same commission, right after the lane's landing sequence (merge, push, and any stage the lane requires) is complete. Any scope, Tiny included.
- Close is a GATE, not a hint. Four guards — G1 MERGED, G2 CLEAN, G3 OURS+UNPROTECTED, G4 UNOCCUPIED — must ALL hold; otherwise the tree is refused, not forced.
- Every close AND every refusal produces one receipt line per tree. No silent deletes, no silent leftovers.
- DONE means every CLOSE-CANDIDATE worktree this lane created (every tree except the G3-protected classes) appears in the final report as a `wt-close:` or `wt-refuse:` line.

## Scope

IN SCOPE — **task worktrees ONLY**: a worktree a lane created for a commission, any scope (Tiny included).

OUT OF SCOPE (named explicitly):

- **release-stage trees** (`ensemble-src-wt-stage-*`) — owned by the release lane; a staged release tree is a G3 protected class, never a close candidate.
- **`-base` trees** (`*-base`) — a G3 protected class: the Close Gate refuses a lane-created `-base`/stage tree BY DESIGN — **the gate is right**; what the reclaim lane never touches is a SEPARATE matter.
- **protocol-boundary trees** — NOT a G3 protected class: "any protocol boundary" was DROPPED from G3 by the Leader's review-round decision (b) (it was undefined for worktrees; OURS already covers it). What the reclaim lane never touches is a SEPARATE matter (lifecycle-spec.md §11.3).
- (Not addressed here: release-staging worktree COLLECTION — a SEPARATE ruling; see lifecycle-spec.md Open items.)

## Phase 1 findings (read-only audit)

Phase 1 found NO sonic role has a single teardown verb — sonic-developer creates module worktrees + census rows and never removes them, and the LIVE definition of done was MERGED + PUSHED + STAGED with no CLOSE. The expert team had the chained cleanup in exactly ONE sentence each (agents/leader/workflow.md:63, agents/giter/workflow.md:97) but no rule.md duty, no receipt, and no pre-remove guards; it was CONTRADICTED by giter/rule.md:8 and :48 (confirm-first even for `-d`) and giter/rule.md:25 ("offer to delete"); and both canonical examples (leader/workflow.md:661-665, giter/workflow.md:170-174) stopped at "push". Measured: 46 of 65 on-branch worktrees and 210 of 275 local branches are MERGED yet still exist.

## Phases

- **Phase 1 — read-only audit.** Done; findings above.
- **Phase 2 — implementation (this commission).** Prompt edits landed by three sibling lanes (12 files under `agents/`), then the prompt-artifact seal re-pin and the house pin gates. Deliverables: the 12 prompt files, re-pinned `agents/.prompt-artifacts.sha256` (217 rows), this plan and `lifecycle-spec.md`.
- **Landings.** `03111ecfa` (round 1) + `ba64d3da6` (amendment round) + `86cc63fca` (the REVIEW round — "fix(agents): Close Gate v3 — push-before-close, evaluation order, report-only reconcile, receipt exactness, boundary-anchored G4 (ENSEMBLE-49 review+test round)") + `47a4d69bd` (the FOURTH landing — "fix(agents): sonic-leader close-candidate wording + receipt token backticks (ENSEMBLE-49)") + `4eeebb798` (the FIFTH landing — "fix(agents): Close Gate v4 — lane-agnostic ORDER, pinned realpath, unified refusal policy across teams (ENSEMBLE-49 review round 2)") are committed. The SIXTH landing is this v5 round — subject "fix(agents): Close Gate v5 — bare receipt token sweep + v5 paragraph (ENSEMBLE-49)" — produced by the commit lane on top of `4eeebb798`; its sha does not exist yet and is recorded by the commit lane / `git log` — this lane does NOT commit. **AC6 = PENDING** (landings 1-5 are landed; the sixth landing is the commit lane's, pathspec-limited). **AC1 = 17 paths** (unchanged): 12 prompt files + `agents/.prompt-artifacts.sha256` + these 2 planning docs + the 2 tester evidence files — this round adds no new paths.
- **Staging only.** STAGE ONLY — no promote.

## Risks

- **Token cost of the prompt additions.** The canonical Close Gate paragraph is ~4.5 KB (4502 bytes, 11 lines, v5) and is inserted once per owning role, not per rule — it appears in exactly two files (giter + sonic-developer workflows).
- **Two-copy drift risk.** The paragraph exists in two files, so the two copies could diverge. Mitigated by the AC5 byte-identity proof: both copies == canonical == the spec §1 block, sha256 `eec3a74a00a5f4daffde0836b6af3cf6bf929ddfc9a761e5df0083346a0cdbcc` (4502 bytes, 11 lines, v5). Lineage: v5 `eec3a74a…` (4502 B) ← v4 `ff109ae5…` (4050 B) ← v3 `b4187cba…` (3654 B) ← v2 `02386b9f…` (2321 B) ← v1 `33c4fc28…` (1973 B).
- **Shared-worktree concurrent-lane hazard.** Three lanes wrote disjoint file sets into ONE worktree. Every diff must be scoped BY PATH (`git diff --stat origin/latest`, `git diff origin/latest -- agents/<file>`); a whole-tree delta read is wrong in this lane.
