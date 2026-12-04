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
- **Landings.** `03111ecfa` (round 1) + `ba64d3da6` (amendment round) + `86cc63fca` (v3 review) + `47a4d69bd` (4th) + `4eeebb798` (v4 review) + `beac0fd0c` (tester evidence refresh) + `6b57921c1` (v5) are committed. Landing 8 = this closing commit (see `git log`) — its sha cannot be predicted by this lane. **AC6 = CLOSED** (all landings are real commits; no "does not exist yet" placeholders remain). **AC1 = 17 paths** (unchanged).
- **Staging only.** STAGE ONLY — no promote.

## Risks

- **Token cost of the prompt additions.** The canonical Close Gate paragraph is ~4.9 KB (4945 bytes, 11 lines, v6 (G3 amendment)) and is inserted once per owning role, not per rule — it appears in exactly two files (giter + sonic-developer workflows).
- **Two-copy drift risk.** The paragraph exists in two files, so the two copies could diverge. Mitigated by the AC5 byte-identity proof: both copies == canonical == the spec §1 block, sha256 `8fa3cd6ddbbb64c843f58229baec1c2558d5a2dad49bdc465ac2dd0f636e0e3a` (4945 bytes, 11 lines, v6 (G3 amendment)). Lineage: v6 (G3 amendment) `8fa3cd6d…` (4945 B) ← v6 `83ce687f…` (4874 B) ← v5 `eec3a74a…` (4502 B) ← v4 `ff109ae5…` (4050 B) ← v3 `b4187cba…` (3654 B) ← v2 `02386b9f…` (2321 B) ← v1 `33c4fc28…` (1973 B).
- **Shared-worktree concurrent-lane hazard.** Three lanes wrote disjoint file sets into ONE worktree. Every diff must be scoped BY PATH (`git diff --stat origin/latest`, `git diff origin/latest -- agents/<file>`); a whole-tree delta read is wrong in this lane.
