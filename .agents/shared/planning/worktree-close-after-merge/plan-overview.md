# ENSEMBLE-49 — Worktree Close-After-Merge (Phase 2 implementation)

STAGE ONLY — no promote.

## Objectives

- A task worktree is a scoped resource with a stated end: the lane that created it closes it in the same commission, right after the merge is VERIFIED. Any scope, Tiny included.
- Close is a GATE, not a hint. Four guards — G1 MERGED, G2 CLEAN, G3 OURS+UNPROTECTED, G4 UNOCCUPIED — must ALL hold; otherwise the tree is refused, not forced.
- Every close AND every refusal produces one receipt line per tree. No silent deletes, no silent leftovers.
- DONE means every worktree this lane created appears in the final report as a `wt-close:` or `wt-refuse:` line.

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
- **Landings.** `03111ecfa` (round 1) + `ba64d3da6` (amendment round) + `86cc63fca` (the REVIEW round — "fix(agents): Close Gate v3 — push-before-close, evaluation order, report-only reconcile, receipt exactness, boundary-anchored G4 (ENSEMBLE-49 review+test round)") are committed. The FOURTH landing is this safety-wording round — subject "fix(agents): sonic-leader close-candidate wording + receipt token backticks (ENSEMBLE-49)" — produced by the commit lane on top of `86cc63fca`; its sha does not exist yet and is recorded by the commit lane / `git log` — this lane does NOT commit. **AC6 = PASS** (landings 1-3 are landed; the fourth landing is the commit lane's, pathspec-limited). **AC1 = 17 paths** (unchanged): 12 prompt files + `agents/.prompt-artifacts.sha256` + these 2 planning docs + the 2 tester evidence files — this round adds no new paths.
- **Staging only.** STAGE ONLY — no promote.

## Risks

- **Token cost of the prompt additions.** The canonical Close Gate paragraph is ~3.6 KB (3654 bytes, 11 lines, v3) and is inserted once per owning role, not per rule — it appears in exactly two files (giter + sonic-developer workflows).
- **Two-copy drift risk.** The paragraph exists in two files, so the two copies could diverge. Mitigated by the AC5 byte-identity proof: both copies == canonical, sha256 `b4187cba9510aaa1e5cc9d73c8e1fdebddb5db3d2e2a95d021d61ce1ac97eb3a` (3654 bytes, 11 lines, v3). Lineage: v3 `b4187cba…` (3654 B) ← v2 `02386b9f21123f366d206565a3c420728299306f096f477b41b3a69b804c7928` (2321 B) ← v1 `33c4fc28673677c149f000d1f2d7b47544d5457daf567a7a7713d87719421ce5` (1973 B).
- **Shared-worktree concurrent-lane hazard.** Three lanes wrote disjoint file sets into ONE worktree. Every diff must be scoped BY PATH (`git diff --stat origin/latest`, `git diff origin/latest -- agents/<file>`); a whole-tree delta read is wrong in this lane.
