# Disk: release-stage tree retire (Option B)

## Rule

A superseded release-stage tree is retired **by rule**, not by per-event
human ruling.  A tree qualifies as a release-stage tree only when ALL of:

1. It is a **registered** worktree (`git worktree list --porcelain`, exact
   path — never a name/prefix match).
2. Its HEAD is **detached** at an exact release tag (`v*`).
3. It carries the build-provenance sidecar
   (`dist/ensemble-prod.build-provenance.json`).

The retire rule then removes every such tree **except**:

- the **CURRENT** release's tree,
- the **ROLLBACK TARGET**'s tree,
- any tree whose sidecar belongs to a release still served (current or
  rollback target),
- any tree whose `git worktree list --porcelain` entry carries `locked`,
- any tree while the ceremony lane has NOT closed it (precondition).

A superseded stage tree's release tag preserves its content, so it may be
retired **even if unmerged** (tag-lineage precedent, POK `disk-03`).

## Creation site finding (verified)

There is NO code site that creates `ensemble-src-wt-stage-*` trees.  The
creation recipe is an AGENT-RUN command, not a code path:

```
git worktree add --detach /home/nea/ensemble-src-wt-stage-<V> <tag>
```

Verified recipes: `.agents/shared/planning/ari-room/phase3-plan.md` (~L180),
`.agents/shared/planning/aegis-security-family/phase6-plan.md` (~L112),
`.agents/shared/planning/tool-usage-metrics-p1/phase5-plan.md` (~L174).
`grep -rn "worktree add" scripts/ daemon/` → zero hits.  The retire path is
therefore driven by the STANDING RULE in this runbook — not by a creation
hook (there is none to modify).

## Mechanics

- Enumerate: `git worktree list --porcelain` (exact registered paths).
- Remove: `git worktree remove <path>` only.  Never `rm -rf`.  Never
  `git worktree prune` (silent unless `-v`; can retire a foreign actor's
  registration).
- Default mode is **dry-run**.  Removal needs `--apply` AND
  `--ceremony-closed` (or `CEREMONY_CLOSED=1`).

## Ceremony-lane precondition

A stage tree is closed by the ceremony lane after a promote
(`docs/runbooks/stage-tree-lifecycle`).  This script must never race that
lane: removal is refused unless `--ceremony-closed` is passed, making the
precondition explicit.  WHY: the ceremony lane legitimately holds a stage
tree open between stage and flip; a concurrent retire would pull the
provenance sidecar out from under the ceremony.

## Protection model (what the rule PROTECTS, and by what)

A candidate stage tree is PROTECTED if ANY of these hold:

| Protection | Basis |
|---|---|
| tag == CURRENT release tag | by ROLE (current), resolved from the install root's `current` symlink or `releases/state.json`, or passed via `--current` |
| tag == ROLLBACK TARGET tag | by ROLE (rollback target), from `releases/state.json` `previous`, or `--rollback` |
| tag ∈ {current, rollback} (sidecar serves a release still served) | by BUILD-PROVENANCE SIDECAR presence + served role |
| `locked` in the porcelain entry | by registration lock |
| ceremony lane has not closed it | by PRECONDITION (`--ceremony-closed` / `CEREMONY_CLOSED=1`) |

Protection is therefore a COMBINATION: by release tag (resolved to a role),
by sidecar presence for a still-served release, by lock, and by the
ceremony precondition.

## Unmerged trees — tag-lineage precedent (POK disk-03)

A superseded stage tree may be UNMERGED and still retired.  A local-only
release tag outlives its branch, so the tree's content is preserved by the
TAG, not the branch.  The rule checks the TAG (exact `v*` match), never the
branch, so an unmerged stage tree whose tag exists is retire-eligible.

## Usage

```bash
# dry-run (default)
scripts/maintenance/retire_stage_trees.sh

# dry-run with explicit current/rollback
scripts/maintenance/retire_stage_trees.sh --current v0.32.23 --rollback v0.32.18

# apply (ceremony lane has closed the trees)
CEREMONY_CLOSED=1 scripts/maintenance/retire_stage_trees.sh --apply
```

## Outcome resolution (promote)

`scripts/maintenance/promote_outcome.py` resolves a promote's outcome by
reading the **terminal event**, never the last event.  Consumers of an
outcome label must use it rather than trusting a trailing housekeeping
event (Fixture 7: `Outcome: swept (orphaned pre-flip txn cleared)` was
reported when the terminal event was `commit`).
