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
- **`-base` trees** (`*-base`) — read-only baselines for a lane; never lane-created worktrees, never close candidates.
- **protocol-boundary trees** — a tree holding a protocol boundary is a G3 protected class, never a close candidate.
- (Not addressed here: release-staging worktree COLLECTION — a SEPARATE ruling; see lifecycle-spec.md Open items.)

## Phase 1 findings (read-only audit)

Phase 1 found NO sonic role has a single teardown verb — sonic-developer creates module worktrees + census rows and never removes them, and the LIVE definition of done was MERGED + PUSHED + STAGED with no CLOSE. The expert team had the chained cleanup in exactly ONE sentence each (agents/leader/workflow.md:63, agents/giter/workflow.md:97) but no rule.md duty, no receipt, and no pre-remove guards; it was CONTRADICTED by giter/rule.md:8 and :48 (confirm-first even for `-d`) and giter/rule.md:25 ("offer to delete"); and both canonical examples (leader/workflow.md:661-665, giter/workflow.md:170-174) stopped at "push". Measured: 46 of 65 on-branch worktrees and 210 of 275 local branches are MERGED yet still exist.

## Phases

- **Phase 1 — read-only audit.** Done; findings above.
- **Phase 2 — implementation (this commission).** Prompt edits landed by three sibling lanes (12 files under `agents/`), then the prompt-artifact seal re-pin and the house pin gates. Deliverables: the 12 prompt files, re-pinned `agents/.prompt-artifacts.sha256` (217 rows, 12 rows moved), this plan and `lifecycle-spec.md`.
- **Staging only.** STAGE ONLY — no promote.

## Risks

- **Token cost of the prompt additions.** The canonical Close Gate paragraph is ~1.9 KB (1973 bytes) and is inserted once per owning role, not per rule — it appears in exactly two files (giter + sonic-developer workflows).
- **Two-copy drift risk.** The paragraph exists in two files, so the two copies could diverge. Mitigated by the AC5 byte-identity proof: both copies == canonical, sha256 `33c4fc28673677c149f000d1f2d7b47544d5457daf567a7a7713d87719421ce5`.
- **Shared-worktree concurrent-lane hazard.** Three lanes wrote disjoint file sets into ONE worktree. Every diff must be scoped BY PATH (`git diff --stat origin/latest`, `git diff origin/latest -- agents/<file>`); a whole-tree delta read is wrong in this lane.
